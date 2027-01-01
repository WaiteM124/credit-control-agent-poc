"""Wilson intervals, exact McNemar tests, and sample-size planning for evals.

This module re-exports the statistical functions from setec-evals for
backward compatibility. New code should import directly from setec_evals.

For documentation, see:
- https://github.com/WaiteM124/setec-evals
- setec_evals.core module docstrings
"""

from __future__ import annotations

from setec_evals import (
    DEFAULT_ALPHA,
    VERDICT_BETTER,
    VERDICT_INDISTINGUISHABLE,
    VERDICT_WORSE,
    Z_95,
    compare_metric,
    experiment_summary_text,
    interval_spans_threshold,
    mcnemar_exact_p,
    minimum_sample_size,
    paired_counts,
    paired_verdict,
    plain_english_summary,
    proportion_summary,
    sample_size_table,
    wilson_interval,
)

__all__ = [
    "Z_95",
    "DEFAULT_ALPHA",
    "VERDICT_BETTER",
    "VERDICT_WORSE",
    "VERDICT_INDISTINGUISHABLE",
    "wilson_interval",
    "proportion_summary",
    "interval_spans_threshold",
    "mcnemar_exact_p",
    "paired_verdict",
    "paired_counts",
    "compare_metric",
    "minimum_sample_size",
    "sample_size_table",
    "plain_english_summary",
    "experiment_summary_text",
]
