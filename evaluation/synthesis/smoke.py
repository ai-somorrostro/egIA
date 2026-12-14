"""Record minimal local inference without evaluating benchmark cases."""

from __future__ import annotations

import argparse
import gc
import importlib.metadata
import json
import resource
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import Request, urlopen

from evaluation.judge.client import LocalJudgeClient, LocalServerProfile
from evaluation.judge.config import LLAMA_SERVER
from evaluation.synthesis.contracts import canonical_hash
from evaluation.synthesis.corpus import _object, _string
from evaluation.synthesis.dataset import _items, atomic_write_json
from evaluation.synthesis.models import SPECS, TRANSFORMERS_PYTHON, preflight_profile

MESSAGES = [{"role": "user", "content": "Responde únicamente con la palabra listo."}]
MAX_OUTPUT_TOKENS = 64


def _transformers(
    profile: dict[str, object], messages: list[dict[str, str]], *,
    max_output_tokens: int = MAX_OUTPUT_TOKENS, context_size: int | None = None,
) -> dict[str, object]:
    if Path(sys.executable).resolve() != TRANSFORMERS_PYTHON.resolve():
        raise RuntimeError("Run Transformers inference using its isolated interpreter")
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    if not torch.cuda.is_available():
        raise RuntimeError("Transformers inference requires the available CUDA GPU")
    snapshot = _string(profile.get("snapshot_path"), "snapshot_path")
    torch.manual_seed(42)
    torch.cuda.reset_peak_memory_stats()
    started = time.monotonic()
    model = inputs = generated = None
    try:
        tokenizer = AutoTokenizer.from_pretrained(
            snapshot, local_files_only=True, trust_remote_code=False,
        )
        model = AutoModelForCausalLM.from_pretrained(
            snapshot, local_files_only=True, trust_remote_code=False,
            dtype=torch.bfloat16, device_map={"": 0},
        ).eval()
        load_s = time.monotonic() - started
        template_options = {"enable_thinking": False} if profile.get("profile_id") == "granite" else {}
        inputs = tokenizer.apply_chat_template(
            messages, tokenize=True, add_generation_prompt=True,
            return_dict=True, return_tensors="pt", **template_options,
        ).to(model.device)
        prompt_tokens = inputs["input_ids"].shape[-1]
        if context_size is not None and prompt_tokens + max_output_tokens > context_size:
            raise ValueError("Native prompt and output reservation exceed the context budget")
        torch.cuda.synchronize()
        started = time.monotonic()
        with torch.inference_mode():
            generated = model.generate(
                **inputs, do_sample=False, num_beams=1, repetition_penalty=1.0,
                no_repeat_ngram_size=0, max_new_tokens=max_output_tokens,
            )
        torch.cuda.synchronize()
        generation_s = time.monotonic() - started
        tokens = generated[0, prompt_tokens:].tolist()
        eos = model.generation_config.eos_token_id
        eos_ids = eos if isinstance(eos, list) else [eos]
        finish_reason = "stop" if tokens and tokens[-1] in eos_ids else "length"
        result = {
            "text": tokenizer.decode(tokens, skip_special_tokens=True),
            "output_token_ids": tokens, "prompt_tokens": prompt_tokens,
            "output_tokens": len(tokens), "finish_reason": finish_reason,
            "load_s": load_s, "generation_s": generation_s,
            "peak_torch_allocated_bytes": torch.cuda.max_memory_allocated(),
            "peak_torch_reserved_bytes": torch.cuda.max_memory_reserved(),
            "torch_version": torch.__version__,
            "transformers_version": importlib.metadata.version("transformers"),
        }
    finally:
        if model is not None:
            del model
        inputs = generated = None
        gc.collect()
        torch.cuda.empty_cache()
    return result


def _gpu_memory_mib(pid: int) -> int:
    usage = subprocess.run(
        ["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"],
        capture_output=True, text=True, check=True,
    )
    own = []
    for line in usage.stdout.splitlines():
        process, memory = (item.strip() for item in line.split(","))
        if int(process) == pid:
            own.append(int(memory))
    if not own:
        raise RuntimeError(f"No GPU memory observation for owned server PID {pid}")
    return sum(own)


