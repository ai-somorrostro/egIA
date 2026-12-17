"""Train the pinned Nemotron text tower on explicitly approved triplets."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
from pathlib import Path
from typing import Any

from evaluation.dataset.validate_training_pairs import (
    validate_pairs,
    validate_passage_references,
)
from evaluation.models.nemotron_training_config import MODEL_PATH, MODEL_REVISION, TRAINABLE
from rag.embeddings import EmbeddingConfig, format_embedding_input


def training_gate(
    pairs_data: dict[str, Any],
    *,
    authorize_gpu_training: bool,
    confirm_human_labels: bool,
    confirm_model_parity: bool,
    pooling_activation: str | None,
    experimental_ai_labels: bool = False,
    confirm_local_runtime_parity: bool = False,
) -> None:
    if not authorize_gpu_training:
        raise ValueError("Pass --authorize-gpu-training only after approving a GPU window")
    if pooling_activation not in {"identity", "tanh"}:
        raise ValueError("Choose --pooling-activation after verifying pooling")
    if experimental_ai_labels:
        if not confirm_local_runtime_parity:
            raise ValueError("Experimental training requires verified local runtime parity")
        if (
            pairs_data.get("status") != "candidate_only_not_training_ready"
            or pairs_data.get("training_ready") is not False
            or not pairs_data.get("pairs")
            or any(
                pair.get("label_status") != "assistant_candidate_not_human_confirmed"
                for pair in pairs_data["pairs"]
            )
        ):
            raise ValueError("Experimental dataset must retain unapproved AI-label provenance")
        return
    if not confirm_human_labels:
        raise ValueError("Pass --confirm-human-approved-labels only after human label review")
    if not confirm_model_parity:
        raise ValueError("Pass --confirm-model-parity only after verifying inference parity")
    if pairs_data.get("status") != "human_approved" or pairs_data.get("training_ready") is not True:
        raise ValueError("Dataset is not marked human_approved and training_ready")
    if not pairs_data.get("human_approval_reference"):
        raise ValueError("Dataset must reference its human approval record")
    if any(pair.get("label_status") != "human_approved" for pair in pairs_data["pairs"]):
        raise ValueError("Every triplet must be explicitly marked human_approved")


def _read_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as file:
        value = json.load(file)
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return value


def _embed_batch(
    model: Any,
    tokenizer: Any,
    texts: list[str],
    *,
    role: str,
    input_format: str,
    max_length: int,
    dimensions: int,
    pooling_activation: str,
    device: str,
    torch: Any,
    functional: Any,
) -> Any:
    prompts = [
        format_embedding_input(text, role=role, input_format=input_format)
        for text in texts
    ]
    inputs = tokenizer(
        prompts,
        return_tensors="pt",
        padding=True,
        truncation=True,
        max_length=max_length,
    ).to(device)
    output = model(**inputs)
    hidden = output.last_hidden_state.float()
    mask = inputs["attention_mask"].unsqueeze(-1).to(hidden.dtype)
    pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1).clamp_min(1)
    if pooling_activation == "tanh":
        pooled = torch.tanh(pooled)
    if pooled.shape[-1] < dimensions:
        raise ValueError(
            f"Model embedding dimension {pooled.shape[-1]} is less than {dimensions}"
        )
    return functional.normalize(pooled[:, :dimensions], p=2, dim=-1)


def _score_batch(
    model: Any,
    tokenizer: Any,
    batch: list[dict[str, Any]],
    *,
    input_format: str,
    max_length: int,
    dimensions: int,
    pooling_activation: str,
    temperature: float,
    torch: Any,
    functional: Any,
) -> Any:
    device = "cuda"
    queries = _embed_batch(
        model, tokenizer, [pair["query_text"] for pair in batch],
        role="query", input_format=input_format, max_length=max_length,
        dimensions=dimensions, pooling_activation=pooling_activation,
        device=device, torch=torch, functional=functional,
    )
    positives = _embed_batch(
        model, tokenizer, [pair["positive_text"] for pair in batch],
        role="passage", input_format=input_format, max_length=max_length,
        dimensions=dimensions, pooling_activation=pooling_activation,
        device=device, torch=torch, functional=functional,
    )
    negatives = _embed_batch(
        model, tokenizer, [pair["negative_text"] for pair in batch],
        role="passage", input_format=input_format, max_length=max_length,
        dimensions=dimensions, pooling_activation=pooling_activation,
        device=device, torch=torch, functional=functional,
    )
    logits = torch.stack(
        (
            (queries * positives).sum(dim=-1),
            (queries * negatives).sum(dim=-1),
        ),
        dim=1,
    ) / temperature
    labels = torch.zeros(len(batch), dtype=torch.long, device=device)
    return functional.cross_entropy(logits, labels)


def _prepare_examples(
    pairs_data: dict[str, Any], passages_data: dict[str, Any]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    passage_by_id = {row["chunk_id"]: row for row in passages_data["passages"]}
    train: list[dict[str, Any]] = []
    validation: list[dict[str, Any]] = []
    for pair in pairs_data["pairs"]:
        partition = pair.get("partition", "train")
        if partition not in {"train", "validation"}:
            raise ValueError(f"Training input must not contain {partition!r} triplets")
        positive = passage_by_id[pair["positive_passage_chunk_id"]]
        negative = passage_by_id[pair["negative_passage_chunk_id"]]
        example = {
            **pair,
            "positive_text": positive["text"],
            "negative_text": negative["text"],
        }
        (train if partition == "train" else validation).append(example)
    if not train or not validation:
        raise ValueError("Both train and validation triplets are required")
    return train, validation


def _evaluate(
    model: Any,
    tokenizer: Any,
    examples: list[dict[str, Any]],
    *,
    batch_size: int,
    input_format: str,
    max_length: int,
    dimensions: int,
    pooling_activation: str,
    temperature: float,
    torch: Any,
    functional: Any,
) -> float:
    model.eval()
    losses = []
    with torch.inference_mode():
        for start in range(0, len(examples), batch_size):
            loss = _score_batch(
                model, tokenizer, examples[start:start + batch_size],
                input_format=input_format, max_length=max_length,
                dimensions=dimensions, pooling_activation=pooling_activation,
                temperature=temperature, torch=torch, functional=functional,
            )
            if not torch.isfinite(loss):
                raise RuntimeError("Validation loss is non-finite")
            losses.append(loss.item())
    return sum(losses) / len(losses)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--pairs", type=Path, required=True)
    parser.add_argument("--passages", type=Path, required=True)
    parser.add_argument("--output", type=Path, help="New safetensors adapter output")
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--authorize-gpu-training", action="store_true")
    parser.add_argument("--confirm-human-approved-labels", action="store_true")
    parser.add_argument("--confirm-model-parity", action="store_true")
    parser.add_argument("--experimental-ai-labels", action="store_true")
    parser.add_argument("--confirm-local-runtime-parity", action="store_true")
    parser.add_argument("--model-path", type=Path, default=MODEL_PATH)
    parser.add_argument(
        "--input-format",
        choices=("prefix", "raw", "nemotron_chat"),
        default=EmbeddingConfig.from_env().input_format,
    )
    parser.add_argument(
        "--pooling-activation",
        choices=("identity", "tanh"),
        help="Must match the verified production pooling path.",
    )
    parser.add_argument("--dimensions", type=int, default=1024)
    parser.add_argument("--max-length", type=int, default=1024)
    parser.add_argument("--epochs", type=int, default=1)
    parser.add_argument("--batch-size", type=int, default=1)
    parser.add_argument("--learning-rate", type=float, default=1e-5)
    parser.add_argument("--temperature", type=float, default=0.05)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--minimum-free-gpu-mib", type=int, default=34000)
    args = parser.parse_args()

    inventory = _read_json(args.inventory)
    review = _read_json(args.review)
    pairs_data = _read_json(args.pairs)
    passages_data = _read_json(args.passages)
    counts = validate_pairs(inventory, review, pairs_data)
    passage_counts = validate_passage_references(pairs_data, passages_data)
    if args.validate_only:
        print(json.dumps({
            **counts,
            **passage_counts,
            "status": pairs_data.get("status"),
            "training_ready": pairs_data.get("training_ready", False),
            "model_loaded": False,
            "gpu_used": False,
        }))
        return

    training_gate(
        pairs_data,
        authorize_gpu_training=args.authorize_gpu_training,
        confirm_human_labels=args.confirm_human_approved_labels,
        confirm_model_parity=args.confirm_model_parity,
        pooling_activation=args.pooling_activation,
        experimental_ai_labels=args.experimental_ai_labels,
        confirm_local_runtime_parity=args.confirm_local_runtime_parity,
    )
    if args.output is None:
        raise ValueError("--output is required for training")
    if args.output.exists() or Path(f"{args.output}.metrics.json").exists():
        raise FileExistsError("Refusing to overwrite an existing training output")
    if not args.model_path.is_dir():
        raise FileNotFoundError(f"Pinned local model checkpoint missing: {args.model_path}")
    if args.epochs < 1 or args.batch_size < 1 or args.dimensions < 1 or args.max_length < 1:
        raise ValueError("Epochs, batch size, dimensions and max length must be positive")
    if args.learning_rate <= 0 or args.temperature <= 0:
        raise ValueError("Learning rate and temperature must be positive")

    import torch
    import torch.nn.functional as functional
    from safetensors.torch import load_file, save_file
    from transformers import AutoModel, AutoProcessor

    if not torch.cuda.is_available():
        raise RuntimeError("GPU training requires an available CUDA device")
    free_bytes, _ = torch.cuda.mem_get_info()
    free_mib = free_bytes // 1024**2
    if free_mib < args.minimum_free_gpu_mib:
        raise RuntimeError(
            f"Insufficient free GPU memory: {free_mib} MiB; "
            f"required {args.minimum_free_gpu_mib} MiB"
        )

    train, validation = _prepare_examples(pairs_data, passages_data)
    random.seed(args.seed)
    torch.manual_seed(args.seed)
    processor = AutoProcessor.from_pretrained(
        str(args.model_path),
        local_files_only=True,
    )
    model = AutoModel.from_pretrained(
        str(args.model_path),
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
        raise RuntimeError(f"Expected trainable parameters missing: {sorted(TRAINABLE - set(selected))}")
    optimizer = torch.optim.AdamW(selected.values(), lr=args.learning_rate)
    tokenizer = processor.tokenizer
    history = []
    initial = {name: parameter.detach().clone() for name, parameter in selected.items()}

    for epoch in range(args.epochs):
        model.train()
        random.shuffle(train)
        epoch_losses = []
        for start in range(0, len(train), args.batch_size):
            batch = train[start:start + args.batch_size]
            optimizer.zero_grad(set_to_none=True)
            loss = _score_batch(
                model, tokenizer, batch,
                input_format=args.input_format, max_length=args.max_length,
                dimensions=args.dimensions, pooling_activation=args.pooling_activation,
                temperature=args.temperature, torch=torch, functional=functional,
            )
            if not torch.isfinite(loss):
                raise RuntimeError("Training loss is non-finite")
            loss.backward()
            for name, parameter in selected.items():
                if (
                    parameter.grad is None
                    or not torch.isfinite(parameter.grad).all()
                    or not torch.count_nonzero(parameter.grad)
                ):
                    raise RuntimeError(f"Missing, zero or non-finite gradient: {name}")
            torch.nn.utils.clip_grad_norm_(selected.values(), max_norm=1.0)
            optimizer.step()
            epoch_losses.append(loss.item())
        validation_loss = _evaluate(
            model, tokenizer, validation,
            batch_size=args.batch_size, input_format=args.input_format,
            max_length=args.max_length, dimensions=args.dimensions,
            pooling_activation=args.pooling_activation,
            temperature=args.temperature, torch=torch, functional=functional,
        )
        history.append({
            "epoch": epoch + 1,
            "train_loss": sum(epoch_losses) / len(epoch_losses),
            "validation_loss": validation_loss,
        })

    if not all(torch.any(parameter.detach() != initial[name]) for name, parameter in selected.items()):
        raise RuntimeError("Training did not change every selected parameter")
    weights = {name: parameter.detach().cpu().contiguous() for name, parameter in selected.items()}
    output_fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(output_fd)
    save_file(weights, str(args.output), metadata={
        "base_revision": MODEL_REVISION,
        "dimensions": str(args.dimensions),
        "input_format": args.input_format,
        "pooling_activation": args.pooling_activation or "",
        "dataset_records_sha256": inventory["records_sha256"],
        "dataset_status": pairs_data["status"],
        "purpose": "experimental-not-production" if args.experimental_ai_labels else "human-approved-pilot",
        "parity_scope": "local-runtime-only" if args.experimental_ai_labels else "confirmed-production",
        "pairs_sha256": hashlib.sha256(args.pairs.read_bytes()).hexdigest(),
        "passages_sha256": hashlib.sha256(args.passages.read_bytes()).hexdigest(),
        "trainable_parameters": ",".join(sorted(TRAINABLE)),
    })
    restored = load_file(str(args.output))
    if set(restored) != TRAINABLE or any(
        not torch.equal(restored[name], weights[name]) for name in TRAINABLE
    ):
        raise RuntimeError("Training checkpoint failed its round-trip check")
    metrics_path = Path(f"{args.output}.metrics.json")
    metrics = {
        "base_revision": MODEL_REVISION,
        "dataset_records_sha256": inventory["records_sha256"],
        "dataset_status": pairs_data["status"],
        "experimental_ai_labels": args.experimental_ai_labels,
        "parity_scope": "local-runtime-only" if args.experimental_ai_labels else "confirmed-production",
        "pairs_sha256": hashlib.sha256(args.pairs.read_bytes()).hexdigest(),
        "passages_sha256": hashlib.sha256(args.passages.read_bytes()).hexdigest(),
        "parameters": {
            "input_format": args.input_format,
            "pooling_activation": args.pooling_activation,
            "dimensions": args.dimensions,
            "max_length": args.max_length,
            "epochs": args.epochs,
            "batch_size": args.batch_size,
            "learning_rate": args.learning_rate,
            "temperature": args.temperature,
            "seed": args.seed,
        },
        "training_pairs": len(train),
        "validation_pairs": len(validation),
        "validation_events": len({
            pair["event_id"] for pair in validation
        }),
        "history": history,
        "limitations": [
            "Validation is diagnostic only and does not replace an independent prospective test.",
            "Local-runtime parity does not establish parity with the production service."
            if args.experimental_ai_labels else "Production parity requires independent verification.",
        ],
    }
    fd = os.open(metrics_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        json.dump(metrics, file, ensure_ascii=False, indent=2)
        file.write("\n")
    print(json.dumps({
        "output": str(args.output),
        "metrics": str(metrics_path),
        "history": history,
        "peak_gpu_mib": torch.cuda.max_memory_allocated() // 1024**2,
    }))


if __name__ == "__main__":
    main()
