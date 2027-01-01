# Costs in pounds sterling

These figures are Azure retail list prices for UK South, retrieved from the Azure Retail Prices API on 29 December 2026 with `currencyCode=GBP`. They exclude VAT. They are not a quote. A client's agreement can differ.

Microsoft prices Azure in US dollars. The API's GBP figures are Microsoft's published sterling list prices for reference, not a conversion made in this repository.

## Azure OpenAI `gpt-4o-mini` Global, UK South

| Meter | Price | Unit |
|---|---|---|
| `gpt-4o-mini-0718-Inp-glbl Tokens` | £0.0001 | 1,000 tokens |
| `gpt-4o-mini-0718-Outp-glbl Tokens` | £0.0005 | 1,000 tokens |

The sample records `cost_gbp` only when a real Azure OpenAI call returned token usage and the model id contains `gpt-4o-mini`. Offline runs record no cost.

Langfuse dashboard cost widgets report `totalCost` in US dollars. A pound figure on a client dashboard is a conversion of that USD amount, or a separate reading of `cost_gbp` metadata. Do not label a Langfuse cost tile as sterling. See [docs/dashboards.md](dashboards.md).

A local model with no vendor price can record a labelled example price from `LOCAL_EXAMPLE_PRICE_GBP_PER_1K_INPUT` and `LOCAL_EXAMPLE_PRICE_GBP_PER_1K_OUTPUT`. The metadata label is `labelled-example-price-not-a-vendor-tariff`. That figure is not a bill and is not a conversion of a published tariff.

Source: `https://prices.azure.com/api/retail/prices?currencyCode=GBP` filtered to `uksouth` and `gpt-4o-mini`.

## Example platform list prices, UK South

| Meter | Price | Unit |
|---|---|---|
| AKS Standard Uptime SLA | £0.0763 | hour |
| Virtual Machines `Standard_D4s_v5` Linux | £0.1693 | hour |

Two `Standard_D4s_v5` nodes plus the AKS SLA would be about £0.4149 per hour at these list prices, before Postgres, Redis, storage, Key Vault or egress. That is an illustration from the same API read, not a measured bill.

The Terraform budget default is £400 per month. Change `budget_limit_gbp` before any future apply.
