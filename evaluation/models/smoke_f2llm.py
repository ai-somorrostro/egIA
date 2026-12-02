"""Load pinned F2LLM weights and check query/document embedding shape and norm."""

from __future__ import annotations

import torch
import torch.nn.functional as F
from transformers import AutoModel, AutoTokenizer

MODEL_ID = "codefuse-ai/F2LLM-v2-8B"
MODEL_REVISION = "2f1beedbb8dca5318a76dce6e33576aff8cc6e98"
QUERY_INSTRUCTION = (
    "Instruct: Given a question, retrieve passages that can help answer the question\n"
    "Query: "
)


def main() -> None:
    if not torch.cuda.is_available():
        raise RuntimeError("F2LLM smoke test requires the available CUDA GPU")

    tokenizer = AutoTokenizer.from_pretrained(
        MODEL_ID,
        revision=MODEL_REVISION,
    )
    model = AutoModel.from_pretrained(
        MODEL_ID,
        revision=MODEL_REVISION,
        torch_dtype=torch.bfloat16,
        device_map={"": 0},
    ).eval()
    texts = [
        QUERY_INSTRUCTION + "What is a healthy daily protein intake?",
        "Adults need protein as part of a balanced diet.",
    ]
    inputs = tokenizer(
        texts,
        padding=True,
        return_tensors="pt",
    ).to(model.device)
    with torch.inference_mode():
        hidden = model(**inputs).last_hidden_state
        final_positions = inputs["attention_mask"].sum(dim=1) - 1
        embeddings = hidden[
            torch.arange(len(texts), device=model.device),
            final_positions,
        ]
        embeddings = F.normalize(embeddings.float(), p=2, dim=1)

    norms = embeddings.norm(dim=1)
    if embeddings.shape != (2, 4096) or not torch.allclose(
        norms, torch.ones_like(norms), atol=1e-3
    ):
        raise RuntimeError(
            f"Unexpected F2LLM smoke output: shape={tuple(embeddings.shape)}, "
            f"norms={norms.tolist()}"
        )
    print(f"f2llm shape={tuple(embeddings.shape)} norms={norms.tolist()}")


if __name__ == "__main__":
    main()
