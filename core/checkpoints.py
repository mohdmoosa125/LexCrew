"""Chat state that survives a restart: LangGraph's in-memory saver, with every chat kept in a file.

`DiskSaver` is `langgraph.checkpoint.memory.InMemorySaver` plus one file per chat (thread id) in
`<NYAYA_STATE_DIR or this folder>/checkpoints/`. After every change to a chat its file is written
again (temp file, then `os.replace`, so a crash never leaves half a file). A new `DiskSaver` over the
same folder reads a chat's file the first time that chat is used, so a question waiting for the
person's reply, or an answer waiting for a lawyer, can be resumed after the program is restarted.

File format and trust
    The saver's own serializer (JSON/msgpack, no pickle) already turns every checkpoint, channel
    value and pending write into bytes. `pickle` is used ONLY for the container around those bytes:
    plain dicts and tuples of str / bytes / numbers / None. Reading uses an unpickler that refuses
    every class and function, so a file cannot make the program import or run anything; a file that
    needs one is treated as corrupt. Even so, these files are written and read only by this program
    on this computer: never load a checkpoint file that came from somewhere else.

Retention
    * `cleanup(max_age_days=30)` deletes chat files not changed for that long. Nothing calls it
      automatically except `jallad.build()`, once at start-up.
    * `delete_thread(thread_id)` also deletes the chat's file.
    * Per chat only the latest `keep` (20) checkpoints of the main graph are kept; older ones, and
      the researcher sub-graphs' checkpoints, pending writes and channel values that belong to them,
      are dropped when saving. The latest checkpoint and its pending writes always survive, which is
      all a resume needs. The cost: `get_state_history` / replay from an old checkpoint only reaches
      back `keep` steps (LexCrew does not use either). `keep=None` switches pruning off.
    * At most `max_threads` (64) chats are held in memory; the least recently used are dropped from
      memory (not from disk) and read again when needed.

Not supported (same as InMemorySaver in langgraph-checkpoint 4.3): `copy_thread`, `delete_for_runs`,
`prune`. One process per folder: two programs writing the same folder would overwrite each other.
"""
import hashlib
import io
import itertools
import logging
import os
import pickle
import threading
import time
from collections import OrderedDict, defaultdict
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver

log = logging.getLogger(__name__)

FORMAT = 1
SUFFIX = ".ckpt"
# Windows refuses to read or replace a file while a virus scanner, a backup tool or another reader
# holds it open ("Permission denied"). That passes in milliseconds, so wait and try again: ~4 s in all.
WAITS = (0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.3, 0.5, 0.5, 0.75, 0.75, 0.75)
_serial = itertools.count()


def _patiently(action):
    """Run `action`, trying again for a few seconds while Windows says the file is in use."""
    for wait in WAITS:
        try:
            return action()
        except PermissionError:
            time.sleep(wait)
    return action()


def default_folder():
    return Path(os.environ.get("NYAYA_STATE_DIR") or Path(__file__).resolve().parents[1] / "library") / "checkpoints"


class _NoCode(pickle.Unpickler):
    """Reads plain containers only: any reference to a class or function is refused."""

    def find_class(self, module, name):
        raise pickle.UnpicklingError(f"checkpoint file refers to {module}.{name}; refused")


