"""Cross-file release configuration invariants for Docker/runtime parity."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _env_map(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key] = value
    return values


def test_root_env_example_knobs_are_wired_into_compose() -> None:
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    for key in _env_map(ROOT / ".env.example"):
        assert f"${{{key}" in compose or f"{key}:" in compose, key


def test_backend_and_root_ai_runtime_examples_are_consistent() -> None:
    root_env = _env_map(ROOT / ".env.example")
    backend_env = _env_map(ROOT / "backend" / ".env.example")
    intentionally_different = {"RAW_STORAGE_ROOT"}

    for key in sorted(set(root_env) & set(backend_env)):
        if key in intentionally_different:
            continue
        assert root_env[key] == backend_env[key], key


def test_compose_uses_release_quota_and_cache_defaults() -> None:
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "CHAT_QUOTA_REQUESTS_PER_HOUR:-120" in compose
    assert "CHAT_QUOTA_TOKENS_PER_DAY:-1000000" in compose
    assert "CHAT_QUOTA_FAIL_OPEN:-false" in compose
    assert "CHAT_SEMANTIC_CACHE_FAIL_OPEN:-false" in compose


def test_frontend_container_binding_matches_internal_healthcheck() -> None:
    dockerfile = (ROOT / "frontend" / "Dockerfile").read_text(encoding="utf-8")
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")

    assert "ENV HOSTNAME=0.0.0.0" in dockerfile
    assert 'HOSTNAME: "0.0.0.0"' in compose
    assert "http://127.0.0.1:3000/healthz" in dockerfile
    assert "http://127.0.0.1:3000/healthz" in compose


def test_frontend_uses_patched_next_maintenance_lts() -> None:
    package = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((ROOT / "frontend" / "package-lock.json").read_text(encoding="utf-8"))

    assert package["dependencies"]["next"] == "15.5.21"
    assert lock["packages"][""]["dependencies"]["next"] == "15.5.21"
    assert lock["packages"]["node_modules/next"]["version"] == "15.5.21"
    assert lock["packages"]["node_modules/@next/env"]["version"] == "15.5.21"
    for key, value in lock["packages"]["node_modules/next"]["optionalDependencies"].items():
        if key.startswith("@next/swc-"):
            assert value == "15.5.21"


def test_release_verifier_exercises_live_ai_providers_by_default() -> None:
    script = (ROOT / "scripts" / "verify-release-008-final.ps1").read_text(encoding="utf-8")
    assert "[switch]$SkipProviderSmoke" in script
    assert 'embedding.embed_query(["release provider connectivity check"])' in script
    assert 'reranker.score("project quality"' in script
    assert 'llm.complete([LLMMessage(role="user", content="Reply exactly OK.")])' in script


def test_production_preflight_pins_validated_ai_identity() -> None:
    script = (ROOT / "scripts" / "production-preflight.ps1").read_text(encoding="utf-8")
    assert '"nvidia/nemotron-3-embed-1b"' in script
    assert '"nvidia/llama-nemotron-rerank-vl-1b-v2"' in script
    assert '"nvidia/nemotron-3-nano-30b-a3b"' in script
    assert '"https://integrate.api.nvidia.com/v1"' in script
    assert '"https://ai.api.nvidia.com"' in script
