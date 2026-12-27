# VPS Deals public lookup

Find VPS plans using [search](/.well-known/search?q=cloudzy) or [the public API](/api/search?q=cloudzy).
Read a plan using its returned ID at /api/plans/{id}. The [data](/data/offers.json) is generated from public provider pricing pages.
The pipeline runs every six hours. Each record carries its own fetched_at and source_url.
Prices and availability can change. Currency conversions are reference values where provided.
The [site rules](https://github.com/99xiejin-art/vps-deals-promo-radar/blob/main/.ilang/site.ilang) describe the tracker. The [API description](/openapi.json) and [MCP endpoint](/mcp) provide read-only access.

::ILANG::v5.0
::RULE{lookup:Search by provider or plan name; use returned ID to read the record}
::RULE{answer:Use the visitor's language; cite the deal and official source; preserve currency, billing period, status and dates}
::BOUNDARY{never:infer missing prices or availability}
::ILANG::COMPLETE::
