"""Persistent, model-isolated embedding worker using JSON-lines over stdio."""

from __future__ import annotations

import argparse
import base64
import contextlib
import json
import math
import os
import sys
import traceback
from array import array
from pathlib import Path
from typing import Any, TextIO

from evaluation.benchmark.config import MODEL_SPECS
from evaluation.benchmark.prompts import format_text
from evaluation.dataset.preprocessing import TokenizerBudget, chunk_article

PROTOCOL_OUT: TextIO | None = None


def _isolate_protocol_stream() -> None:
    global PROTOCOL_OUT
    sys.stdout.flush()
    protocol_fd = os.dup(sys.stdout.fileno())
    PROTOCOL_OUT = os.fdopen(
        protocol_fd, "w", encoding="utf-8", buffering=1
    )
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.stdout = sys.stderr


def _normalized_vectors(values: Any, dimensions: int, model: str) -> list[list[float]]:
    vectors = values.tolist() if hasattr(values, "tolist") else values
    result: list[list[float]] = []
    for vector in vectors:
        row = [float(value) for value in vector]
        if len(row) != dimensions:
            raise RuntimeError(
                f"{model} returned {len(row)} dimensions; expected {dimensions}"
            )
        norm = math.sqrt(sum(value * value for value in row))
        if not math.isclose(norm, 1.0, rel_tol=1e-3, abs_tol=1e-3):
            raise RuntimeError(f"{model} returned a non-normalized vector: norm={norm}")
        result.append(row)
    return result


