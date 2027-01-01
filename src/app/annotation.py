"""Sample traces into the weekly annotation queue and export human scores.

Langfuse 4.107 in events_only mode does not serve GET /api/public/traces.
Recent traces are listed through GET /api/public/v2/observations.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx

from app.domains.protocol import load_adapter
from app.langfuse_setup import (
    HUMAN_COST_CODE_CORRECT,
    HUMAN_DECISION_CORRECT,
    HUMAN_NOTE_QUALITY,
    HUMAN_SCORE_NAMES,
    WEEKLY_QUEUE_NAME,
    _auth,
    _base,
    _get,
    _post,
    ensure_queue,
    ensure_score_configs,
)
from app.paths import repo_root
from app.settings import Settings, get_settings

ROOT_OBSERVATION_NAME, GENERATION_NAME = load_adapter().observation_names()
NOTE_QUALITY_SCORE = {"good": 1.0, "acceptable": 0.5, "poor": 0.0}


def _get_query(settings: Any, path: str, params: dict[str, Any]) -> httpx.Response:
    public, secret = _auth(settings)
    query = urlencode({key: value for key, value in params.items() if value is not None})
    url = f"{_base(settings)}{path}"
    if query:
        url = f"{url}?{query}"
    return httpx.get(url, auth=(public, secret), timeout=30.0)


def list_sample_trace_ids(
    settings: Any,
    *,
    limit: int,
    sample_filter: str,
) -> list[str]:
    """Return recent invoice.process trace ids. `warning` keeps WARNING roots only."""
    if limit < 1:
        raise ValueError("limit must be at least 1")
    if sample_filter not in {"recent", "warning"}:
        raise ValueError("sample_filter must be recent or warning")
    params: dict[str, Any] = {
        "limit": min(limit, 100),
        "fields": "core,basic,trace_context",
        "isRootObservation": "true",
        "name": ROOT_OBSERVATION_NAME,
    }
    if sample_filter == "warning":
        params["level"] = "WARNING"
    found: list[str] = []
    seen: set[str] = set()
    cursor: str | None = None
    while len(found) < limit:
        page_params = dict(params)
        if cursor:
            page_params["cursor"] = cursor
        response = _get_query(settings, "/api/public/v2/observations", page_params)
        response.raise_for_status()
        payload = response.json()
        for item in payload.get("data") or []:
            trace_id = str(item.get("traceId") or "")
            if not trace_id or trace_id in seen:
                continue
            seen.add(trace_id)
            found.append(trace_id)
            if len(found) >= limit:
                break
        cursor = (payload.get("meta") or {}).get("cursor")
        if not cursor:
            break
    return found


def _queue_id(settings: Any, name: str) -> str:
    response = _get(settings, "/api/public/annotation-queues")
    response.raise_for_status()
    for item in response.json().get("data") or []:
        if item.get("name") == name:
            return str(item["id"])
    raise SystemExit(f"annotation queue {name!r} is missing; run make langfuse-setup")


def existing_queue_object_ids(settings: Any, queue_id: str) -> set[str]:
    ids: set[str] = set()
    page = 1
    while True:
        response = _get_query(
            settings,
            f"/api/public/annotation-queues/{queue_id}/items",
            {"page": page, "limit": 100},
        )
        response.raise_for_status()
        payload = response.json()
        rows = payload.get("data") or []
        for item in rows:
            object_id = item.get("objectId")
            if object_id:
                ids.add(str(object_id))
        meta = payload.get("meta") or {}
        total_pages = int(meta.get("totalPages") or 1)
        if page >= total_pages or not rows:
            break
        page += 1
    return ids


def sample_traces_to_queue(
    settings: Any,
    *,
    limit: int = 40,
    sample_filter: str = "recent",
    queue_name: str = WEEKLY_QUEUE_NAME,
) -> dict[str, Any]:
    """Add up to `limit` traces to the weekly queue. Skip ids already queued."""
    score_ids = ensure_score_configs(settings)
    queue_id = ensure_queue(
        settings,
        [score_ids[name] for name in HUMAN_SCORE_NAMES],
        name=queue_name,
        description=(
            "Weekly SME sample of recent or WARNING invoice traces. "
            "Score decision correctness, cost-code correctness, and note quality."
        ),
    )
    already = existing_queue_object_ids(settings, queue_id)
    trace_ids = list_sample_trace_ids(settings, limit=limit, sample_filter=sample_filter)
    added: list[str] = []
    skipped: list[str] = []
    for trace_id in trace_ids:
        if trace_id in already:
            skipped.append(trace_id)
            continue
        response = _post(
            settings,
            f"/api/public/annotation-queues/{queue_id}/items",
            {"objectId": trace_id, "objectType": "TRACE"},
        )
        response.raise_for_status()
        added.append(trace_id)
        already.add(trace_id)
    return {
        "queue_id": queue_id,
        "queue_name": queue_name,
        "filter": sample_filter,
        "requested": limit,
        "listed": len(trace_ids),
        "added": added,
        "skipped_already_queued": skipped,
    }


def _paginate_scores(settings: Any, names: tuple[str, ...]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    cursor: str | None = None
    while True:
        params: dict[str, Any] = {
            "limit": 100,
            "fields": "details,subject,annotation",
            "name": ",".join(names),
            "source": "ANNOTATION",
        }
        if cursor:
            params["cursor"] = cursor
        response = _get_query(settings, "/api/public/v3/scores", params)
        response.raise_for_status()
        payload = response.json()
        rows.extend(payload.get("data") or [])
        cursor = (payload.get("meta") or {}).get("cursor")
        if not cursor:
            break
    return rows


def _trace_id_from_score(score: dict[str, Any]) -> str | None:
    subject = score.get("subject") or {}
    if subject.get("kind") == "trace" and subject.get("id"):
        return str(subject["id"])
    if subject.get("traceId"):
        return str(subject["traceId"])
    if score.get("traceId"):
        return str(score["traceId"])
    return None


def _generation_rationale(settings: Any, trace_id: str) -> str:
    response = _get_query(
        settings,
        "/api/public/v2/observations",
        {
            "limit": 20,
            "fields": "core,basic,io",
            "traceId": trace_id,
            "name": GENERATION_NAME,
        },
    )
    response.raise_for_status()
    for item in response.json().get("data") or []:
        output: object = item.get("output")
        if isinstance(output, str):
            try:
                parsed: object = json.loads(output)
            except json.JSONDecodeError:
                return output
            output = parsed
        if isinstance(output, dict):
            rationale = output.get("rationale")
            if rationale:
                return str(rationale)
    return ""


def agreement(judge_scores: dict[str, float], human: dict[str, float]) -> float:
    keys = sorted(set(judge_scores) & set(human))
    if not keys:
        return 0.0
    matches = sum(1 for key in keys if (judge_scores[key] >= 0.5) == (human[key] >= 0.5))
    return round(matches / len(keys), 4)


def _human_note_score(value: object) -> float | None:
    if value is None:
        return None
    label = str(value).strip().lower()
    if label in NOTE_QUALITY_SCORE:
        return NOTE_QUALITY_SCORE[label]
    return None


def export_annotation_agreement(
    settings: Settings,
    *,
    judge_settings: Settings | None = None,
) -> dict[str, Any]:
    """Compare exported human note-quality labels with the configured judge.

    Missing annotations produce n=0 and agreement=null. No values are invented.
    """
    scores = _paginate_scores(settings, HUMAN_SCORE_NAMES)
    by_trace: dict[str, dict[str, Any]] = {}
    for score in scores:
        trace_id = _trace_id_from_score(score)
        if not trace_id:
            continue
        row = by_trace.setdefault(trace_id, {"trace_id": trace_id})
        name = str(score.get("name") or "")
        row[name] = score.get("value")
        if score.get("comment"):
            row.setdefault("comments", []).append(str(score["comment"]))
    judge_cfg = judge_settings or settings
    labelled_offline = judge_cfg.llm_provider == "offline"
    human_note: dict[str, float] = {}
    judge_scores: dict[str, float] = {}
    exported: list[dict[str, Any]] = []
    for trace_id, row in sorted(by_trace.items()):
        note = _human_note_score(row.get(HUMAN_NOTE_QUALITY))
        rationale = ""
        judge_score: float | None = None
        if note is not None:
            from evals.judge import offline_judge, provider_judge

            rationale = _generation_rationale(settings, trace_id)
            if labelled_offline:
                judge_score = offline_judge(rationale)
            else:
                judge_score = provider_judge(rationale, judge_cfg)
            human_note[trace_id] = note
            judge_scores[trace_id] = judge_score
        exported.append(
            {
                "trace_id": trace_id,
                HUMAN_DECISION_CORRECT: row.get(HUMAN_DECISION_CORRECT),
                HUMAN_COST_CODE_CORRECT: row.get(HUMAN_COST_CODE_CORRECT),
                HUMAN_NOTE_QUALITY: row.get(HUMAN_NOTE_QUALITY),
                "rationale": rationale or None,
                "judge_score": judge_score,
            }
        )
    n = len(human_note)
    report: dict[str, Any] = {
        "n_annotated_traces": len(by_trace),
        "n_note_quality_labels": n,
        "labelled_offline_judge": labelled_offline,
        "provider": judge_cfg.llm_provider,
        "annotations": exported,
        "human_note_scores": human_note,
        "judge_scores": judge_scores,
        "agreement": agreement(judge_scores, human_note) if n else None,
        "note": (
            "No human note-quality annotations were returned. Agreement is not reported."
            if n == 0
            else (
                "Agreement compares human_review_note_quality "
                "(good/acceptable vs poor) with the judge score threshold 0.5. "
                "Offline judge scores are not real model quality."
                if labelled_offline
                else (
                    "Agreement compares human_review_note_quality "
                    "(good/acceptable vs poor) with the judge score threshold 0.5."
                )
            )
        ),
    }
    return report


def write_report(report: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


def maybe_write_human_ratings(report: dict[str, Any], path: Path) -> None:
    """Write measured human note scores. Refuse to write an empty fabricated file."""
    ratings = []
    for item in report.get("annotations") or []:
        note = _human_note_score(item.get(HUMAN_NOTE_QUALITY))
        if note is None:
            continue
        ratings.append(
            {
                "id": item["trace_id"],
                "rationale_ok": note >= 0.5,
                "score": note,
            }
        )
    if not ratings:
        raise SystemExit("no human note-quality annotations to write")
    payload = {
        "note": (
            "Human ratings exported from Langfuse annotation scores. "
            "These are measured reviewer labels, not synthetic calibration data."
        ),
        "ratings": ratings,
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Langfuse annotation sampling and export")
    sub = parser.add_subparsers(dest="command", required=True)
    sample = sub.add_parser("sample", help="Add recent or WARNING traces to the weekly queue")
    sample.add_argument("--limit", type=int, default=40)
    sample.add_argument("--filter", choices=["recent", "warning"], default="recent")
    sample.add_argument("--queue-name", default=WEEKLY_QUEUE_NAME)
    export = sub.add_parser("export", help="Export human annotations and judge agreement")
    export.add_argument(
        "--out",
        default=str(repo_root() / "var" / "annotation_agreement.json"),
    )
    export.add_argument(
        "--human-ratings-out",
        default="",
        help="Optional path for measured human_ratings JSON. Refuses to write if empty.",
    )
    args = parser.parse_args(argv)
    settings = get_settings()
    if settings.langfuse_public_key is None or settings.langfuse_secret_key is None:
        raise SystemExit("Langfuse keys are required")
    if args.command == "sample":
        result = sample_traces_to_queue(
            settings,
            limit=args.limit,
            sample_filter=args.filter,
            queue_name=args.queue_name,
        )
        print(json.dumps(result, indent=2))
        return 0
    report = export_annotation_agreement(settings)
    out = Path(args.out)
    write_report(report, out)
    if args.human_ratings_out:
        maybe_write_human_ratings(report, Path(args.human_ratings_out))
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
