"""QLoRA fine-tune of Qwen2.5-7B-Instruct with Unsloth (run inside WSL Ubuntu).

Example (smoke test):
  python train_qlora.py --train data/smoke_train.jsonl --eval data/smoke_eval.jsonl \
      --run smoke --max-steps 30 --merge

Outputs:
  ~/lexcrew-ft/runs/<run>/lora      small LoRA adapter (keep this)
  out/<run>/merged                  full 16-bit model for `ollama create` (only with --merge)
"""
import argparse
import inspect
import json
import time
from pathlib import Path

from unsloth import FastLanguageModel  # must be imported before trl/transformers
from unsloth.chat_templates import get_chat_template, train_on_responses_only
from datasets import load_dataset
from trl import SFTConfig, SFTTrainer

HERE = Path(__file__).resolve().parent
RUNS = Path.home() / "lexcrew-ft" / "runs"
BASE = "unsloth/Qwen2.5-7B-Instruct-bnb-4bit"


def args_():
    p = argparse.ArgumentParser()
    p.add_argument("--train", required=True)
    p.add_argument("--eval")
    p.add_argument("--run", required=True)
    p.add_argument("--max-len", type=int, default=2048)
    p.add_argument("--epochs", type=float, default=2)
    p.add_argument("--max-steps", type=int, default=-1)
    p.add_argument("--lr", type=float, default=2e-4)
    p.add_argument("--rank", type=int, default=16)
    p.add_argument("--batch", type=int, default=2)
    p.add_argument("--accum", type=int, default=4)
    p.add_argument("--merge", action="store_true", help="also save merged 16-bit model for Ollama")
    return p.parse_args()


def main():
    a = args_()
    run_dir = RUNS / a.run
    run_dir.mkdir(parents=True, exist_ok=True)

    model, tok = FastLanguageModel.from_pretrained(BASE, max_seq_length=a.max_len, load_in_4bit=True)
    model = FastLanguageModel.get_peft_model(
        model, r=a.rank, lora_alpha=a.rank, lora_dropout=0, bias="none",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
        use_gradient_checkpointing="unsloth", random_state=42,
    )
    tok = get_chat_template(tok, chat_template="qwen-2.5")

    def to_text(batch):
        return {"text": [tok.apply_chat_template(m, tokenize=False) for m in batch["messages"]]}

    files = {"train": str(HERE / a.train)}
    if a.eval:
        files["eval"] = str(HERE / a.eval)
    ds = load_dataset("json", data_files=files)
    ds = ds.map(to_text, batched=True, remove_columns=ds["train"].column_names)

    cfg = dict(
        output_dir=str(run_dir / "checkpoints"), dataset_text_field="text",
        per_device_train_batch_size=a.batch, gradient_accumulation_steps=a.accum,
        num_train_epochs=a.epochs, max_steps=a.max_steps, learning_rate=a.lr,
        warmup_ratio=0.05, lr_scheduler_type="linear", optim="adamw_8bit", weight_decay=0.01,
        logging_steps=1, save_strategy="no", bf16=True, seed=42, report_to="none",
        eval_strategy="epoch" if a.eval else "no", per_device_eval_batch_size=a.batch,
    )
    # TRL renamed max_seq_length -> max_length; support both.
    fields = inspect.signature(SFTConfig.__init__).parameters
    cfg["max_length" if "max_length" in fields else "max_seq_length"] = a.max_len

    trainer = SFTTrainer(model=model, processing_class=tok, train_dataset=ds["train"],
                         eval_dataset=ds.get("eval"), args=SFTConfig(**cfg))
    # Learn only from the assistant's answers, not from the long source text.
    trainer = train_on_responses_only(trainer, instruction_part="<|im_start|>user\n",
                                      response_part="<|im_start|>assistant\n")

    t0 = time.time()
    stats = trainer.train()
    secs = time.time() - t0
    peak = __import__("torch").cuda.max_memory_reserved() / 1024**3
    report = {"run": a.run, "seconds": round(secs, 1), "peak_vram_gb": round(peak, 2),
              "train_loss": stats.training_loss, "log": trainer.state.log_history}
    (run_dir / "report.json").write_text(json.dumps(report, indent=2))
    print(f"\nDONE in {secs/60:.1f} min, peak VRAM {peak:.1f} GB, loss {stats.training_loss:.3f}")

    model.save_pretrained(str(run_dir / "lora"))
    tok.save_pretrained(str(run_dir / "lora"))
    if a.merge:
        out = HERE / "out" / a.run / "merged"
        model.save_pretrained_merged(str(out), tok, save_method="merged_16bit")
        print("merged model:", out)


if __name__ == "__main__":
    main()