def _gguf(
    profile: dict[str, object], messages: list[dict[str, str]], *,
    max_output_tokens: int = MAX_OUTPUT_TOKENS, context_size: int = 4096,
    enforce_budget: bool = False,
) -> dict[str, object]:
    weights = _items(profile.get("weights"), "weights")
    if len(weights) != 1:
        raise ValueError("GGUF smoke requires one verified artifact")
    artifact = _object(weights[0], "artifact")
    model = Path(_string(profile.get("snapshot_path"), "snapshot_path")) / _string(
        artifact.get("filename"), "filename"
    )
    server_profile = LocalServerProfile(model, LLAMA_SERVER, context_size)
    template_options = {"enable_thinking": False} if profile.get("profile_id") == "bolt" else {}
    started = time.monotonic()
    with LocalJudgeClient(profile=server_profile) as client:
        load_s = time.monotonic() - started
        if client.process is None:
            raise RuntimeError("Owned model server did not start")
        if enforce_budget:
            from evaluation.synthesis.context import llama_server_counter

            prompt_tokens = (
                llama_server_counter(client.port, enable_thinking=False)(messages)
                if template_options else llama_server_counter(client.port)(messages)
            )
            if prompt_tokens + max_output_tokens > context_size:
                raise ValueError("Native prompt and output reservation exceed the context budget")
        server_pid = client.process.pid
        memory_after_load = _gpu_memory_mib(server_pid)
        payload = {
            "model": profile["repository"], "messages": messages,
            "temperature": 0.0, "seed": 42, "max_tokens": max_output_tokens,
            "repeat_penalty": 1.0, "frequency_penalty": 0.0, "presence_penalty": 0.0,
        }
        if template_options:
            payload["chat_template_kwargs"] = template_options
        request = Request(
            f"http://127.0.0.1:{client.port}/v1/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        started = time.monotonic()
        with urlopen(request, timeout=600) as response:
            completion = json.load(response)
        generation_s = time.monotonic() - started
        memory_after_generation = _gpu_memory_mib(server_pid)
    record = _object(completion, "chat completion")
    choices = _items(record.get("choices"), "choices")
    if len(choices) != 1:
        raise ValueError("GGUF smoke requires one completion")
    choice = _object(choices[0], "choice")
    message = _object(choice.get("message"), "message")
    text = message.get("content")
    if not isinstance(text, str):
        raise ValueError("Completion text must be a string")
    return {
        "text": text,
        "finish_reason": choice.get("finish_reason"),
        "load_s": load_s, "generation_s": generation_s,
        "completion": completion, "server_context_size": server_profile.context_size,
        "server_closed": client.process is None,
        "server_gpu_memory_mib_after_load": memory_after_load,
        "server_gpu_memory_mib_after_generation": memory_after_generation,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=[spec.profile_id for spec in SPECS])
    parser.add_argument("--accept-gemma-terms", action="store_true")
    parser.add_argument("--manifest", type=Path, default=Path(__file__).with_name("models.json"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"Smoke output already exists: {args.output}")
    profile = preflight_profile(
        args.profile, accept_gemma_terms=args.accept_gemma_terms, manifest_path=args.manifest,
    )
    messages = MESSAGES
    if args.profile == "qwen3":
        messages = [{"role": "user", "content": MESSAGES[0]["content"] + " /no_think"}]
    started = time.monotonic()
    result = (
        _gguf(profile, messages)
        if profile["format"] == "gguf"
        else _transformers(profile, messages)
    )
    output = {
        "schema_version": 1, "scope": "inference smoke, not benchmark evaluation",
        "profile_id": args.profile, "profile_sha256": canonical_hash(profile),
        "messages": messages,
        "settings": {
            "max_output_tokens": MAX_OUTPUT_TOKENS, "greedy": True, "seed": 42,
            "enable_thinking": False if args.profile in {"granite", "bolt"} else None,
        },
        "result": result,
        "elapsed_s": time.monotonic() - started,
        "client_peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    }
    atomic_write_json(args.output, output)
    if not isinstance(result["text"], str) or not result["text"].strip():
        raise ValueError("Smoke inference returned no visible text")
    if result["finish_reason"] != "stop":
        raise ValueError("Smoke output did not finish normally; raw output was preserved")
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
