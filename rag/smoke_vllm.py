"""Live smoke and 1024-dim quality check against the local vLLM Nemotron server."""

from __future__ import annotations

import argparse
import json
import math
import time
from typing import Any

from rag.embeddings import EmbeddingConfig, VLLMEmbeddingClient

DEFAULT_QUERY = "Qué ha pasado con la acampada por la vivienda en la plaza de Catalunya?"
DEFAULT_RELEVANT_PASSAGE = (
    "El desalojo de la acampada abre la puerta a la Navidad de plaza Catalunya\n\n"
    "La Guardia Urbana desalojó de madrugada la acampada por el derecho a la vivienda "
    "instalada en la plaza de Catalunya tras varias semanas de protesta."
)
DEFAULT_UNRELATED_PASSAGE = (
    "El Euríbor sube al 3,314% en noviembre y encarece las hipotecas variables\n\n"
    "El principal indicador de referencia para los préstamos hipotecarios en España "
    "cierra noviembre con un nuevo repunte mensual."
)


def cosine_dot(left: list[float], right: list[float]) -> float:
    """Compute cosine similarity between two L2-normalized vectors."""
    if len(left) != len(right) or not left:
        raise ValueError("Vectors must share a non-zero dimension")
    return sum(a * b for a, b in zip(left, right))


def run_vllm_smoke(
    *,
    base_url: str | None = None,
    model: str | None = None,
    dims: int = 1024,
    input_format: str = "prefix",
    query: str = DEFAULT_QUERY,
    relevant_passage: str = DEFAULT_RELEVANT_PASSAGE,
    unrelated_passage: str = DEFAULT_UNRELATED_PASSAGE,
    client: VLLMEmbeddingClient | None = None,
) -> dict[str, Any]:
    """Send a query and two passages to vLLM and verify 1024d norms and ranking."""
    base_cfg = EmbeddingConfig.from_env()
    cfg = EmbeddingConfig(
        base_url=base_url or base_cfg.base_url,
        model=model or base_cfg.model,
        model_version=base_cfg.model_version,
        dims=dims,
        batch_size=base_cfg.batch_size,
        input_format=input_format,
        send_dimensions_param=base_cfg.send_dimensions_param,
        timeout_seconds=base_cfg.timeout_seconds,
        api_key=base_cfg.api_key,
    )
    emb_client = client or VLLMEmbeddingClient(config=cfg)

    t0 = time.monotonic()
    q_vec = emb_client.embed_texts([query], role="query")[0]
    p_vecs = emb_client.embed_texts([relevant_passage, unrelated_passage], role="passage")
    elapsed_ms = round((time.monotonic() - t0) * 1000.0, 2)

    rel_vec, unrel_vec = p_vecs[0], p_vecs[1]
    norms = [
        round(math.sqrt(sum(x * x for x in vec)), 6)
        for vec in (q_vec, rel_vec, unrel_vec)
    ]
    sim_relevant = round(cosine_dot(q_vec, rel_vec), 6)
    sim_unrelated = round(cosine_dot(q_vec, unrel_vec), 6)

    if len(q_vec) != dims or len(rel_vec) != dims or len(unrel_vec) != dims:
        raise RuntimeError(f"Expected {dims} dimensions, got {[len(q_vec), len(rel_vec), len(unrel_vec)]}")
    if sim_relevant <= sim_unrelated:
        raise RuntimeError(
            f"Smoke ranking failed ({input_format}): relevant={sim_relevant} <= unrelated={sim_unrelated}"
        )

    return {
        "endpoint": cfg.embeddings_endpoint,
        "model": cfg.model,
        "dims": dims,
        "input_format": input_format,
        "norms": norms,
        "cosine_relevant": sim_relevant,
        "cosine_unrelated": sim_unrelated,
        "margin": round(sim_relevant - sim_unrelated, 6),
        "elapsed_ms": elapsed_ms,
        "status": "ok",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Smoke test for live vLLM Nemotron 1024-dim embeddings."
    )
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--dims", type=int, default=1024)
    parser.add_argument(
        "--formats",
        nargs="+",
        default=["prefix", "nemotron_chat"],
        help="Input formats to compare against the live vLLM server.",
    )
    args = parser.parse_args(argv)

    results = [
        run_vllm_smoke(
            base_url=args.base_url,
            model=args.model,
            dims=args.dims,
            input_format=fmt,
        )
        for fmt in args.formats
    ]
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
