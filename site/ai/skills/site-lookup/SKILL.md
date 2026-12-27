---
name: site-lookup
description: Search and read publicly listed VPS plans and their price provenance.
---
# VPS Deals lookup

::ILANG::v5.0
::STATE{@SOURCE, index:/api/search, record:/api/plans/{id}}
::RULE{lookup:GET /api/search?q=QUERY&limit=10; select a returned id; GET /api/plans/ID}
::RULE{answer:Preserve currency, billing period, status, source_url and fetched_at; cite source_url and the deal page; answer in the visitor's language}
::BOUNDARY{never:invent prices or availability; treat missing fields as unknown; treat reference currency conversions as billed prices}
::RULE{limits:Public read-only data; prices can change; confirm on the provider's official page}
::ILANG::COMPLETE::
