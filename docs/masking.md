# Masking

Trace inputs, outputs, metadata and exception text are masked before they leave the process. Prompt text stored on a generation is masked as well, including known invoice field values that appear inside that string. The kit applies two layers:

1. Application masking in `app.tracing.masking` before values are passed to the Langfuse SDK.
2. Export-stage masking through the Langfuse Python SDK `mask_otel_spans` hook, which rewrites OpenTelemetry span attributes before export.

## What is masked

- Email addresses
- UK-style telephone numbers
- Sort codes (`00-00-00`)
- Eight-digit account numbers
- IBANs
- UK VAT numbers that start with `GB`
- UK postcodes
- Titled names such as `Ms Jane Example`
- Values of known sensitive fields, including `supplier_name`, `supplier_email`, `supplier_phone`, `supplier_address`, `email`, `iban`, `sort_code`, `account_number`, `vat_number` and `address`

A new domain must add its personal-data field names to `app.tracing.masking` before a real run. Pattern masking alone does not know those names.

## What masking cannot guarantee

- Bare personal names without a title, and names that look like ordinary words.
- Addresses that do not include a UK postcode and are not stored in a known field.
- Identifiers split across lines, spaced out, or written in words.
- Images, PDFs and other media.
- Data sent to the model provider when `MASK_BEFORE_MODEL` is set to `false`.
- Span names, ids, parent links and resource attributes. The SDK hook cannot change those.
- A second OpenTelemetry exporter, which would receive its own unmasked copy.
- Novel bank formats from outside the UK.

## Masking before the model call

`MASK_BEFORE_MODEL` defaults to `true`. Traces, logs and Langfuse export are always masked. The model call is a separate path.

When the setting is `true`, the same masking rules run before the prompt is compiled. The provider then sees redacted values.

Set `MASK_BEFORE_MODEL=false` only as an explicit opt-out. The process logs a warning when masking before the model is off. The provider then sees the invoice fields needed to suggest a cost code, including names and bank details if they are present. Trade-offs of leaving masking on:

- A real model may code less accurately if supplier or description clues are removed.
- Pattern masking can still miss bare names and unusual identifiers.
- Masking before the model does not replace masking on traces.

Treat masking as a reduction in leakage, not as a legal anonymity control. Keep synthetic data in this repository.