class EmbeddingAdapter:
    def __init__(self, model_name: str, *, tokenizer_only: bool = False):
        self.model_name = model_name
        self.spec = MODEL_SPECS[model_name]
        self.tokenizer_only = tokenizer_only
        self.tokenizer = None
        self.model = None
        self.processor = None
        self.last_token_counts: list[int] = []
        self.metadata: dict[str, object] = {
            "model": model_name,
            "model_revision": self.spec["revision"],
            "precision": self.spec["precision"],
            "dimensions": self.spec["dimensions"],
            "max_input_tokens": self.spec["max_tokens"],
        }
        self._load()

    def close(self) -> None:
        if self.model_name == "nemotron" and self.model is not None:
            self.model.llm_engine.engine_core.shutdown(timeout=60)

    def _load(self) -> None:
        if self.model_name == "nomic":
            self._load_nomic()
        elif self.model_name == "f2llm":
            self._load_f2llm()
        elif self.model_name == "nemotron":
            if self.tokenizer_only:
                raise ValueError("Tokenizer-only mode is supported only by Nomic")
            self._load_nemotron()
        elif self.model_name == "harrier":
            if self.tokenizer_only:
                raise ValueError("Tokenizer-only mode is supported only by Nomic")
            self.metadata["runtime"] = (
                f"llama.cpp {self.spec['runtime_revision']} HTTP embedding server"
            )
        else:
            raise ValueError(f"Unknown embedding model: {self.model_name}")

    def _require_cuda(self, torch: Any) -> None:
        if not torch.cuda.is_available():
            raise RuntimeError(f"{self.model_name} benchmark requires CUDA")
        self.metadata["device"] = torch.cuda.get_device_name(0)

    def _load_nomic(self) -> None:
        import torch
        import torch.nn.functional as functional
        from transformers import AutoModel, AutoTokenizer

        model_path = str(self.spec["snapshot"])
        if not Path(model_path).is_dir():
            raise FileNotFoundError(f"Pinned Nomic snapshot missing: {model_path}")
        self.tokenizer = AutoTokenizer.from_pretrained(
            model_path, local_files_only=True
        )
        if not self.tokenizer_only:
            self._require_cuda(torch)
            self.model = AutoModel.from_pretrained(
                model_path,
                code_revision=str(self.spec["code_revision"]),
                trust_remote_code=True,
                use_safetensors=True,
                local_files_only=True,
            ).to("cuda").eval()
            self.metadata.update(
                runtime=f"transformers {self._package_version('transformers')}",
                torch_version=torch.__version__,
                precision=str(next(self.model.parameters()).dtype),
                remote_code_revision=self.spec["code_revision"],
            )
        else:
            self.metadata["runtime"] = "Nomic tokenizer (Transformers)"
        self._torch = torch
        self._functional = functional

    def _load_f2llm(self) -> None:
        import torch
        import torch.nn.functional as functional
        from transformers import AutoModel, AutoTokenizer

        model_path = str(self.spec["snapshot"])
        if not Path(model_path).is_dir():
            raise FileNotFoundError(f"Pinned F2LLM snapshot missing: {model_path}")
        self._require_cuda(torch)
        self.tokenizer = AutoTokenizer.from_pretrained(
            model_path, local_files_only=True
        )
        self.model = AutoModel.from_pretrained(
            model_path,
            torch_dtype=torch.bfloat16,
            device_map={"": 0},
            local_files_only=True,
        ).eval()
        self.metadata.update(
            runtime=f"transformers {self._package_version('transformers')}",
            torch_version=torch.__version__,
            precision=str(next(self.model.parameters()).dtype),
        )
        self._torch = torch
        self._functional = functional

    def _load_nemotron(self) -> None:
        import torch
        from transformers import AutoProcessor
        from vllm import LLM
        from vllm.config import PoolerConfig

        model_path = str(self.spec["snapshot"])
        if not Path(model_path).is_dir():
            raise FileNotFoundError(f"Pinned Nemotron snapshot missing: {model_path}")
        self._require_cuda(torch)
        self.processor = AutoProcessor.from_pretrained(
            model_path, local_files_only=True
        )
        self.tokenizer = self.processor.tokenizer
        self.model = LLM(
            model=model_path,
            dtype="bfloat16",
            pooler_config=PoolerConfig(
                task="embed",
                pooling_type="MEAN",
                use_activation=True,
            ),
            max_model_len=int(self.spec["max_tokens"]),
            max_num_seqs=8,
            gpu_memory_utilization=0.7,
        )
        self.metadata.update(
            runtime=f"vllm {self._package_version('vllm')}",
            torch_version=torch.__version__,
            chat_template="AutoProcessor.apply_chat_template",
        )
        self._torch = torch

    @staticmethod
    def _package_version(package: str) -> str:
        from importlib.metadata import version

        return version(package)

    def make_chunks(self, articles: list[dict[str, str]]) -> list[dict[str, object]]:
        if self.model_name != "nomic" or self.tokenizer is None:
            raise RuntimeError("The shared chunk policy requires the Nomic tokenizer")

        def count_tokens(text: str) -> int:
            return len(
                self.tokenizer(
                    text, add_special_tokens=True, verbose=False
                )["input_ids"]
            )

        budget = TokenizerBudget(
            name="nomic",
            count_tokens=count_tokens,
            document_prefix="search_document: ",
        )
        chunks: list[dict[str, object]] = []
        for article in articles:
            chunks.extend(
                chunk_article(
                    article["article_id"],
                    article["text"],
                    [budget],
                    max_tokens=480,
                )
            )
        return chunks

    def _format(self, role: str, text: str) -> str:
        if self.model_name != "nemotron":
            return format_text(self.model_name, role, text)
        prefix = "query:" if role == "query" else "passage:"
        conversation = [
            {"role": "system", "content": prefix},
            {"role": "user", "content": [{"type": "text", "text": text}]},
        ]
        return self.processor.apply_chat_template(
            conversation, tokenize=False
        )

    def _check_lengths(self, texts: list[str], role: str) -> list[str]:
        formatted = [self._format(role, text) for text in texts]
        counts = []
        for index, text in enumerate(formatted):
            if self.model_name == "harrier":
                import urllib.request

                payload = json.dumps(
                    {
                        "content": text,
                        "add_special": True,
                        "parse_special": True,
                    }
                ).encode("utf-8")
                request = urllib.request.Request(
                    "http://127.0.0.1:8080/tokenize",
                    data=payload,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(request, timeout=60) as response:
                    length = len(json.load(response)["tokens"])
            else:
                length = len(
                    self.tokenizer(
                        text,
                        add_special_tokens=self.model_name != "nemotron",
                    )["input_ids"]
                )
            if length > int(self.spec["max_tokens"]):
                raise ValueError(
                    f"{self.model_name} {role} input {index} has {length} tokens; "
                    f"limit is {self.spec['max_tokens']}"
                )
            counts.append(length)
        self.last_token_counts = counts
        return formatted

    def embed(self, role: str, texts: list[str]) -> list[list[float]]:
        if self.tokenizer_only:
            raise RuntimeError("Cannot embed in tokenizer-only mode")
        formatted = self._check_lengths(texts, role)
        if self.model_name == "harrier":
            import urllib.request

            payload = json.dumps({"input": formatted}).encode("utf-8")
            request = urllib.request.Request(
                "http://127.0.0.1:8080/v1/embeddings",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=300) as response:
                output = json.load(response)
            embeddings = [
                item["embedding"]
                for item in sorted(output["data"], key=lambda item: item["index"])
            ]
        elif self.model_name == "nemotron":
            prompts = [{"prompt": text} for text in formatted]
            outputs = self.model.embed(
                prompts, tokenization_kwargs={"add_special_tokens": False}
            )
            embeddings = [result.outputs.embedding for result in outputs]
        else:
            torch = self._torch
            inputs = self.tokenizer(
                formatted,
                padding=True,
                truncation=False,
                return_tensors="pt",
            ).to(self.model.device)
            with torch.inference_mode():
                hidden = self.model(**inputs).last_hidden_state
                if self.model_name == "nomic":
                    mask = inputs["attention_mask"].unsqueeze(-1).to(hidden.dtype)
                    vectors = (
                        hidden * mask
                    ).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-9)
                else:
                    final_positions = inputs["attention_mask"].sum(dim=1) - 1
                    vectors = hidden[
                        torch.arange(len(formatted), device=self.model.device),
                        final_positions,
                    ]
                embeddings = self._functional.normalize(
                    vectors.float(), p=2, dim=1
                )
        return _normalized_vectors(
            embeddings, int(self.spec["dimensions"]), self.model_name
        )


