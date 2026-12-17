"""Verify a single Nemotron training step using only synthetic text."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any

from evaluation.models.nemotron_training_config import MODEL_PATH, MODEL_REVISION, TRAINABLE
from rag.embeddings import EmbeddingConfig, format_embedding_input

def tokenize_embedding_input(
    tokenizer: Any,
    role: str,
    text: str,
    input_format: str,
) -> Any:
    prompt = format_embedding_input(text, role=role, input_format=input_format)
    return tokenizer(prompt, return_tensors="pt")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New synthetic checkpoint path")
    parser.add_argument(
        "--input-format",
        choices=("prefix", "raw", "nemotron_chat"),
        default=EmbeddingConfig.from_env().input_format,
        help="Input format used by the production embedding client",
    )
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"Refusing to overwrite {args.output}")
    if not MODEL_PATH.is_dir():
        raise FileNotFoundError(f"Pinned local checkpoint missing: {MODEL_PATH}")

    import torch
    import torch.nn.functional as functional
    from safetensors import safe_open
    from safetensors.torch import load_file, save_file
    from transformers import AutoModel, AutoProcessor

    if not torch.cuda.is_available():
        raise RuntimeError("The synthetic smoke test requires an available CUDA GPU")
    free, _ = torch.cuda.mem_get_info()
    if free < 34 * 1024**3:
        raise RuntimeError(f"Insufficient free GPU memory for the smoke test: {free // 1024**2} MiB")
    torch.manual_seed(42)
    print("Loading the pinned local model for a synthetic test...", flush=True)
    processor = AutoProcessor.from_pretrained(str(MODEL_PATH), local_files_only=True)
    model = AutoModel.from_pretrained(
        str(MODEL_PATH),
        dtype=torch.bfloat16,
        local_files_only=True,
        attn_implementation="eager",
    ).to("cuda")
    model.train()
    selected = {}
    for name, parameter in model.named_parameters():
        parameter.requires_grad_(name in TRAINABLE)
        if name in TRAINABLE:
            selected[name] = parameter
    if set(selected) != TRAINABLE:
        raise RuntimeError(f"Expected trainable parameters not found: {sorted(TRAINABLE - set(selected))}")
    optimizer = torch.optim.AdamW(selected.values(), lr=1e-4)

    def embed(role: str, text: str):
        inputs = tokenize_embedding_input(
            processor.tokenizer,
            role,
            text,
            args.input_format,
        ).to("cuda")
        output = model(**inputs)
        hidden = output.last_hidden_state
        mask = inputs["attention_mask"].unsqueeze(-1)
        pooled = (hidden.float() * mask).sum(1) / mask.sum(1)
        if pooled.shape[-1] < 1024:
            raise RuntimeError(f"Embedding dimension too small: {pooled.shape[-1]}")
        return functional.normalize(pooled[:, :1024], dim=-1)

    query = embed("query", "¿Qué abrió la biblioteca municipal?")
    positive = embed("passage", "La biblioteca municipal abrió una sala nueva.")
    negative = embed("passage", "El parque cerró el lunes por obras.")
    logits = torch.cat((query @ positive.T, query @ negative.T), dim=1) / 0.05
    loss = functional.cross_entropy(logits, torch.zeros(1, device="cuda", dtype=torch.long))
    if not torch.isfinite(loss):
        raise RuntimeError("Synthetic loss is non-finite")
    loss.backward()
    for name, parameter in selected.items():
        if parameter.grad is None or not torch.isfinite(parameter.grad).all() or not torch.count_nonzero(parameter.grad):
            raise RuntimeError(f"Missing, zero or non-finite gradient: {name}")
    original = {name: parameter.detach().clone() for name, parameter in selected.items()}
    optimizer.step()
    if not all(torch.any(parameter.detach() != original[name]) for name, parameter in selected.items()):
        raise RuntimeError("The optimizer did not change every selected weight")

    weights = {name: parameter.detach().cpu().contiguous() for name, parameter in selected.items()}
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(fd)
    save_file(weights, str(args.output), metadata={
        "base_revision": MODEL_REVISION,
        "dimensions": "1024",
        "input_format": args.input_format,
        "data": "synthetic-only",
        "purpose": "smoke-test-not-production",
    })
    restored = load_file(str(args.output))
    if set(restored) != TRAINABLE or any(not torch.equal(restored[name], weights[name]) for name in TRAINABLE):
        raise RuntimeError("Synthetic checkpoint failed its round-trip check")
    with safe_open(str(args.output), framework="pt", device="cpu") as file:
        if file.metadata().get("base_revision") != MODEL_REVISION:
            raise RuntimeError("Synthetic checkpoint revision metadata is missing")
    torch.cuda.synchronize()
    print(
        f"Synthetic step completed: loss={loss.item():.6f}, "
        f"dimension={query.shape[-1]}, peak_gpu_mib={torch.cuda.max_memory_allocated() // 1024**2}",
        flush=True,
    )


if __name__ == "__main__":
    main()
