#!/bin/sh
# Step 9: wait for any running benchmark, then holdout + lay + dev with Scribe-input capture.
cd "/c/agentic AI"
while powershell -NoProfile -c "if (Get-CimInstance Win32_Process -Filter \"name='python.exe'\" | Where-Object { \$_.CommandLine -like '*run_eval.py*' }) { exit 0 } else { exit 1 }"; do sleep 20; done
export EVAL_CAPTURE="eval_rag/results_ab/step9_scribe/capture.jsonl"
for s in holdout lay dev; do
  "/c/RAG System/.venv/Scripts/python.exe" -B eval_rag/run_eval.py $s > eval_rag/results_ab/step9_scribe/run_$s.log 2>&1
done
echo DONE >> eval_rag/results_ab/step9_scribe/run_dev.log