class DiskSaver(InMemorySaver):
    def __init__(self, folder=None, *, keep=20, max_threads=64, serde=None):
        super().__init__(serde=serde)
        self.folder = Path(folder) if folder else default_folder()
        self.folder.mkdir(parents=True, exist_ok=True)
        self.keep = keep if keep and keep > 0 else None
        self.max_threads = max(1, max_threads)
        self._lock = threading.RLock()      # the two researchers save from parallel threads
        self._loaded = OrderedDict()        # thread id -> True, least recently used first
        self._unsaved = set()               # threads whose last write to disk failed

    # ---------- files ----------
    def path_for(self, thread_id):
        return self.folder / (hashlib.sha256(str(thread_id).encode("utf-8")).hexdigest() + SUFFIX)

    def _read(self, path, thread_id=None):
        """The saved chat in `path`, or None if there is none or it cannot be used (then set aside)."""
        try:
            raw = _patiently(path.read_bytes)
        except FileNotFoundError:
            return None
        except OSError as error:                            # still locked after several seconds, or a disk fault
            log.warning("checkpoints: cannot read %s (%s); starting this chat fresh", path.name, error)
            self._set_aside(path)
            return None
        try:
            data = _NoCode(io.BytesIO(raw)).load()
            if not isinstance(data, dict) or data.get("format") != FORMAT:
                raise ValueError("not a LexCrew checkpoint file")
            if thread_id is not None and data["thread_id"] != thread_id:
                raise ValueError("file belongs to another chat")
            for part in ("storage", "writes", "blobs"):
                if not isinstance(data[part], dict):
                    raise ValueError(f"'{part}' is damaged")
            return data
        except Exception as error:                          # truncated, damaged, or not ours
            log.warning("checkpoints: %s is unreadable (%s); set aside, starting this chat fresh",
                        path.name, error)
            self._set_aside(path)
            return None

    @staticmethod
    def _set_aside(path):
        try:
            _patiently(lambda: os.replace(path, path.with_name(path.name + ".bad")))
        except OSError as error:
            log.warning("checkpoints: could not set aside %s (%s)", path.name, error)

    def _write(self, thread_id):
        """Write this chat's file again. A failure is logged, not raised: the chat goes on in memory."""
        data = {
            "format": FORMAT,
            "thread_id": thread_id,
            "storage": {ns: dict(found) for ns, found in self.storage.get(thread_id, {}).items() if found},
            "writes": {k[1:]: dict(v) for k, v in self.writes.items() if k[0] == thread_id and v},
            "blobs": {k[1:]: v for k, v in self.blobs.items() if k[0] == thread_id},
        }
        path = self.path_for(thread_id)
        temp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.{next(_serial)}.tmp")
        try:
            with open(temp, "wb") as out:
                pickle.dump(data, out, protocol=4)
                out.flush()
                os.fsync(out.fileno())
            _patiently(lambda: os.replace(temp, path))
            self._unsaved.discard(thread_id)
            return True
        except Exception as error:
            # The chat stays complete in memory, is never dropped from memory while unsaved, and the
            # whole chat is written again at its next change or at flush(). The old file is untouched.
            self._unsaved.add(thread_id)
            log.error("checkpoints: could not save chat to %s (%s); kept in memory, will try again",
                      path.name, error)
            try:
                os.remove(temp)
            except OSError:
                pass
            return False

    def flush(self):
        """Try again to write every chat whose last write failed. Returns how many are still unsaved."""
        with self._lock:
            for thread_id in list(self._unsaved):
                self._write(thread_id)
            return len(self._unsaved)

    # ---------- memory ----------
    def _forget(self, thread_id):
        InMemorySaver.delete_thread(self, thread_id)
        self._loaded.pop(thread_id, None)
        self._unsaved.discard(thread_id)

    def _install(self, data):
        thread_id = data["thread_id"]
        InMemorySaver.delete_thread(self, thread_id)
        spaces = self.storage[thread_id]
        for ns, found in data["storage"].items():
            spaces[ns].update(found)
        for key, value in data["writes"].items():
            self.writes[(thread_id, *key)] = dict(value)
        for key, value in data["blobs"].items():
            self.blobs[(thread_id, *key)] = value
        self._loaded[thread_id] = True

    def _ensure(self, thread_id, evict=True):
        """Have this chat in memory (reading its file on first use)."""
        if thread_id in self._loaded:
            self._loaded.move_to_end(thread_id)
            return
        data = self._read(self.path_for(thread_id), thread_id)
        if data:
            self._install(data)
        else:
            self._loaded[thread_id] = True
        if evict:
            self._evict(thread_id)

    def _evict(self, current=None):
        if len(self._loaded) > self.max_threads and self._unsaved:
            self.flush()
        spare = [t for t in self._loaded if t != current and t not in self._unsaved]
        while len(self._loaded) > self.max_threads and spare:
            self._forget(spare.pop(0))

    def _prune(self, thread_id):
        """Keep the latest `keep` main-graph checkpoints; drop everything older in every namespace.

        Checkpoint ids sort by time (the saver itself relies on that). Sub-graph checkpoints older
        than the oldest kept main checkpoint belong to a researcher call that finished long ago.
        """
        spaces = self.storage.get(thread_id)
        if not self.keep or not spaces or len(spaces.get("", {})) <= self.keep:
            return
        cutoff = sorted(spaces[""])[-self.keep]
        for ns in list(spaces):
            for checkpoint_id in [c for c in spaces[ns] if c < cutoff]:
                del spaces[ns][checkpoint_id]
            if not spaces[ns]:
                del spaces[ns]
        for key in [k for k in self.writes if k[0] == thread_id and k[2] < cutoff]:
            del self.writes[key]
        in_use = set()                                      # channel values a kept checkpoint still points to
        for ns, found in spaces.items():
            for saved in found.values():
                versions = self.serde.loads_typed(saved[0]).get("channel_versions", {})
                in_use.update((ns, channel, version) for channel, version in versions.items())
        for key in [k for k in self.blobs if k[0] == thread_id and k[1:] not in in_use]:
            del self.blobs[key]

    # ---------- the saver API ----------
    def get_tuple(self, config):
        with self._lock:
            self._ensure(config["configurable"]["thread_id"])
            return super().get_tuple(config)

    def get_delta_channel_history(self, *, config, channels):
        with self._lock:
            self._ensure(config["configurable"]["thread_id"])
            return super().get_delta_channel_history(config=config, channels=channels)

    def list(self, config, *, filter=None, before=None, limit=None):
        with self._lock:
            if config:
                self._ensure(config["configurable"]["thread_id"])
            else:                                           # every chat: read every file
                for path in self.folder.glob("*" + SUFFIX):
                    data = self._read(path)
                    if data and data["thread_id"] not in self._loaded and self.path_for(data["thread_id"]) == path:
                        self._install(data)
            found = list(super().list(config, filter=filter, before=before, limit=limit))
            self._evict()
        return iter(found)

    def put(self, config, checkpoint, metadata, new_versions):
        thread_id = config["configurable"]["thread_id"]
        with self._lock:
            self._ensure(thread_id)
            saved = super().put(config, checkpoint, metadata, new_versions)
            try:
                self._prune(thread_id)
            except Exception as error:                      # never lose an answer over housekeeping
                log.warning("checkpoints: could not prune old checkpoints (%s)", error)
            self._write(thread_id)
            return saved

    def put_writes(self, config, writes, task_id, task_path=""):
        thread_id = config["configurable"]["thread_id"]
        with self._lock:
            self._ensure(thread_id)
            super().put_writes(config, writes, task_id, task_path)
            self._write(thread_id)

    def delete_thread(self, thread_id):
        with self._lock:
            self._forget(thread_id)
            try:
                os.remove(self.path_for(thread_id))
            except FileNotFoundError:
                pass

    # ---------- retention ----------
    def cleanup(self, max_age_days=30):
        """Delete chat files not changed for `max_age_days`. Returns how many chats were removed."""
        limit = time.time() - max_age_days * 86400
        removed = 0
        with self._lock:
            by_path = {self.path_for(t): t for t in list(self._loaded)}
            for path in list(self.folder.iterdir()):
                is_chat = path.name.endswith(SUFFIX)
                if not (is_chat or path.name.endswith((".tmp", ".bad"))):
                    continue                                # not ours: leave it alone
                try:
                    if not path.is_file() or path.stat().st_mtime >= limit:
                        continue
                    os.remove(path)
                except OSError as error:
                    log.warning("checkpoints: could not remove %s (%s)", path.name, error)
                    continue
                if is_chat:
                    removed += 1
                    if path in by_path:
                        self._forget(by_path[path])
        return removed
