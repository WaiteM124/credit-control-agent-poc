"""Read-only checks before a real Langfuse or local-model run."""

from __future__ import annotations

import json
import os
from typing import Any

import httpx

from app.datasets import load_cases
from app.domain_config import load_domain
from app.langfuse_project import LangfuseProjectError, require_intended_project
from app.model_config import get_runtime_model
from app.settings import Settings


def _ok(name: str, detail: str) -> dict[str, str]:
    return {"name": name, "status": "ok", "detail": detail}


def _fail(name: str, detail: str) -> dict[str, str]:
    return {"name": name, "status": "fail", "detail": detail}


def check_masking(settings: Settings) -> dict[str, str]:
    if settings.mask_before_model:
        return _ok("masking", "MASK_BEFORE_MODEL is on")
    return _fail("masking", "MASK_BEFORE_MODEL is off. Keep masking on before a real run.")


def check_datasets() -> dict[str, str]:
    domain = load_domain()
    previous = os.environ.get("AP_EVAL_FORBID_HOLDOUT")
    os.environ.pop("AP_EVAL_FORBID_HOLDOUT", None)
    try:
        dev = load_cases("dev")
        holdout = load_cases("holdout")
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        return _fail("datasets", str(exc))
    finally:
        if previous is None:
            os.environ.pop("AP_EVAL_FORBID_HOLDOUT", None)
        else:
            os.environ["AP_EVAL_FORBID_HOLDOUT"] = previous
    if not dev or not holdout:
        return _fail("datasets", f"{domain.dataset_dir} is missing labelled cases")
    return _ok(
        "datasets",
        f"{domain.dataset_name}: {len(dev)} development, {len(holdout)} holdout",
    )


def check_langfuse(settings: Settings) -> dict[str, str]:
    if settings.langfuse_public_key is None or settings.langfuse_secret_key is None:
        return _fail(
            "langfuse_project",
            "LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY are required for this check",
        )
    try:
        project = require_intended_project(settings)
    except (LangfuseProjectError, SystemExit) as exc:
        return _fail("langfuse_project", str(exc))
    except Exception as exc:
        return _fail("langfuse_project", f"Langfuse project lookup failed: {exc}")
    return _ok("langfuse_project", f"keys resolve to {project.get('name')}")


def _model_ids_from_payload(payload: Any) -> list[str]:
    ids: list[str] = []
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict) and item.get("id"):
                    ids.append(str(item["id"]))
        models = payload.get("models")
        if isinstance(models, list):
            for item in models:
                if isinstance(item, dict):
                    name = item.get("name") or item.get("model") or item.get("id")
                    if name:
                        ids.append(str(name))
    return ids


def _model_present(wanted: str, available: list[str]) -> bool:
    wanted_base = wanted.split(":", 1)[0]
    for item in available:
        if item == wanted or item.split(":", 1)[0] == wanted_base:
            return True
    return False


def check_llm(settings: Settings) -> dict[str, str]:
    if settings.llm_provider == "offline":
        return _ok(
            "llm",
            "LLM_PROVIDER=offline uses the labelled stand-in. No model server is required.",
        )
    model = get_runtime_model(
        "chat",
        provider=settings.llm_provider,
        environment=settings.app_env,
        override=settings.llm_model,
    ).id
    if settings.llm_provider == "local":
        base = (settings.llm_base_url or "").rstrip("/")
        if not base:
            return _fail("llm", "LLM_BASE_URL is required when LLM_PROVIDER=local")
        urls = [f"{base}/models"]
        if base.endswith("/v1"):
            urls.append(base[: -len("/v1")] + "/api/tags")
        last_error = "no model list returned"
        for url in urls:
            try:
                response = httpx.get(url, timeout=min(settings.llm_timeout_seconds, 10.0))
                response.raise_for_status()
                ids = _model_ids_from_payload(response.json())
            except Exception as exc:
                last_error = f"{url}: {exc}"
                continue
            if _model_present(model, ids):
                return _ok("llm", f"{model} is available at {url}")
            last_error = f"{model} is not in the model list from {url}: {ids}"
        return _fail("llm", last_error)
    if settings.llm_api_key is None:
        return _fail("llm", "LLM_API_KEY is required for the configured cloud provider")
    return _ok("llm", f"provider {settings.llm_provider} is configured for model {model}")


def run_preflight(settings: Settings) -> dict[str, Any]:
    checks = [
        check_masking(settings),
        check_datasets(),
        check_langfuse(settings),
        check_llm(settings),
    ]
    failed = [item for item in checks if item["status"] != "ok"]
    return {
        "ok": not failed,
        "checks": checks,
        "note": "Preflight is read-only. It does not upload data, write scores, or call the model.",
    }


def main(argv: list[str] | None = None) -> int:
    del argv
    from app.settings import clear_settings_cache

    os.environ.setdefault("APP_ENV", "local")
    clear_settings_cache()
    settings = Settings(_env_file=None)
    report = run_preflight(settings)
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
