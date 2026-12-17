"""Pinned local Nemotron training configuration shared by smoke and data trainers."""

from pathlib import Path

MODEL_REVISION = "781e779ee4ca9c2d2a4f38321993556baeab49a1"
MODEL_PATH = (
    Path.home()
    / ".cache/egia-embeddings/huggingface/models--nvidia--Nemotron-3.5-Embed-8B-BF16"
    / f"snapshots/{MODEL_REVISION}"
)
TRAINABLE = {
    "language_model.layers.33.self_attn.q_proj.weight",
    "language_model.layers.33.self_attn.v_proj.weight",
}
