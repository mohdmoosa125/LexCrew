"""Load a merged fine-tuned model into Ollama (run on Windows).

  python to_ollama.py smoke lexcrew-qwen-smoke

Copies the chat TEMPLATE from the stock qwen2.5:7b so prompts are formatted exactly
the way the model was trained, sets our legal system prompt, and lets Ollama
quantize to q4_K_M (same size/speed as the stock model).
"""
import re
import subprocess
import sys
from pathlib import Path

from make_smoke_data import SYSTEM

HERE = Path(__file__).resolve().parent


def main():
    run, name = sys.argv[1], sys.argv[2]
    merged = HERE / "out" / run / "merged"
    if not (merged / "config.json").exists():
        sys.exit(f"no merged model at {merged}")
    stock = subprocess.run(["ollama", "show", "qwen2.5:7b", "--modelfile"],
                           capture_output=True, text=True, encoding="utf-8", check=True).stdout
    template = re.search(r'TEMPLATE """.*?"""', stock, re.S).group(0)
    modelfile = HERE / "out" / run / "Modelfile"
    modelfile.write_text(
        f"FROM {merged}\n{template}\nSYSTEM \"\"\"{SYSTEM}\"\"\"\n"
        "PARAMETER stop <|im_start|>\nPARAMETER stop <|im_end|>\nPARAMETER temperature 0.2\n",
        encoding="utf-8")
    subprocess.run(["ollama", "create", name, "-q", "q4_K_M", "-f", str(modelfile)], check=True)
    print(f"created Ollama model {name}")


if __name__ == "__main__":
    main()
