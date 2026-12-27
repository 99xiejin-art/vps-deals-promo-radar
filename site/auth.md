# auth.md — authentication under construction

Coming soon. Authentication is not available. No registration, claim, token exchange or credentials are supported.
Public read-only lookup remains available at /api/search and /mcp.
The planned anonymous registration and access token are a proposed contract only. No launch date is set.

::ILANG::v5.0
::STATE{@AUTH, status:under_construction, available:false, capabilities_status:planned_contract_only}
::BOUNDARY{never:attempt registration, claim or token exchange while unavailable}
::RULE{lookup:Use the public lookup service without authentication}
::ILANG::COMPLETE::
