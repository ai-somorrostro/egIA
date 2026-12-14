"""Load pinned Nomic weights and check prefixes, limit, shape, and norm."""

from __future__ import annotations

from pathlib import Path

import torch
import torch.nn.functional as F
from huggingface_hub import snapshot_download
from transformers import AutoModel, AutoTokenizer

MODEL_ID = "nomic-ai/nomic-embed-text-v2-moe"
MODEL_REVISION = "1066b6599d099fbb93dfcb64f9c37a7c9e503e85"
CODE_REVISION = "7710840340a098cfb869c4f65e87cf2b1b70caca"
MODEL_CACHE = Path.home() / ".cache" / "egia-embeddings" / "huggingface"


def main() -> None:
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model_path = snapshot_download(
        MODEL_ID,
        revision=MODEL_REVISION,
        cache_dir=MODEL_CACHE,
        local_files_only=True,
        token=False,
    )
    tokenizer = AutoTokenizer.from_pretrained(model_path)
    model = AutoModel.from_pretrained(
        model_path,
        code_revision=CODE_REVISION,
        trust_remote_code=True,
        use_safetensors=True,
    ).to(device).eval()

    texts = [
        "search_query: What is a healthy daily protein intake?",
        "search_document: Adults need protein as part of a balanced diet.",
        "search_document: " + "protein sources for adults " * 600,
    ]
    inputs = tokenizer(
        texts,
        padding=True,
        truncation=True,
        max_length=512,
        return_tensors="pt",
    ).to(device)
    with torch.inference_mode():
        hidden = model(**inputs).last_hidden_state
        mask = inputs["attention_mask"].unsqueeze(-1).to(hidden.dtype)
        embeddings = F.normalize(
            (hidden * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-9),
            p=2,
            dim=1,
        )

    norms = embeddings.norm(dim=1)
    token_lengths = inputs["attention_mask"].sum(dim=1)
    if (
        embeddings.shape != (3, 768)
        or token_lengths[-1].item() != 512
        or not torch.allclose(
            norms, torch.ones_like(norms), atol=1e-3
        )
    ):
        raise RuntimeError(
            f"Unexpected Nomic smoke output: shape={tuple(embeddings.shape)}, "
            f"token_lengths={token_lengths.tolist()}, norms={norms.tolist()}"
        )
    print(
        f"nomic shape={tuple(embeddings.shape)} "
        f"token_lengths={token_lengths.tolist()} norms={norms.tolist()}"
    )


if __name__ == "__main__":
    main()
