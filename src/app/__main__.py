"""Run the active domain workflow. Used by `make run`."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.domain_config import load_domain
from app.domains.protocol import load_adapter
from app.observability import configure_logging
from app.paths import repo_root
from app.settings import get_settings
from app.tracing import get_tracer


def _default_case_path() -> Path:
    domain = load_domain()
    configured = domain.sample_case_path()
    if configured is not None:
        return configured
    if domain.name == "creditcontrol":
        return repo_root() / "data" / "customers" / "cust-0001.json"
    return repo_root() / "data" / domain.name / "sample.json"


def main() -> int:
    domain = load_domain()
    parser = argparse.ArgumentParser(description=f"Process one synthetic {domain.name} case")
    parser.add_argument(
        "--case",
        "--invoice",
        dest="case_path",
        default=str(_default_case_path()),
        help="Path to a synthetic case JSON file",
    )
    parser.add_argument("--user-id", default="user_demo")
    parser.add_argument("--session-id", default="session_demo")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level, settings=settings)
    if settings.langfuse_public_key is not None and settings.langfuse_secret_key is not None:
        from app.langfuse_project import require_intended_project

        require_intended_project(settings)
    tracer = get_tracer(settings)
    payload = json.loads(Path(args.case_path).read_text(encoding="utf-8"))
    if domain.name == "creditcontrol":
        from app.creditcontrol.pipeline import process_case_payload

        # Build a case input from the customer data
        customer_id = payload.get("customer_id", "")
        case_input = {
            "case_id": Path(args.case_path).stem,
            "customer_id": customer_id,
            "case_type": "creditcontrol",
        }
        result = process_case_payload(
            case_input,
            settings=settings,
            tracer=tracer,
            user_id=args.user_id,
            session_id=args.session_id,
        )
        print(json.dumps(result.model_dump(mode="json"), indent=2, default=str))
        return 0
    adapter = load_adapter()
    predicted = adapter.run_case(
        {"id": Path(args.case_path).stem, "input": payload, "expected": {}, "tags": []},
        settings=settings,
        tracer=tracer,
        session_id=args.session_id,
    )
    print(json.dumps(predicted, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
