#!/bin/bash
# Fine-tune Qwen2.5-7B with QLoRA on the ready/ data. Run inside WSL Ubuntu:
#   wsl -d Ubuntu -- bash "/mnt/c/agentic AI/finetune/train.sh" [train file] [run name]
# Before you start: free the GPU (the earlier smoke run failed with only 3.3 GB free).
#   - in Windows:  ollama stop qwen2.5:7b ; close the LexCrew web app and any eval runs
#   - check:       nvidia-smi   (under 1 GB used)
TRAIN=${1:-ready/train_gold.jsonl}
RUN=${2:-lexcrew-gold}
cd "/mnt/c/agentic AI/finetune" || exit 1
source ~/lexcrew-ft/.venv/bin/activate
python train_qlora.py --train "$TRAIN" --eval ready/test_all.jsonl --run "$RUN" \
    --max-len 2048 --epochs 2 --batch 2 --accum 8 --lr 1e-4 --rank 32 --merge 2>&1 | tee ~/lexcrew-ft/$RUN.log
# Then, in Windows (PowerShell), from c:\agentic AI\finetune:
#   python to_ollama.py $RUN lexcrew-gold        (loads it into Ollama as q4_K_M)
#   python eval_ft.py --model lexcrew-gold        (compare with the baseline score)
