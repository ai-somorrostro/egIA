"""Load pinned Nemotron weights through vLLM and check embedding shape and norm."""

from __future__ import annotations

import numpy as np
from transformers import AutoProcessor
from vllm import LLM
from vllm.config import PoolerConfig

MODEL_ID = "nvidia/Nemotron-3.5-Embed-8B-BF16"
MODEL_REVISION = "781e779ee4ca9c2d2a4f38321993556baeab49a1"
TEXTS = (
    ("query:", "What is a healthy daily protein intake?"),
    ("passage:", "Adults need protein as part of a balanced diet."),
)


def main() -> None:
    processor = AutoProcessor.from_pretrained(
        MODEL_ID,
        revision=MODEL_REVISION,
    )
    model = LLM(
        model=MODEL_ID,
        revision=MODEL_REVISION,
        dtype="bfloat16",
        pooler_config=PoolerConfig(
            task="embed",
            pooling_type="MEAN",
            use_activation=True,
        ),
        max_model_len=256,
        max_num_seqs=2,
        gpu_memory_utilization=0.7,
    )
    prompts = []
    for prefix, text in TEXTS:
        conversation = [
            {"role": "system", "content": prefix},
            {"role": "user", "content": [{"type": "text", "text": text}]},
        ]
        prompts.append(
            {
                "prompt": processor.apply_chat_template(
                    conversation,
                    tokenize=False,
                )
            }
        )

    outputs = model.embed(prompts, tokenization_kwargs={"add_special_tokens": False})
    embeddings = np.asarray(
        [result.outputs.embedding for result in outputs],
        dtype=np.float32,
    )
    norms = np.linalg.norm(embeddings, axis=1)
    if embeddings.shape != (2, 4096) or not np.allclose(
        norms, np.ones_like(norms), atol=1e-3
    ):
        raise RuntimeError(
            f"Unexpected Nemotron smoke output: shape={embeddings.shape}, "
            f"norms={norms.tolist()}"
        )
    print(f"nemotron shape={embeddings.shape} norms={norms.tolist()}")


if __name__ == "__main__":
    main()
