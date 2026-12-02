"""Ollama model names shown on the Settings page even before they are downloaded.

Checked against Ollama's registry on 30 November 2026. To add one, put it in the list below.
"""
CHECKED = "30 Nov 2026"

KNOWN = [                                            # sizes that suit a 12 GB graphics card
    "qwen2.5:3b", "qwen2.5:7b", "qwen2.5:14b", "qwen3:4b", "qwen3:8b", "qwen3:14b",
    "qwen3.5:0.8b", "qwen3.5:2b", "qwen3.5:4b", "qwen3.5:9b", "qwen2.5-coder:7b", "qwen2.5-coder:14b",
    "llama3.1:8b", "llama3.2:1b", "llama3.2:3b",
    "gemma4:e2b", "gemma4:e4b", "gemma4:12b", "gemma3:4b", "gemma3:12b", "gemma3n:e4b", "gemma2:9b",
    "mistral:7b", "mistral-nemo:12b", "ministral-3:8b", "ministral-3:14b",
    "phi3:3.8b", "phi3:14b", "phi4:14b", "phi4-mini:3.8b", "phi4-reasoning:14b",
    "deepseek-r1:1.5b", "deepseek-r1:7b", "deepseek-r1:8b", "deepseek-r1:14b",
    "granite4.1:8b", "olmo2:7b", "cogito:8b", "cogito:14b", "glm4:9b", "falcon3:7b", "hermes3:8b",
    "dolphin3:8b", "aya-expanse:8b", "internlm2:7b", "openthinker:7b", "deepcoder:14b", "nemotron-3-nano:4b",
]
