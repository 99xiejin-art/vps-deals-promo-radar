"""Publish read-only agent resources from the same rendered pages and offers."""
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
import hashlib
import json


class Markdown(HTMLParser):
    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base, self.parts, self.skip, self.links = base, [], 0, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("head", "script", "style", "svg"):
            self.skip += 1
        if self.skip:
            return
        if tag in ("p", "div", "section", "header", "footer", "nav", "tr", "ul", "ol"):
            self.parts.append("\n")
        elif tag in ("h1", "h2", "h3", "h4"):
            self.parts.append("\n\n" + "#" * int(tag[1]) + " ")
        elif tag == "li":
            self.parts.append("\n- ")
        elif tag in ("td", "th"):
            self.parts.append(" | ")
        elif tag == "br":
            self.parts.append("\n")
        elif tag == "a":
            self.links.append(urljoin(self.base, a.get("href", "")))
            self.parts.append("[")

    def handle_endtag(self, tag):
        if tag in ("head", "script", "style", "svg") and self.skip:
            self.skip -= 1
            return
        if self.skip:
            return
        if tag == "a" and self.links:
            self.parts.append("](" + self.links.pop() + ")")
        elif tag in ("p", "div", "section", "tr", "li", "h1", "h2", "h3", "h4"):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            if data.strip():
                self.parts.append((" " if data[0].isspace() else "") + " ".join(data.split()) + " ")

    def result(self):
        import re
        return re.sub(r"\n{3,}", "\n\n", "".join(self.parts)).strip() + "\n"


SKILL = """---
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
"""


def publish(out, pages, records, origin):
    out = Path(out)
    def write(path, value):
        f = out / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(value, encoding="utf-8", newline="\n")
    for path, html in pages.items():
        if not path.endswith(".html") or path == "404.html":
            continue
        parser = Markdown(origin + "/" + path)
        parser.feed(html)
        write("agent-data/md/" + path + ".md", parser.result())
    write("agent-data/plans.json", json.dumps(records, ensure_ascii=False, separators=(",", ":")))
    write("ai/skills/site-lookup/SKILL.md", SKILL)
    digest = hashlib.sha256(SKILL.encode()).hexdigest()
    write("agent-data/skill-digest.txt", digest)
    write("assets/webmcp.js", (Path(__file__).parent / "agent" / "webmcp.js").read_text(encoding="utf-8"))
    write("ai/index.ilang", """::ILANG::v5.0
::STATE{@SITE, name:VPS Deals, purpose:public VPS price lookup}
::STATE{@SEARCH, method:GET, path:/api/search, query:q}
::STATE{@RECORD, method:GET, path:/api/plans/{id}}
::STATE{@MCP, endpoint:/mcp, transport:streamable-http}
::RULE{answer:Preserve currency, billing period, source URL and checked date; cite the deal and official source}
::BOUNDARY{never:invent missing prices or availability}
::ILANG::COMPLETE::
""")
    write("auth.md", """# auth.md — authentication under construction

Coming soon. Authentication is not available. No registration, claim, token exchange or credentials are supported.
Public read-only lookup remains available at /api/search and /mcp.
The planned anonymous registration and access token are a proposed contract only. No launch date is set.

::ILANG::v5.0
::STATE{@AUTH, status:under_construction, available:false, capabilities_status:planned_contract_only}
::BOUNDARY{never:attempt registration, claim or token exchange while unavailable}
::RULE{lookup:Use the public lookup service without authentication}
::ILANG::COMPLETE::
""")
    write("ai/index.md", """# VPS Deals public lookup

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
""")
