"""Upload local prompt files to Langfuse and label the production version."""

from __future__ import annotations

import argparse
import json

from app.domain_config import load_domain
from app.langfuse_project import require_intended_project
from app.paths import repo_root
from app.prompts import load_prompt
from app.settings import get_settings
from app.tracing import get_tracer


def prompt_name() -> str:
    return load_domain().prompt_name


def sync_prompts(*, versions: list[int], production_version: int) -> dict[str, object]:
    settings = get_settings()
    require_intended_project(settings)
    tracer = get_tracer(settings)
    client = tracer.client
    if client is None:
        raise SystemExit("Langfuse is not configured; cannot sync prompts")
    name = prompt_name()
    created: list[dict[str, object]] = []
    for version in versions:
        text = load_prompt(name, version)
        labels = ["latest"]
        if version == production_version:
            labels.append("production")
        prompt = client.create_prompt(
            name=name,
            type="text",
            prompt=text,
            labels=labels,
            config={"local_version": version},
        )
        created.append(
            {
                "name": name,
                "local_version": version,
                "langfuse_version": getattr(prompt, "version", None),
                "labels": labels,
            }
        )
    tracer.flush()
    return {"synced": created}


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync local prompts to Langfuse")
    parser.add_argument("--production-version", type=int, default=1)
    args = parser.parse_args()
    versions = []
    name = prompt_name()
    for path in sorted((repo_root() / "prompts").glob(f"{name}.v*.txt")):
        versions.append(int(path.stem.split(".v")[-1]))
    payload = sync_prompts(versions=versions, production_version=args.production_version)
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
