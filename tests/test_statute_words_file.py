"""The everyday-words thesaurus (agents/nexus/statute_words.json) and repeatable model calls. Offline: no Ollama.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" -B -m pytest tests/test_statute_words_file.py -q -p no:cacheprovider
"""
import json
import re

import pytest

import jallad_brain
import llm

FIR = "information relating to a cognizable offence given to officer in charge of a police station"


def test_file_loads_and_every_pattern_compiles():
    entries = json.loads(jallad_brain.STATUTE_WORDS_FILE.read_text(encoding="utf-8"))
    assert len(entries) >= 22
    for entry in entries:
        assert set(entry) == {"pattern", "words", "note"}
        assert entry["words"].strip() and entry["note"].strip()
        re.compile(entry["pattern"])
    assert jallad_brain.STATUTE_WORDS == {e["pattern"]: e["words"] for e in entries}


def test_same_words_as_before_the_move():
    assert jallad_brain.statute_words("my phone was stolen") == [
        "theft, dishonestly takes movable property out of possession, punishment for theft, "
        "information relating to a cognizable offence given to police"]
    assert jallad_brain.statute_words("is sedition still a crime") == [
        "acts endangering sovereignty, unity and integrity of India"]
    quash = jallad_brain.statute_words("how can I quash a false FIR")
    assert quash == ["inherent powers of High Court to prevent abuse of process of court"]
    assert FIR not in quash                         # the quash special case stays in code
    assert jallad_brain.statute_words("police refused to register my FIR") == [FIR]


def test_killing_and_vehicle_logic_still_in_code():
    assert "murder, culpable homicide, punishment for murder" in jallad_brain.statute_words(
        "what if I kill someone and hide")
    assert any(w.startswith("causing death by negligence, duty of driver")
               for w in jallad_brain.statute_words("a car hit and killed my father"))


@pytest.mark.parametrize("sentence, words", [
    ("Who gets custody of the child after divorce?", "welfare of the minor, custody of minor children"),
    ("Who decides child custody after divorce?", "matters to be considered by the court in appointing guardian"),
    ("My in-laws threw me out of the house", "right to reside in shared household, residence order"),
    ("My husband won't pay anything for me and our son", "neglects or refuses to maintain his wife"),
    ("My husband's family kept my wedding jewellery", "return to the aggrieved person her stridhan"),
    ("How do I get my stridhan back?", "criminal breach of trust"),
    ("My 16-year-old sister's marriage is fixed", "prohibition of child marriage"),
    ("The groom's family is asking for a car", "penalty for demanding dowry"),
    ("Is it a crime to demand dowry?", "penalty for demanding dowry"),
    ("My mother-in-law wants to evict me", "right to reside in shared household, residence order"),
    ("I was thrown out of my marital home", "right to reside in shared household, residence order"),
    ("Can I claim maintenance for my wife and kids?", "order for maintenance of wives, children and parents"),
    ("Can a woman be arrested after sunset?", "arrest of woman after sunset and before sunrise"),
    ("Police came to arrest my sister at night", "arrest of woman after sunset and before sunrise"),
    ("Can I get a divorce for cruelty?", "dissolution of marriage on the ground of cruelty"),
    ("dowry harassment divorce", "dissolution of marriage on the ground of cruelty"),
    ("My landlord wants to evict me", "eviction of tenant, bona fide requirement of landlord"),
    ("The tenant has not paid rent for a year", "eviction of tenant, bona fide requirement of landlord"),
    ("How do I file a motor accident claim?",
     "claims tribunal, compensation for death or injury in motor vehicle accident"),
    ("compensation for my son's road accident",
     "claims tribunal, compensation for death or injury in motor vehicle accident"),
    ("How to get bail in a drugs case?", "conditions for grant of bail in offences under narcotic drugs"),
    ("NDPS bail conditions", "conditions for grant of bail in offences under narcotic drugs"),
])
def test_new_entries_fire(sentence, words):
    assert any(words in w for w in jallad_brain.statute_words(sentence))


@pytest.mark.parametrize("sentence, words", [
    ("My father did not pay the rent this month", "neglects or refuses to maintain his wife"),
    ("We have been married for 5 years and my 6-year-old son is ill", "prohibition of child marriage"),
    ("What is the punishment for dowry death?", "penalty for demanding dowry"),
    ("I bought gold jewellery from a shop", "return to the aggrieved person her stridhan"),
])
def test_family_entries_stay_quiet(sentence, words):
    assert not any(words in w for w in jallad_brain.statute_words(sentence))


# 2026-12-02 step 1 (LexScan fixes): new entries, written as general phrasings, not the benchmark's sentences
CHEAT = "cheating and dishonestly inducing delivery of property"
HIDE = "causing disappearance of evidence of offence"
EVICT = "eviction of tenant, bona fide requirement of landlord"
REPEAL = "repeal and savings"