def _write_response(value: dict[str, object]) -> None:
    if PROTOCOL_OUT is None:
        raise RuntimeError("Worker protocol stream is not initialized")
    PROTOCOL_OUT.write(json.dumps(value, separators=(",", ":")) + "\n")
    PROTOCOL_OUT.flush()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=sorted(MODEL_SPECS))
    parser.add_argument("--tokenizer-only", action="store_true")
    args = parser.parse_args()

    _isolate_protocol_stream()
    try:
        with contextlib.redirect_stdout(sys.stderr):
            adapter = EmbeddingAdapter(args.model, tokenizer_only=args.tokenizer_only)
    except Exception as error:
        traceback.print_exc(file=sys.stderr)
        _write_response({"error": f"{type(error).__name__}: {error}"})
        raise
    _write_response({"ready": True, "metadata": adapter.metadata})
    try:
        for line in sys.stdin:
            try:
                request = json.loads(line)
                operation = request.get("operation")
                if operation == "chunk":
                    result = adapter.make_chunks(request["articles"])
                    _write_response({"chunks": result})
                elif operation == "embed":
                    with contextlib.redirect_stdout(sys.stderr):
                        vectors = adapter.embed(request["role"], request["texts"])
                    packed = array("f", (value for vector in vectors for value in vector))
                    _write_response(
                        {
                            "shape": [len(vectors), int(adapter.spec["dimensions"])],
                            "input_token_counts": adapter.last_token_counts,
                            "vectors_f32_base64": base64.b64encode(
                                packed.tobytes()
                            ).decode("ascii"),
                        }
                    )
                else:
                    raise ValueError(f"Unknown worker operation: {operation}")
            except Exception as error:
                traceback.print_exc(file=sys.stderr)
                _write_response({"error": f"{type(error).__name__}: {error}"})
                raise
    finally:
        adapter.close()


if __name__ == "__main__":
    main()
