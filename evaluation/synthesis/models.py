"""Resolve immutable model profiles and verify external, authorized artifacts."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.request import urlopen

from evaluation.benchmark.config import harrier_environment
from evaluation.judge.client import LLAMA_CPP_REVISION
from evaluation.judge.config import HF_HOME as JUDGE_CACHE
from evaluation.judge.config import LLAMA_SERVER
from evaluation.synthesis.contracts import _digest, text_hash
from evaluation.synthesis.corpus import _object, _string
from evaluation.synthesis.dataset import PROJECT_ROOT, _integer, _items, atomic_write_json
from evaluation.synthesis.gemma import FILENAME as GEMMA_FILENAME
from evaluation.synthesis.gemma import REPOSITORY as GEMMA_REPOSITORY
from evaluation.synthesis.gemma import REVISION as GEMMA_REVISION

CACHE = Path.home() / ".cache/egia-synthesis/huggingface"
TRANSFORMERS_PYTHON = Path.home() / ".cache/egia-embeddings/venvs/f2llm/bin/python"
TRANSFORMERS_FILES = (
    "config.json", "generation_config.json", "model.safetensors",
    "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json",
    "merges.txt", "vocab.json", "README.md",
)
GRANITE_FILES = (
    "config.json", "generation_config.json", "model.safetensors.index.json",
    "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json",
    "merges.txt", "vocab.json", "chat_template.jinja", "README.md",
)


@dataclass(frozen=True)
class ModelSpec:
    profile_id: str
    role: str
    repository: str
    revision: str
    precision: str
    license: str
    gguf_filename: str | None = None
    access_blocked: bool = False

    @property
    def cache(self) -> Path:
        return JUDGE_CACHE if self.profile_id == "qwen3" else CACHE

    @property
    def snapshot(self) -> Path:
        return (
            self.cache / f"models--{self.repository.replace('/', '--')}"
            / "snapshots" / self.revision
        )


SPECS = (
    ModelSpec(
        "smollm2", "candidate", "HuggingFaceTB/SmolLM2-360M-Instruct",
        "a10cc1512eabd3dde888204e902eca88bddb4951", "bfloat16", "apache-2.0",
    ),
    ModelSpec(
        "llama3", "excluded", "meta-llama/Meta-Llama-3-8B-Instruct",
        "8afb486c1db24fe5011ec46dfbe5b5dccdb575c2", "bfloat16", "llama3",
        access_blocked=True,
    ),
    ModelSpec(
        "llama32", "excluded", "meta-llama/Llama-3.2-3B-Instruct",
        "0cb88a4f764b7a12671c53f0838cd831a0843b95", "bfloat16", "llama3.2",
        access_blocked=True,
    ),
    ModelSpec(
        "qwen25", "candidate", "Qwen/Qwen2.5-1.5B-Instruct-GGUF",
        "91cad51170dc346986eccefdc2dd33a9da36ead9", "Q6_K", "apache-2.0",
        "qwen2.5-1.5b-instruct-q6_k.gguf",
    ),
    ModelSpec(
        "granite", "candidate", "ibm-granite/granite-4.2-8b",
        "a7042144125ce5ae64f89610e8289647fc000b9a", "bfloat16", "apache-2.0",
    ),
    ModelSpec(
        "bolt", "candidate", "nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB",
        "0e5d71fc20036486786f71befa103d23a97b79b1", "Q4_K_M", "openmdw-1.1",
        "Nemotron-3.5-Bolt-E4B-Q4_K_M.gguf",
    ),
    ModelSpec(
        "gemma", "judge_primary", GEMMA_REPOSITORY, GEMMA_REVISION,
        "Q6_K", "gemma", GEMMA_FILENAME,
    ),
    ModelSpec(
        "qwen3", "judge_secondary", "Qwen/Qwen3-8B-GGUF",
        "6cfbfc7d8ab95bf485c79fcc40be60930d5b4c8c", "Q6_K", "apache-2.0",
        "Qwen3-8B-Q6_K.gguf",
    ),
)


def check_authorization(spec: ModelSpec, *, accept_gemma_terms: bool) -> None:
    if spec.access_blocked:
        raise PermissionError(f"{spec.profile_id}: original checkpoint access is blocked")
    if spec.license == "gemma" and not accept_gemma_terms:
        raise PermissionError("gemma: explicit Gemma terms authorization is required")
    if spec.cache.resolve().is_relative_to(PROJECT_ROOT.resolve()):
        raise ValueError("Model cache must remain outside the repository")


def verify_artifact(path: Path, expected_sha256: str) -> None:
    with path.open("rb") as artifact:
        actual = hashlib.file_digest(artifact, "sha256").hexdigest()
    if actual != expected_sha256:
        raise ValueError(f"Model artifact SHA-256 mismatch: {path.name}")


def preflight_profile(
    profile_id: str,
    *,
    accept_gemma_terms: bool = False,
    manifest_path: Path = Path(__file__).with_name("models.json"),
) -> dict[str, object]:
    matches = [spec for spec in SPECS if spec.profile_id == profile_id]
    if len(matches) != 1:
        raise ValueError(f"Unknown model profile: {profile_id}")
    spec = matches[0]
    check_authorization(spec, accept_gemma_terms=accept_gemma_terms)
    manifest = _object(json.loads(manifest_path.read_text(encoding="utf-8")), "model manifest")
    if manifest.get("schema_version") != 1:
        raise ValueError("Unsupported model manifest schema")
    profiles = [
        _object(item, "profile")
        for item in _items(manifest.get("profiles"), "profiles")
    ]
    selected = [profile for profile in profiles if profile.get("profile_id") == profile_id]
    if len(selected) != 1:
        raise ValueError("Manifest must contain exactly one selected profile")
    profile = selected[0]
    for field in ("role", "repository", "revision", "precision", "license"):
        if profile.get(field) != getattr(spec, field):
            raise ValueError(f"Manifest {field} differs from selected profile: {profile_id}")
    if profile.get("status") != "artifacts_verified":
        raise PermissionError(f"Profile artifacts are not verified: {profile_id}")
    if profile.get("snapshot_path") != str(spec.snapshot):
        raise ValueError("Manifest snapshot path differs from external cache")
    for field in ("weights", "metadata_files"):
        records = _items(profile.get(field), field)
        if field == "weights" and not records:
            raise ValueError("A model profile requires weight artifacts")
        for item in records:
            artifact = _object(item, "artifact")
            name = _string(artifact.get("filename"), "artifact filename")
            if Path(name).name != name or "\\" in name:
                raise ValueError("Model artifacts must use root-level filenames")
            digest = _string(artifact.get("sha256"), "artifact SHA-256")
            _digest(digest, "artifact SHA-256")
            verify_artifact(spec.snapshot / name, digest)
    native = _object(profile.get("native"), "native model metadata")
    template = _string(native.get("chat_template"), "native chat template")
    if native.get("chat_template_sha256") != text_hash(template):
        raise ValueError("Manifest native template hash is inconsistent")
    return dict(profile)


def _metadata(spec: ModelSpec) -> dict[str, object]:
    url = f"https://huggingface.co/api/models/{spec.repository}/revision/{spec.revision}?blobs=true"
    with urlopen(url, timeout=60) as response:
        record = dict(_object(json.load(response), "model metadata"))
    if record.get("sha") != spec.revision:
        raise ValueError(f"Model metadata revision differs: {spec.profile_id}")
    card = _object(record.get("cardData"), "model card")
    license_name = card.get("license_name") if card.get("license") == "other" else card.get("license")
    if license_name != spec.license:
        raise ValueError(f"Model license differs from the selected profile: {spec.profile_id}")
    return record


def _weight_records(spec: ModelSpec, metadata: dict[str, object]) -> list[dict[str, object]]:
    weights = []
    for item in _items(metadata.get("siblings"), "model files"):
        record = _object(item, "model file")
        name = _string(record.get("rfilename"), "artifact filename")
        selected = name == spec.gguf_filename if spec.gguf_filename else (
            "/" not in name and name.endswith(".safetensors")
        )
        if selected:
            lfs = _object(record.get("lfs"), "weight LFS metadata")
            digest = _string(lfs.get("sha256"), "weight SHA-256")
            _digest(digest, "weight SHA-256")
            size = _integer(lfs.get("size"), "weight size")
            if size < 1:
                raise ValueError(f"Invalid weight size: {name}")
            weights.append({
                "filename": name,
                "sha256": digest,
                "size_bytes": size,
            })
    if not weights:
        raise ValueError(f"No weights found for selected profile: {spec.profile_id}")
    return weights


def prepare_model(spec: ModelSpec, *, accept_gemma_terms: bool) -> None:
    check_authorization(spec, accept_gemma_terms=accept_gemma_terms)
    metadata = _metadata(spec)
    weights = _weight_records(spec, metadata)
    from evaluation.models.download import Checkpoint, download_checkpoint

    files = {
        _string(item["filename"], "filename"): _string(item["sha256"], "sha256")
        for item in weights
    }
    metadata_files = GRANITE_FILES if spec.profile_id == "granite" else TRANSFORMERS_FILES
    patterns = (
        (spec.gguf_filename, "README.md") if spec.gguf_filename
        else tuple(files) + metadata_files
    )
    download_checkpoint(
        spec.profile_id,
        Checkpoint(spec.repository, spec.revision, files, patterns),
        spec.cache,
    )


def _native_metadata(spec: ModelSpec) -> dict[str, object]:
    if spec.gguf_filename:
        from gguf import GGUFReader

        reader = GGUFReader(spec.snapshot / spec.gguf_filename)
        architecture = _string(reader.fields["general.architecture"].contents(), "architecture")
        template = _string(reader.fields["tokenizer.chat_template"].contents(), "chat_template")
        limit = _integer(reader.fields[f"{architecture}.context_length"].contents(), "context_limit")
        file_types = {"Q6_K": 18, "Q4_K_M": 15}
        if spec.precision not in file_types or reader.fields["general.file_type"].contents() != file_types[spec.precision]:
            raise ValueError(f"GGUF precision differs from selected profile: {spec.profile_id}")
        return {
            "architecture": architecture, "context_limit": limit,
            "chat_template": template, "chat_template_sha256": text_hash(template),
            "template_source": f"{spec.gguf_filename}:tokenizer.chat_template",
        }
    config = _object(
        json.loads((spec.snapshot / "config.json").read_text(encoding="utf-8")), "model config"
    )
    tokenizer = _object(
        json.loads((spec.snapshot / "tokenizer_config.json").read_text(encoding="utf-8")),
        "tokenizer config",
    )
    if spec.profile_id == "granite":
        template = _string((spec.snapshot / "chat_template.jinja").read_text(encoding="utf-8"), "native chat_template")
        template_source = "chat_template.jinja"
    else:
        template = _string(tokenizer.get("chat_template"), "native chat_template")
        template_source = "tokenizer_config.json:chat_template"
    if config.get("torch_dtype") != spec.precision:
        raise ValueError(f"Checkpoint precision differs: {spec.profile_id}")
    return {
        "architecture": config.get("architectures"),
        "context_limit": _integer(config.get("max_position_embeddings"), "context_limit"),
        "chat_template": template, "chat_template_sha256": text_hash(template),
        "template_source": template_source,
    }


def resolve_manifest(*, accept_gemma_terms: bool) -> dict[str, object]:
    if Path(sys.executable).resolve() != TRANSFORMERS_PYTHON.resolve():
        raise RuntimeError("Resolve profiles using the isolated Transformers interpreter")
    with LLAMA_SERVER.open("rb") as server:
        binary_sha256 = hashlib.file_digest(server, "sha256").hexdigest()
    version = subprocess.run(
        [str(LLAMA_SERVER), "--version"], env=harrier_environment(),
        capture_output=True, text=True, check=True,
    )
    version_text = (version.stdout + version.stderr).strip()
    if LLAMA_CPP_REVISION[:9] not in version_text:
        raise ValueError("Local llama.cpp binary does not match the pinned runtime revision")
    runtimes = {
        "llama_cpp": {
            "revision": LLAMA_CPP_REVISION, "version_output": version_text,
            "binary_sha256": binary_sha256, "server_path": str(LLAMA_SERVER),
        },
        "transformers": {
            "python": str(TRANSFORMERS_PYTHON),
            "python_version": sys.version,
            "packages": {
                name: importlib.metadata.version(name)
                for name in ("torch", "transformers", "accelerate", "safetensors")
            },
        },
    }
    profiles = []
    for spec in SPECS:
        if spec.role == "excluded":
            continue
        metadata = _metadata(spec)
        weights = _weight_records(spec, metadata)
        profile = {
            "profile_id": spec.profile_id, "role": spec.role,
            "repository": spec.repository, "revision": spec.revision,
            "precision": spec.precision, "license": spec.license,
            "format": "gguf" if spec.gguf_filename else "transformers",
            "snapshot_path": str(spec.snapshot), "weights": weights,
            "metadata_url": (
                f"https://huggingface.co/api/models/{spec.repository}/revision/{spec.revision}?blobs=true"
            ),
            "native": None, "metadata_files": [],
            "inference_status": "not_tested",
        }
        if spec.access_blocked:
            profile.update({
                "status": "blocked",
                "reason": "Original access deferred by user after unauthenticated HTTP 401",
            })
        else:
            check_authorization(spec, accept_gemma_terms=accept_gemma_terms)
            for weight in weights:
                verify_artifact(
                    spec.snapshot / _string(weight["filename"], "filename"),
                    _string(weight["sha256"], "sha256"),
                )
            checked_files = []
            if not spec.gguf_filename:
                by_name = {}
                for item in _items(metadata.get("siblings"), "model files"):
                    file_record = _object(item, "model file")
                    by_name[_string(file_record.get("rfilename"), "filename")] = file_record
                metadata_files = GRANITE_FILES if spec.profile_id == "granite" else TRANSFORMERS_FILES
                for name in metadata_files:
                    if name.endswith(".safetensors"):
                        continue
                    content = (spec.snapshot / name).read_bytes()
                    git_blob = hashlib.sha1(
                        f"blob {len(content)}\0".encode() + content
                    ).hexdigest()
                    if git_blob != by_name[name].get("blobId"):
                        raise ValueError(f"Metadata file differs from pinned repository: {name}")
                    checked_files.append({
                        "filename": name, "sha256": hashlib.sha256(content).hexdigest(),
                    })
            profile.update({
                "status": "artifacts_verified", "reason": None,
                "native": _native_metadata(spec), "metadata_files": checked_files,
            })
        profiles.append(profile)
    return {
        "schema_version": 1,
        "scope": "preparation for the four-candidate comparison; not benchmark results",
        "runtimes": runtimes, "profiles": profiles,
        "gemma_provenance": {
            "base_model_declared_by_quantizer": "google/gemma-3-12b-it",
            "original_revision": None,
            "limitation": "Quantizer does not pin the original checkpoint revision",
            "terms_url": "https://gemma.ai/resources/terms/",
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--prepare", choices=[spec.profile_id for spec in SPECS])
    action.add_argument("--check", choices=[spec.profile_id for spec in SPECS])
    parser.add_argument("--accept-gemma-terms", action="store_true")
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("models.json"))
    args = parser.parse_args()
    if args.prepare:
        spec = next(spec for spec in SPECS if spec.profile_id == args.prepare)
        prepare_model(spec, accept_gemma_terms=args.accept_gemma_terms)
    elif args.check:
        profile = preflight_profile(
            args.check, accept_gemma_terms=args.accept_gemma_terms, manifest_path=args.output
        )
        print(f"{profile['profile_id']}: preflight passed")
    else:
        manifest = resolve_manifest(accept_gemma_terms=args.accept_gemma_terms)
        atomic_write_json(args.output, manifest)
        for item in _items(manifest.get("profiles"), "profiles"):
            profile = _object(item, "profile")
            print(f"{profile['profile_id']}: {profile['status']}", flush=True)


if __name__ == "__main__":
    main()