@pytest.mark.parametrize("sentence, words", [
    ("Can I lodge an FIR in my home town for a crime that happened in another state?", "zero FIR"),
    ("Is a zero FIR allowed?", "zero FIR"),
    ("I want to make a police complaint about my neighbour", FIR),
    ("The police refused to register my complaint", FIR),
    ("Will my company pay me during maternity leave?", "right to payment of maternity benefit"),
    ("I got pregnant and my employer fired me", "dismissal for absence during pregnancy"),
    ("Do I need probate for my father's will?", "right as executor or legatee"),
    ("A man posing as a bank officer took my OTP", "cheating by personation by using computer resource"),
    ("Someone opened a fake profile using my pictures", "identity theft"),
    ("How do I file an RTI application?", "request for obtaining information"),
    ("Can I see my neighbour's salary slip through RTI?", "exemption from disclosure of information"),
    ("What is the penalty for drunk driving?", "driving by a drunken person"),
    ("I was driving after drinking alcohol", "driving by a drunken person"),
    ("Can a squatter claim ownership after 12 years?", "adverse possession"),
    ("My neighbour plays loud music every night", "conditional order for removal of nuisance"),
    ("Constant noise from the factory next door", "public nuisance"),
    ("He told everyone that I am a thief", "prosecution for defamation"),
    ("Can I sue for defamation over a WhatsApp message?", "imputation harming reputation"),
    ("The insurance company rejected my claim", "deficiency in service"),
    ("Can a Muslim and a Hindu marry without conversion?", "notice of intended marriage"),
    ("We are an inter-faith couple and want to marry in court", "special marriage"),
    ("A coaching teacher touched my 12 year old son inappropriately", "with sexual intent touches the child"),
    ("Is molesting a minor a POCSO offence?", "aggravated sexual assault"),
    ("A rival shop is using the same name as mine", "unregistered trade mark, passing off"),
    ("The state wants to acquire my agricultural land", "award of solatium"),
    ("Is there a quota in jobs for people with a disability of 60%?", "benchmark disability"),
    ("The hospital leaked my medical details", "personal data breach"),
    ("Police impounded my car after an accident", "order for custody and disposal of property"),
    ("Can I sue for specific performance of a sale agreement?", "specific performance in respect of contracts"),
    ("How much of his property can a Muslim give away by will?", "testamentary succession to the property of any Muhammadan"),
    ("The offence was in 2023 - will the police use the old law or the new code?", REPEAL),
    ("Does the IPC or the BNS apply to a crime before July 2024?", REPEAL),
    ("My brother has been an undertrial for four years", "maximum period for which under trial prisoner"),
    ("My son is in jail, how do I get him out?", "when bail may be taken in case of non-bailable offence"),
])
def test_step1_entries_fire(sentence, words):
    assert any(words in w for w in jallad_brain.statute_words(sentence))


@pytest.mark.parametrize("sentence, words", [
    # the four over-eager patterns made precise
    ("He called me a cheat in front of my office", CHEAT),
    ("My father is in jail in a cheating case. Can he get bail?", CHEAT),
    ("I keep getting scam calls after the leak", CHEAT),
    ("My neighbour is hiding his income from the tax office", HIDE),
    ("Can I hide my assets from my wife?", HIDE),
    ("My tenant says he can claim ownership of my flat", EVICT),
    ("The offence was in March 2023 and the FIR was filed in May 2025. Which code applies?", FIR),
    # new entries stay quiet on nearby everyday sentences
    ("An MLA was sentenced to two years in prison", "maximum period for which under trial prisoner"),
    ("What changes does BNSS s.183 make compared with CrPC s.164?", REPEAL),
    ("I am pregnant. Can I travel by air?", "maternity benefit"),
    ("I bought land last year", "award of solatium"),
    ("My son is 16 and goes to tuition", "with sexual intent touches the child"),
    ("A Hindu woman wants to make a will", "notice of intended marriage"),
])
def test_step1_entries_stay_quiet(sentence, words):
    assert not any(words in w for w in jallad_brain.statute_words(sentence))


def test_old_words_still_fire_where_they_should():
    assert any(HIDE in w for w in jallad_brain.statute_words("What if I kill someone and hide?"))
    assert any(HIDE in w for w in jallad_brain.statute_words("They buried the body in the field"))
    assert any(CHEAT in w for w in jallad_brain.statute_words("Someone cheated me of Rs 50,000"))
    assert any(CHEAT in w for w in jallad_brain.statute_words("I was scammed online"))
    assert any(EVICT in w for w in jallad_brain.statute_words("My landlord wants to evict me"))


# ------------------------------------------------------------------ first model attempt is repeatable

SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}


class FakeOllama:
    def __init__(self, *replies):
        self.replies, self.bodies = list(replies), []

    def __call__(self, url, body=None):
        self.bodies.append(body)
        reply = self.replies.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        return {"message": {"content": reply}}


@pytest.fixture
def ollama(monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    monkeypatch.setattr(llm, "settings", lambda agent: {"provider": "ollama", "model": "qwen3:8b",
                                                        "base_url": "http://127.0.0.1:11434"})

    def install(*replies):
        fake = FakeOllama(*replies)
        monkeypatch.setattr(llm, "_request", fake)
        return fake
    return install


def test_first_attempt_temperature_0_and_fixed_seed(ollama):
    fake = ollama('{"ok": true}')
    assert llm.ask("CITATION", "s", "u", SCHEMA) == {"ok": True}
    assert fake.bodies[0]["options"]["temperature"] == 0
    assert fake.bodies[0]["options"]["seed"] == 42


def test_same_options_every_run(ollama):
    first, second = ollama('{"ok": true}'), None
    llm.ask("WRITER", "s", "u", SCHEMA)
    second = ollama('{"ok": true}')
    llm._SAME.clear()                   # a second run is a new process: nothing remembered from the first
    llm.ask("WRITER", "s", "u", SCHEMA)
    assert first.bodies[0]["options"] == second.bodies[0]["options"]


def test_caller_values_win_and_retry_differs(ollama):
    fake = ollama("{not json", '{"ok": false}')
    assert llm.ask("CITATION", "s", "u", SCHEMA, temperature=0.2, seed=7) == {"ok": False}
    assert fake.bodies[0]["options"]["temperature"] == 0.2 and fake.bodies[0]["options"]["seed"] == 7
    retry = fake.bodies[1]["options"]
    assert retry["temperature"] >= 0.3 and retry["seed"] != 7
