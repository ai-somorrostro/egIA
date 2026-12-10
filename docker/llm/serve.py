import os
import sys

from huggingface_hub import hf_hub_download, snapshot_download

model = hf_hub_download(
    repo_id="Qwen/Qwen3-8B-GGUF",
    filename="Qwen3-8B-Q6_K.gguf",
    revision="7c41481f57cb95916b40956ab2f0b139b296d974",
)
tokenizer = snapshot_download(
    repo_id="Qwen/Qwen3-8B",
    revision="b968826d9c46dd6066d109eabc6255188de91218",
    allow_patterns=["*.json", "*.txt", "*.model", "*.tiktoken", "*.jinja"],
)
os.execvp(
    "vllm",
    [
        "vllm",
        "serve",
        model,
        "--tokenizer",
        tokenizer,
        "--hf-config-path",
        tokenizer,
        *sys.argv[1:],
    ],
)
