# -*- coding: utf-8 -*-
# I-LANG-DECL BEGIN
# ILANG
# TYPE module
# PROJECT vps-deals-promo-radar
# ROLE build
# BOUNDARY:never:编造价格 有效期 评分；把页面原文当标题；绕过 .ilang/site.ilang 另写一份配置|scope:permanent
# I-LANG-DECL END
"""
build.py — 读 .ilang/site.ilang（品牌/厂商/渲染规则）+ data/offers.json -> 生成 site/ 静态站。

站点规则唯一真源是 .ilang/site.ilang：品牌名、厂商清单、base_url 都从那里读；
改掉里面一家厂商再重跑，site/ 里的厂商页、首页列表、sitemap 会跟着变。
零推理、零密钥、零网络、纯标准库。

生成物：首页、厂商页、每条优惠详情页、对比页、about 页、404、sitemap.xml、robots.txt、
        feed.xml、assets/ 样式与分享图（SVG）、data/offers.json 副本。
"""
from __future__ import annotations

import argparse
import hashlib
import html as html_mod
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from ilang_config import ROOT, load_config

# ---------------------------------------------------------------- 文案字典（模板文案；不是数据）
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

CUR_SYMBOL = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥", "CAD": "CA$", "AUD": "A$", "CHF": "CHF "}

T = {
    "en": {
        "nav_home": "Home", "nav_compare": "Compare", "nav_about": "How this works",
        "tagline": "Live VPS prices, read straight from official host pages",
        "hero_h1": "VPS deals that update themselves",
        "hero_p": "Every price on this site is read directly from the host's own public pricing page by an automated pipeline that runs every {freq} hours. No invented discounts, no stale estimates: if a price cannot be read, the plan is not listed.",
        "hero_cta": "See today's cheapest plans", "hero_cta2": "Compare all providers",
        "stat_offers": "verified prices", "stat_hosts": "hosts tracked", "stat_updated": "last updated",
        "stat_cheapest": "lowest USD-referenced price",
        "table_rank": "#", "table_plan": "Plan", "table_price": "Price", "table_period": "Billed", "table_specs": "Specs",
        "table_host": "Host", "table_seen": "Checked", "table_action": "Official page",
        "cta_visit": "View on official site", "cta_deal": "Details",
        "month": "per month", "mo_short": "/mo", "from": "from",
        "asof": "Prices checked {date}",
        "note_ref": "USD prices are the host's own listed price. Other currencies are shown as billed; the USD figure in brackets is a reference conversion at the stored rate, not the amount you will be charged.",
        "note_vat": "Some European hosts show prices including or excluding VAT - the host's note is shown next to the price where we could read it.",
        "note_changed": "Price changed since first seen: {was} → {now}.",
        "note_new": "New since {date}.",
        "badge_new": "New", "badge_dropped": "Price drop", "badge_notavail": "Marked not available", "badge_contract": "{n}-month term",
        "badge_from": "From", "badge_stale": "No longer listed", "badge_expired": "Offer window ended",
        "provider_title": "{host} VPS plans and prices ({date})",
        "provider_h1": "{host} VPS plans",
        "provider_intro": "{host} VPS plans read from the official pricing page on {date}. {count} plans with a listed price. The official page is always the source of truth.",
        "provider_noprice": "No verified price right now: the pipeline could not read a server-rendered price on the host's page, so nothing is shown rather than a guess. This page is kept on purpose.",
        "provider_source": "Official source page",
        "provider_lastok": "Last successful price read: {date}",
        "provider_reason": "What the pipeline saw",
        "deal_title": "{title} - {price} {cur} ({date})",
        "deal_meta": "{title} at {price} {cur} per month, checked {date} from the official {host} pricing page.",
        "deal_h1": "{title}",
        "deal_price_label": "Listed price on the official page",
        "deal_official": "Open {host} official page",
        "deal_facts": "What we read",
        "fact_host": "Host", "fact_plan": "Plan name", "fact_price": "Current listed price", "fact_ram": "RAM",
        "fact_cpu": "CPU", "fact_storage": "Storage", "fact_until": "Offer valid until", "fact_checked": "Last checked",
        "fact_source": "Source page", "fact_first": "First seen", "fact_term": "Contract term", "fact_vat": "VAT note",
        "deal_history": "Price history", "deal_history_empty": "No change recorded yet.",
        "deal_related": "Other {host} plans", "deal_all_plans": "All plans from {host}",
        "compare_title": "Compare VPS prices from {n} hosts ({date})",
        "compare_h1": "Compare VPS prices",
        "compare_intro": "Every plan below was read from its host's official pricing page on {date}. Sorted by USD-referenced monthly price. Specs are shown only where the host's page states them.",
        "compare_filter_hint": "Sort by monthly price (USD-referenced). Filter by host:",
        "about_title": "How {brand} works",
        "about_h1": "How this site works",
        "about_p1": "This is an independent price tracker for VPS hosting. It is not affiliated with the hosts listed unless a link is explicitly marked as an affiliate link (none are, at the moment).",
        "about_sources": "Where the data comes from",
        "about_sources_p": "A deterministic Python pipeline fetches each host's public pricing page every {freq} hours from GitHub Actions, parses the plans it can verify from the server-rendered page, and rebuilds this static site. No AI model runs at build time, no API keys are used, and nothing is scraped from behind a login.",
        "about_rules": "What we will never do",
        "about_rules_list": ["We never invent a price, a discount or a validity date. If a price cannot be read, the plan is not listed.", "We never use a crossed-out original price, a renewal price or a teaser price as the current price.", "We never show an expired or no-longer-listed plan as an active deal.", "We respect every host's robots.txt and skip pages we are asked not to fetch.", "We do not run ads in brand search, inject cookies, or buy traffic."],
        "about_sitemap": "Sitemap", "about_feed": "Open price change feed (Atom)",
        "footer_independent": "Independent price tracker. Prices, plan names and availability belong to each host and can change at any time - always confirm on the official page.",
        "footer_rules": "Site rules: .ilang/site.ilang",
        "empty_title": "Page not found", "empty_text": "There is nothing at this address. Try the home page.",
        "jump": "Jump to plan list",
        "currency_ref": "USD ref.",
        "last_update_human": "Last pipeline run: {date}",
    }
}
# 默认英文；其它 locale 回退英文（扩语言时在这里补一份字典即可）


def t(key: str, lang: str = "en", **kw) -> str:
    pack = T.get(lang, T["en"])
    s = pack.get(key, T["en"][key])
    return s.format(**kw) if kw else s


def brand_name(cfg) -> str:
    """品牌在页面上的显示名：site.ilang 里 ::RULE{render:brand_display=...} 优先，否则用 @SITE.brand。"""
    return getattr(cfg, "render", {}).get("brand_display") or cfg.brand


# ---------------------------------------------------------------- 小工具

def h(s) -> str:
    return html_mod.escape(str(s), quote=True)


def fmt_price(v) -> str:
    if v is None:
        return ""
    v = float(v)
    if abs(v - round(v)) < 0.005:
        return f"{int(round(v))}"
    return f"{v:.2f}".rstrip("0").rstrip(".")


def cur_symbol(c: str) -> str:
    return CUR_SYMBOL.get((c or "").upper(), (c or "") + " ")


def money(price, cur) -> str:
    return f"{cur_symbol(cur)}{fmt_price(price)}"


def slug(s: str) -> str:
    s = s.lower().replace("+", "-plus")
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "x"


def parse_dt(s: str | None):
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        try:
            return datetime.strptime(s[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except ValueError:
            return None


def long_date(s: str | None, lang: str = "en") -> str:
    d = parse_dt(s)
    if not d:
        return s or ""
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def month_year(s: str | None) -> str:
    d = parse_dt(s)
    if not d:
        return ""
    return f"{MONTHS[d.month - 1]} {d.year}"


def esc(s) -> str:
    return xml_escape(str(s), {"'": "&apos;", '"': "&quot;"})


# ---------------------------------------------------------------- 数据层

def usd_sort(o: dict) -> float:
    if o.get("price_usd") is not None:
        return float(o["price_usd"])
    if o.get("currency") == "USD":
        return float(o["price"])
    return 1e9  # 没有汇率的其它币种排在后，不瞎换算


def is_displayable(o: dict) -> bool:
    """有效优惠：active/expired 都算（expired 会带过期标记），stale 不算。"""
    return o.get("status") in ("active", "expired", "expiring") and o.get("price") is not None


def offer_slug(o: dict) -> str:
    return f"{slug(o['provider'])}-{slug(o['model'])}"


def deal_url(o: dict) -> str:
    return f"deal/{offer_slug(o)}.html"


def provider_url(name: str) -> str:
    return f"provider/{slug(name)}.html"


def out_link(o: dict, providers_by_name: dict) -> str:
    """出站链接：site.ilang 的 PROVIDERS 行里 affiliate: 有值就用它，否则用官网裸链。"""
    p = providers_by_name.get(o["provider"])
    aff = (p.affiliate if p else "") or ""
    base = aff or o.get("offer_url") or o.get("source_url") or (p.homepage if p else "#")
    if aff:
        return base
    return base


def sort_active(offers: list[dict]) -> list[dict]:
    return sorted([o for o in offers if o.get("status") == "active"],
                  key=lambda o: (bool(o.get("availability_note")), usd_sort(o), o["provider"], float(o["price"])))


# ---------------------------------------------------------------- 页面骨架

def canonical_path(path: str) -> str:
    """Cloudflare Pages (and similar hosts) redirect /x.html -> /x, so the canonical
    URL must be the clean one; otherwise every page declares a URL that 308s elsewhere."""
    return path[:-5] if path.endswith(".html") else path


def page(cfg, title: str, desc: str, path: str, body: str, jsonld: list | None = None,
         crumbs: list | None = None, og_type="website", extra_head: str = "", noindex=False) -> str:
    base = cfg.base_url
    brand = getattr(cfg, "render", {}).get("brand_display") or brand_name(cfg)
    site_name = f"{brand} · VPS price tracker"
    canonical = f"{base}/{canonical_path(path)}" if path else f"{base}/"
    if jsonld is None:
        jsonld = []
    if crumbs:
        items = []
        for i, (name, href) in enumerate(crumbs):
            items.append({"@type": "ListItem", "position": i + 1, "name": name, "item": f"{base}/{href}" if href else f"{base}/"})
        jsonld = [{"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": items}] + jsonld
    ld = ""
    for j in jsonld:
        ld += '<script type="application/ld+json">' + json.dumps(j, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + "</script>\n"
    tpl = (cfg.templates_dir / "base.html").read_text(encoding="utf-8")
    ld_extra = ""
    # 子目录页（deal/、provider/）用 ../ 回到站点根
    prefix = "../" if "/" in path else ""
    repl = {
        "{{ lang }}": cfg.language, "{{ title }}": h(title), "{{ desc }}": h(desc), "{{ canonical }}": h(canonical),
        "{{ site_name }}": h(site_name), "{{ brand }}": h(brand), "{{ og_image }}": h(f"{base}/assets/og.svg"),
        "{{ og_type }}": og_type, "{{ jsonld }}": ld, "{{ body }}": body, "{{ root_href }}": prefix,
        "{{ home_href }}": (prefix + "index.html") if prefix else "./",
        "{{ nav_home }}": t("nav_home"), "{{ nav_compare }}": t("nav_compare"), "{{ nav_about }}": t("nav_about"),
        "{{ tagline }}": t("tagline"), "{{ niche }}": h(cfg.niche), "{{ footer_independent }}": t("footer_independent"),
        "{{ footer_rules }}": t("footer_rules"), "{{ year }}": str(datetime.now(timezone.utc).year),
        "{{ extra_head }}": extra_head + ld_extra, "{{ noindex_meta }}": '<meta name="robots" content="noindex,follow">' if noindex else "",
    }
    out = tpl
    for k, v in repl.items():
        out = out.replace(k, v)
    return out


def badge(text: str, kind="") -> str:
    return f'<span class="badge {kind}">{h(text)}</span>'


def offer_badges(o: dict) -> str:
    b = []
    if o.get("price_changed_from") is not None and o["price_changed_from"] > o["price"]:
        b.append(badge(t("badge_dropped"), "drop"))
    if o.get("first_seen") and o["first_seen"] == o.get("fetched_at") and o.get("status") == "active":
        b.append(badge(t("badge_new"), "new"))
    if o.get("availability_note"):
        b.append(badge(t("badge_notavail"), "warn"))
    if o.get("status") == "expired":
        b.append(badge(t("badge_expired"), "ended"))
    if o.get("status") == "stale":
        b.append(badge(t("badge_stale"), "ended"))
    if o.get("contract_months"):
        b.append(badge(t("badge_contract", n=o["contract_months"]), "ghost"))
    if o.get("price_note") == "starting at" or o.get("price_note") == "from / month":
        b.append(badge(t("badge_from"), "ghost"))
    return "".join(b)


def price_html(o: dict, lang="en") -> str:
    main = f'<span class="price-main">{h(money(o["price"], o["currency"]))}</span><span class="price-unit">{t("mo_short")}</span>'
    ref = ""
    if o.get("price_usd") is not None and o.get("currency") != "USD":
        ref = f'<span class="price-ref" title="{h(t("note_ref"))}">≈ {h(money(o["price_usd"], "USD"))} {t("mo_short")} {h(t("currency_ref"))}</span>'
    return f'<span class="price">{main}{ref}</span>'


def spec_line(o: dict) -> str:
    parts = [o.get("ram"), o.get("cpu"), o.get("storage")]
    return " · ".join(p for p in parts if p)


def brand_css(cfg) -> str:
    r = getattr(cfg, "render", {})
    return f":root{{--accent:{r.get('accent', '#0f766e')};--ink:{r.get('ink', '#0b1220')};}}"


def line_chart_svg(hist: list[dict], w=640, hgt=180) -> str:
    """价格变化小图（仅当有历史时才有意义；没有历史不画）。"""
    if not hist:
        return ""
    pts = hist[-12:]
    vals = [float(p["price"]) for p in pts]
    lo, hi = min(vals), max(vals)
    pad = 36
    span = (hi - lo) or 1
    step = (w - pad * 2) / max(1, len(pts) - 1)
    xy = [(pad + i * step, hgt - 34 - (v - lo) / span * (hgt - 70)) for i, v in enumerate(vals)]
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in xy)
    dots = "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4"/>' for x, y in xy)
    labels = "".join(f'<text x="{x:.1f}" y="{hgt-10}" text-anchor="middle">{h(str(p["date"])[:10][5:])}</text>' for (x, _), p in zip(xy, pts))
    val_lbl = f'<text x="{pad}" y="18">high {h(fmt_price(hi))}</text><text x="{w-pad}" y="18" text-anchor="end">low {h(fmt_price(lo))}</text>'
    return (f'<svg class="chart" viewBox="0 0 {w} {hgt}" role="img" aria-label="Price history">'
            f'<polyline fill="none" stroke="currentColor" stroke-width="2.5" points="{poly}"/>{dots}'
            f'<g class="chart-txt">{val_lbl}{labels}</g></svg>')


# ---------------------------------------------------------------- 页面构建

def build_home(cfg, doc, active, providers_by_name) -> str:
    gen = doc["generated_at"]
    n_hosts = len(cfg.providers)
    cheapest = active[0] if active else None
    stats = f'''<section class="stats">
<div><b>{len(active)}</b><span>{t("stat_offers")}</span></div>
<div><b>{n_hosts}</b><span>{t("stat_hosts")}</span></div>
<div><b>{h(long_date(gen))}</b><span>{t("stat_updated")}</span></div>
<div><b>{h(money(cheapest["price_usd"], "USD")) if cheapest and cheapest.get("price_usd") else "-"}</b><span>{t("stat_cheapest")}</span></div>
</section>'''
    limit = int(getattr(cfg, "render", {}).get("featured_limit") or 30)
    rows = []
    for i, o in enumerate(active[:limit], 1):
        rows.append(f'''<tr>
<td class="rank">{i}</td>
<td><a class="plan" href="{deal_url(o)}">{h(o["model"])}</a>{offer_badges(o)}<div class="sub">{h(spec_line(o))}</div></td>
<td><a href="{provider_url(o["provider"])}">{h(o["provider_title"])}</a></td>
<td class="num">{price_html(o)}</td>
<td class="num muted">{h(money(o["price_usd"], "USD")) if o.get("price_usd") else ""}</td>
<td><a class="btn small" href="{h(out_link(o, providers_by_name))}" rel="nofollow sponsored noopener" target="_blank">{t("cta_visit")} ↗</a></td>
</tr>''')
    table = f'''<div class="table-wrap"><table>
<thead><tr><th>{t("table_rank")}</th><th>{t("table_plan")}</th><th>{t("table_host")}</th><th class="num">{t("table_price")}</th><th class="num">USD</th><th></th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>'''
    hosts = "".join(
        f'<a class="chip" href="{provider_url(p.name)}">{h(getattr(cfg, "display", {}).get(p.name, p.name))}'
        f' <span>{sum(1 for o in active if o["provider"] == p.name)}</span></a>' for p in cfg.providers)
    body = f'''<section class="hero">
<div class="hero-copy"><p class="eyebrow"><span class="live-dot" aria-hidden="true"></span> VPS PRICE TRACKER</p>
<h1>Compare VPS prices from official host pages</h1>
<p class="lead">Current plans and prices, checked every {cfg.update_hours} hours. If a price cannot be verified on a public provider page, it is not listed.</p>
<div class="hero-meta"><p class="asof">{t("asof", date=long_date(gen))}</p><a href="compare.html" class="btn ghost">{t("hero_cta2")} <span aria-hidden="true">↗</span></a></div></div>
<div class="hero-summary" aria-label="Price tracker summary"><div><strong>{len(active)}</strong><span>{t("stat_offers")}</span></div><div><strong>{n_hosts}</strong><span>{t("stat_hosts")}</span></div></div>
</section>
<section id="table">
<div class="section-heading"><div><p class="eyebrow">PRICE RANKING</p><h2>Cheapest VPS plans</h2></div><label class="search"><span>Filter plans</span><input id="filter" type="search" placeholder="Host, plan or specs" aria-controls="home-plans"></label></div>
<p id="result-count" class="filter-status" role="status" aria-live="polite"></p>{table.replace('<tbody>', '<tbody id="home-plans">')}
<p class="fine">{t("note_ref")} {t("note_vat")}</p></section>'''
    body += f'''<section class="hosts"><h2>Hosts tracked</h2><div class="chips">{hosts}</div></section>
<script>(()=>{{const input=document.getElementById('filter'),rows=[...document.querySelectorAll('#home-plans tr')],count=document.getElementById('result-count');if(!input||!count)return;function update(){{const q=input.value.trim().toLowerCase();let shown=0;for(const row of rows){{const match=row.textContent.toLowerCase().includes(q);row.hidden=!match;if(match)shown++;}}count.textContent=q?shown+' of '+rows.length+' plans shown':rows.length+' plans · sorted by price';}}input.addEventListener('input',update);update();}})();</script>'''
    item_list = {
        "@context": "https://schema.org", "@type": "ItemList", "name": "Cheapest VPS plans",
        "itemListOrder": "https://schema.org/ItemListOrderAscending",
        "numberOfItems": len(active[:limit]),
        "itemListElement": [{"@type": "ListItem", "position": i, "url": f'{cfg.base_url}/{canonical_path(deal_url(o))}', "name": f'{o["title"]} - {money(o["price"], o["currency"])}/mo'}
                            for i, o in enumerate(active[:limit], 1)],
    }
    title = 'Cheap VPS Deals | VPS Price Radar'
    desc = t("hero_p", freq=cfg.update_hours)
    extra = '<script type="application/ld+json">' + json.dumps({
        "@context": "https://schema.org", "@type": "WebSite", "name": brand_name(cfg), "url": f"{cfg.base_url}/",
        "description": desc, "inLanguage": getattr(cfg, "render", {}).get("default_language") or cfg.language,
        "publisher": {"@type": "Organization", "name": brand_name(cfg), "url": f"{cfg.base_url}/"},
    }, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + "</script>"
    # page() 会把 jsonld 列表拼成 script；这里把 extra 作为“字符串 jsonld”传入会进 extra_head，item_list 仍走列表
    return page(cfg, title, desc, "", body, [item_list], extra_head=extra)


def build_provider(cfg, doc, pcfg, offers, active_all, providers_by_name, lang="en") -> str:
    gen = doc["generated_at"]
    pname = pcfg.name
    ptitle = next((o["provider_title"] for o in offers if o.get("provider_title")), getattr(cfg, "display", {}).get(pname, pname))
    active = sort_active(offers)
    path = provider_url(pname)
    title = t("provider_title", host=ptitle, date=month_year(gen))
    if active:
        lo = active[0]
        hi = active[-1]
        desc = t("provider_intro", host=ptitle, date=long_date(gen), count=len(active)) + f' From {money(lo["price"], lo["currency"])} to {money(hi["price"], hi["currency"])} per month.'
    else:
        desc = t("provider_intro", host=ptitle, date=long_date(gen), count=0)

    rows = []
    for i, o in enumerate(active, 1):
        rows.append(f'''<tr>
<td class="rank">{i}</td>
<td><a class="plan" href="../{deal_url(o)}">{h(o["model"])}</a>{offer_badges(o)}<div class="sub">{h(spec_line(o))}</div></td>
<td class="num">{price_html(o)}</td>
<td class="num muted">{h(money(o["price_usd"], "USD")) if o.get("price_usd") else ""}</td>
<td><a class="btn small" href="{h(out_link(o, providers_by_name))}" rel="nofollow sponsored noopener" target="_blank">{t("cta_visit")} ↗</a></td>
</tr>''')
    table = ""
    if rows:
        table = f'''<div class="table-wrap"><table>
<thead><tr><th>{t("table_rank")}</th><th>{t("table_plan")}</th><th class="num">{t("table_price")}</th><th class="num">USD</th><th></th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div><p class="fine">{t("note_ref")} {t("note_vat")}</p>'''
    else:
        table = f'<div class="notice"><b>{h(t("provider_noprice"))}</b></div>'

    # 过期/下架条目
    gone = [o for o in offers if o.get("status") in ("expired", "stale")]
    gone_html = ""
    if gone:
        items = "".join(f'<li>{h(o["model"])} — {h(money(o["price"], o["currency"]))}{t("mo_short")} {offer_badges(o)} <span class="muted">{h(t("badge_expired") if o.get("status") == "expired" else t("badge_stale"))}</span></li>' for o in gone)
        gone_html = f'<section><h2>Earlier listings</h2><ul class="gone">{items}</ul></section>'

    pentry = next((e for e in doc["providers"] if e["name"] == pname), None)
    notes_html = ""
    if pentry and pentry.get("notes"):
        notes_html = f'<details class="notes"><summary>{t("provider_reason")}</summary><ul>' + "".join(f"<li>{h(n)}</li>" for n in pentry["notes"][:20]) + "</ul></details>"

    body = f'''<nav class="crumbs"><a href="../index.html">{t("nav_home")}</a> / <span>{h(ptitle)}</span></nav>
<h1>{t("provider_h1", host=ptitle)}</h1>
<p class="lead">{t("provider_intro", host=ptitle, date=long_date(gen), count=len(active))}</p>
<p class="asof"><a href="{h(pcfg.homepage)}" rel="nofollow noopener" target="_blank">{t("provider_source")} ↗</a></p>
{table}
{gone_html}
{notes_html}
<section class="see-also"><a class="btn ghost" href="../compare.html">Compare with other hosts</a></section>'''

    jsonld = []
    if active:
        usd_priced = [o["price_usd"] for o in active if o.get("price_usd") is not None]
        offers_ld = []
        for o in active:
            sys_avail = "OutOfStock" if o.get("availability_note") else ("InStock" if o.get("status") == "active" else "Discontinued")
            od = {"@type": "Offer", "name": o["model"], "price": o["price"], "priceCurrency": o["currency"],
                  "url": f'{cfg.base_url}/{canonical_path(deal_url(o))}', "availability": f"https://schema.org/{sys_avail}"}
            if o.get("valid_until"):
                od["priceValidUntil"] = o["valid_until"]
            offers_ld.append(od)
        prod = {"@type": "Service", "name": f"{ptitle} VPS hosting", "provider": {"@type": "Organization", "name": ptitle, "url": pcfg.homepage},
                "areaServed": "Worldwide", "url": f"{cfg.base_url}/{path}"}
        # 页面标着暂不可开（not available）的机型不算 InStock
        for od, o in zip(offers_ld, active):
            if o.get("availability_note"):
                od["availability"] = "https://schema.org/OutOfStock"
        if usd_priced and len(usd_priced) == len(active):
            prod["offers"] = {"@type": "AggregateOffer", "priceCurrency": "USD", "lowPrice": min(usd_priced),
                              "highPrice": max(usd_priced), "offerCount": len(active), "offers": offers_ld}
        else:
            prod["offers"] = offers_ld
        jsonld.append({"@context": "https://schema.org", **prod})
    crumbs = [("Home", ""), (ptitle, path)]
    return page(cfg, title, desc, path, body, jsonld, crumbs)


def build_deal(cfg, doc, o, siblings, providers_by_name) -> str:
    gen = doc["generated_at"]
    path = deal_url(o)
    ptitle = o["provider_title"]
    dtype = "offer" if o.get("status") == "active" else "website"
    when = parse_dt(o.get("fetched_at") or gen)
    when_s = when.strftime("%Y-%m-%d") if when else ""
    title = f'{o["title"]} - {money(o["price"], o["currency"])}/mo ({month_year(gen)})'
    desc = f'{o["title"]} costs {money(o["price"], o["currency"])} per month per the official {ptitle} page, checked {long_date(o.get("fetched_at"))} by {brand_name(cfg)}.'
    if o.get("valid_until"):
        desc += f' Offer listed as valid until {o["valid_until"]}.'
    desc += " Source-linked, no estimates."

    live = o.get("status") == "active" and not o.get("availability_note")
    price_big = f'''<div class="deal-price">{price_html(o)}</div>
<p class="fine">{t("deal_price_label")}{(" · " + o["vat_note"]) if o.get("vat_note") else ""}</p>'''
    badges = offer_badges(o)
    cta = f'<a class="btn" href="{h(out_link(o, providers_by_name))}" rel="nofollow sponsored noopener" target="_blank">{t("deal_official", host=h(ptitle))} ↗</a>'

    facts_rows = [
        (t("fact_host"), f'<a href="../{provider_url(o["provider"])}">{h(ptitle)}</a>'),
        (t("fact_plan"), h(o["model"])),
        (t("fact_price"), f'{h(money(o["price"], o["currency"]))} {t("month")}'),
    ]
    if o.get("price_usd") is not None and o.get("currency") != "USD":
        facts_rows.append(("USD ref.", f'{h(money(o["price_usd"], "USD"))} <span class="muted">({h(t("note_ref"))})</span>'))
    for key, label in (("ram", "fact_ram"), ("cpu", "fact_cpu"), ("storage", "fact_storage"), ("contract_months", "fact_term"), ("vat_note", "fact_vat"), ("valid_until", "fact_until")):
        if o.get(key) not in (None, ""):
            val = f'{o["contract_months"]} months' if key == "contract_months" else o[key]
            facts_rows.append((t(label), h(val)))
    facts_rows.append((t("fact_checked"), h(long_date(o.get("fetched_at")))))
    facts_rows.append((t("fact_first"), h(long_date(o.get("first_seen")))))
    facts_rows.append((t("fact_source"), f'<a href="{h(o["source_url"])}" rel="nofollow noopener" target="_blank">{h(o["source_url"])}</a>'))
    # 去掉网站自己的参数：展示官方来源页的干净地址即可
    facts = "".join(f'<div class="fact"><dt>{h(k)}</dt><dd>{v}</dd></div>' for k, v in facts_rows)

    hist = data_hist = o.get("price_history") or []
    chart = line_chart_svg(hist) if len(hist) >= 2 else ""
    if hist:
        hist_html = chart + "<ul class='history'>" + "".join(f'<li>{h(str(p["date"])[:10])}: {h(money(p["price"], o["currency"]))}</li>' for p in hist) + "</ul>"
    else:
        hist_html = f'<p class="muted">{t("deal_history_empty")}</p>'

    # 同厂商其它方案（最多 8 个，当前价格最近）
    others = [s for s in sort_active(siblings) if s["key"] != o["key"]]
    others.sort(key=lambda s: abs(usd_sort(s) - usd_sort(o)))
    rel = sorted(others[:8], key=usd_sort)
    rel_html = ""
    if rel:
        rel_html = f'<section><h2>{t("deal_related", host=h(ptitle))}</h2><div class="cards">' + "".join(
            f'<a class="card" href="{offer_slug(s)}.html"><span class="c-model">{h(s["model"])}</span><span class="c-price">{h(money(s["price"], s["currency"]))}{t("mo_short")}</span><span class="sub">{h(spec_line(s))}</span></a>' for s in rel) + "</div></section>"

    if o.get("status") == "active":
        avail = "https://schema.org/InStock"
        if o.get("availability_note"):
            avail = "https://schema.org/OutOfStock"
    else:
        avail = "https://schema.org/Discontinued"

    offer_ld = {
        "@type": "Offer", "name": o["model"], "price": o["price"], "priceCurrency": o["currency"],
        "availability": avail, "url": f"{cfg.base_url}/{path}",
        "description": f'{o["model"]} VPS plan from {ptitle} listed at {money(o["price"], o["currency"])} per month on the official {ptitle} pricing page.',
        "seller": {"@type": "Organization", "name": ptitle, "url": o["source_url"]},
    }
    if o.get("valid_until"):
        offer_ld["priceValidUntil"] = o["valid_until"]
    if o.get("offer_url"):
        offer_ld["itemOffered"] = {"@type": "Service", "name": f'{ptitle} {o["model"]}', "url": o["offer_url"]}
    jsonld = [{"@context": "https://schema.org", "@type": "Product", "name": o["title"],
               "description": f'{ptitle} {o["model"]} VPS plan at {money(o["price"], o["currency"])} per month, as listed on the official pricing page and read by {brand_name(cfg)}.',
               "brand": {"@type": "Brand", "name": ptitle}, "offers": offer_ld}]
    crumbs = [("Home", ""), (ptitle, provider_url(o["provider"])), (o["model"], path)]

    body = f'''<nav class="crumbs"><a href="../index.html">{t("nav_home")}</a> / <a href="../{provider_url(o["provider"])}">{h(ptitle)}</a> / <span>{h(o["model"])}</span></nav>
<article class="deal">
<p class="eyebrow">{h(ptitle)} · {h(o.get("fetched_at", "")[:10])}</p>
<h1>{h(o["title"])}{badges}</h1>
<div class="deal-top"><div>{price_big}</div><div class="deal-cta">{cta}<p class="fine">{t("asof", date=long_date(o.get("fetched_at")))}. {t("note_ref") if o.get("currency") != "USD" else ""}</p></div></div>
<section><h2>{t("deal_facts")}</h2><dl class="facts">{facts}</dl></section>
<section><h2>{t("deal_history")}</h2>{hist_html}</section>
{rel_html}
<section class="see-also"><a class="btn ghost" href="../{provider_url(o["provider"])}">{t("deal_all_plans", host=h(ptitle))}</a> <a class="btn ghost" href="../compare.html">{t("nav_compare")}</a></section>
</article>'''
    return page(cfg, title, desc, path, body, jsonld, crumbs, og_type="product")


def build_compare(cfg, doc, active, providers_by_name) -> str:
    gen = doc["generated_at"]
    path = "compare.html"
    title = t("compare_title", n=len(cfg.providers), date=month_year(gen))
    desc = t("compare_intro", date=long_date(gen))
    rows = []
    for i, o in enumerate(active, 1):
        rows.append(f'''<tr data-host="{h(o["provider"])}">
<td class="rank">{i}</td>
<td><a class="plan" href="{deal_url(o)}">{h(o["model"])}</a>{offer_badges(o)}</td>
<td><a href="{provider_url(o["provider"])}">{h(o["provider_title"])}</a></td>
<td class="num">{price_html(o)}</td>
<td class="num muted">{h(money(o["price_usd"], "USD")) if o.get("price_usd") else ""}</td>
<td>{h(spec_line(o))}</td>
<td><a class="btn small" href="{h(out_link(o, providers_by_name))}" rel="nofollow sponsored noopener" target="_blank">{t("cta_visit")} ↗</a></td>
</tr>''')
    chips = '<button class="chip active" data-host="all">All</button>' + "".join(
        f'<button class="chip" data-host="{h(p.name)}">{h(getattr(cfg, "display", {}).get(p.name, p.name))}</button>' for p in cfg.providers)
    body = f'''<nav class="crumbs"><a href="index.html">{t("nav_home")}</a> / <span>{t("nav_compare")}</span></nav>
<h1>{t("compare_h1")}</h1>
<p class="lead">{t("compare_intro", date=long_date(gen))}</p>
<div class="chips" id="host-filter">{chips}</div>
<div class="table-wrap"><table id="compare-table">
<thead><tr><th>{t("table_rank")}</th><th>{t("table_plan")}</th><th>{t("table_host")}</th><th class="num">{t("table_price")}</th><th class="num">USD</th><th>{t("table_specs")}</th><th></th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>
<p class="fine">{t("note_ref")} {t("note_vat")}</p>
<script>
(function(){{var btns=document.querySelectorAll("#host-filter .chip"),rows=document.querySelectorAll("#compare-table tbody tr");
btns.forEach(function(b){{b.addEventListener("click",function(){{btns.forEach(function(x){{x.classList.remove("active")}});b.classList.add("active");
var h=b.getAttribute("data-host");rows.forEach(function(r){{r.style.display=(h==="all"||r.getAttribute("data-host")===h)?"":"none"}});}});}});}})();
</script>'''
    item_list = {"@context": "https://schema.org", "@type": "ItemList", "name": "VPS price comparison",
                 "numberOfItems": len(active),
                 "itemListElement": [{"@type": "ListItem", "position": i, "url": f'{cfg.base_url}/{canonical_path(deal_url(o))}', "name": o["title"]} for i, o in enumerate(active, 1)]}
    crumbs = [("Home", ""), (t("nav_compare"), path)]
    return page(cfg, title, desc, path, body, [item_list], crumbs)


def build_about(cfg, doc) -> str:
    gen = doc["generated_at"]
    path = "about.html"
    title = t("about_title", brand=brand_name(cfg))
    items = "".join(f"<li>{h(x)}</li>" for x in t("about_rules_list"))
    body = f'''<nav class="crumbs"><a href="index.html">{t("nav_home")}</a> / <span>{t("nav_about")}</span></nav>
<h1>{t("about_h1")}</h1>
<p class="lead">{t("about_p1")}</p>
<section><h2>Who runs VPS Deals</h2><p>VPS Deals is maintained by JIUWEI. It helps readers compare VPS hosting plans using prices read from public provider pages. The site is independent of the providers it lists.</p>
<p>For corrections or questions, visit the <a href="contact.html">contact page</a>.</p></section>
<section><h2>{t("about_sources")}</h2><p>{t("about_sources_p", freq=cfg.update_hours)}</p>
<p class="muted">{t("last_update_human", date=long_date(gen))}</p></section>
<section><h2>{t("about_rules")}</h2><ul>{items}</ul></section>
<section><p><a href="sitemap.xml">{t("about_sitemap")}</a> · <a href="feed.xml">{t("about_feed")}</a></p></section>'''
    return page(cfg, title, t("about_p1"), path, body, [], [("Home", ""), (t("nav_about"), path)])

def build_contact(cfg) -> str:
    body = '''<h1>Contact VPS Deals</h1>
<p class="lead">Contact JIUWEI about price corrections, site feedback or privacy questions.</p>
<section><h2>Email</h2><p>Write to <a href="mailto:99xiejin@gmail.com">99xiejin@gmail.com</a>. For a price correction, include the plan URL and the provider's pricing page so the listing can be checked.</p></section>'''
    return page(cfg, "Contact VPS Deals", "Contact the maintainer of VPS Deals about corrections, feedback or privacy.", "contact.html", body)

def build_privacy(cfg) -> str:
    body = '''<h1>Privacy policy</h1>
<p class="lead">This policy describes how VPS Deals handles information when you visit the site or contact its maintainer.</p>
<section><h2>Website hosting</h2><p>The site is hosted on Cloudflare Pages. Hosting and network services may process request information such as IP addresses, browser details and requested URLs to deliver and secure pages. See <a href="https://www.cloudflare.com/privacypolicy/">Cloudflare's privacy policy</a> for its handling of personal data.</p></section>
<section><h2>Google Analytics</h2><p>On vps-price-radar.pages.dev we use Google Analytics to understand site traffic and interactions. Google may process usage information, device and browser details and online identifiers, and use cookies such as _ga. See <a href="https://policies.google.com/privacy">Google's privacy policy</a> and <a href="https://tools.google.com/dlpage/gaoptout">Google's opt-out browser add-on</a>.</p></section>
<section><h2>Cookies and advertising</h2><p>The static pages do not set advertising cookies. VPS Deals plans to display third-party advertising. If advertising is enabled, ad providers may use cookies or similar technologies and process device or browsing information according to their policies. We will update this policy and provide any required consent controls before enabling advertising.</p></section>
<section><h2>Messages you send</h2><p>If you email us, we use the information you provide to respond to your request. Avoid sending sensitive information. For privacy questions or requests, use the <a href="contact.html">contact page</a>.</p></section>
<section><h2>External links</h2><p>Provider links lead to third-party websites with their own privacy policies. Review those policies before submitting information.</p></section>'''
    return page(cfg, "Privacy policy | VPS Deals", "How VPS Deals handles hosting data, email and planned third-party advertising.", "privacy.html", body)


def build_404(cfg) -> str:
    body = f'<section class="notice"><h1>{t("empty_title")}</h1><p>{t("empty_text")}</p><p><a class="btn" href="index.html">{t("nav_home")}</a></p></section>'
    return page(cfg, f"{t('empty_title')} - {brand_name(cfg)}", t("empty_text"), "404.html", body, [], None, noindex=True)


def build_sitemap(cfg, urls: list[tuple[str, str]]) -> str:
    rows = "".join(f"  <url>\n    <loc>{esc(cfg.base_url + '/' + canonical_path(p) if p else cfg.base_url + '/')}</loc>\n    <lastmod>{esc(lm)}</lastmod>\n  </url>\n" for p, lm in urls)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + rows + "</urlset>\n")


def build_robots(cfg) -> str:
    return (f"User-agent: *\nAllow: /\nContent-Signal: search=yes, ai-input=no, ai-train=no\n\nSitemap: {cfg.base_url}/sitemap.xml\n")


def build_feed(cfg, doc, active) -> str:
    gen = doc["generated_at"]
    entries = []
    for o in active:
        if o.get("first_seen") != gen and o.get("price_changed_from") is None:
            continue
        upd = gen
        if o.get("price_changed_from") is not None:
            summ = f'{o["title"]}: price changed from {money(o["price_changed_from"], o["currency"])} to {money(o["price"], o["currency"])} per month.'
        else:
            summ = f'{o["title"]}: {money(o["price"], o["currency"])} per month at {o["provider_title"]} (new on {brand_name(cfg)}).'
        link = f'{cfg.base_url}/{canonical_path(deal_url(o))}'
        entries.append(f'  <entry>\n    <title>{esc(o["title"])}</title>\n    <link href="{esc(link)}"/>\n    <id>{esc(link)}</id>\n    <updated>{esc(upd)}</updated>\n    <summary>{esc(summ)}</summary>\n  </entry>\n')
    return ('<?xml version="1.0" encoding="utf-8"?>\n<feed xmlns="http://www.w3.org/2005/Atom">\n'
            f'  <title>{esc(brand_name(cfg))} - VPS price changes</title>\n  <link href="{esc(cfg.base_url)}/feed.xml" rel="self"/>\n'
            f'  <link href="{esc(cfg.base_url)}/"/>\n  <id>{esc(cfg.base_url)}/</id>\n  <updated>{esc(gen)}</updated>\n'
            f'  <author><name>{esc(brand_name(cfg))}</name></author>\n' + "".join(entries) + "</feed>\n")


def build(cfg, write=True) -> dict:
    if not cfg.base_url:
        raise SystemExit("site.ilang 里 @SITE 的 base_url 为空：先在 ::STATE{@SITE,...} 写好站点地址（可以先填占位，部署后回写真实 pages.dev）")
    doc = json.loads(cfg.offers_data.read_text(encoding="utf-8"))
    offers = doc.get("offers", [])
    out = cfg.output_dir
    providers_by_name = {p.name: p for p in cfg.providers}
    # 防止配置与数据不一致：站点页面的厂商清单来自 site.ilang，不在配置里的厂商不进站
    offers = [o for o in offers if o["provider"] in providers_by_name]
    disp = {p.name: next((o.get("provider_title") for o in offers if o["provider"] == p.name), p.name) for p in cfg.providers}
    setattr(cfg, "display", disp)
    show_unavail = str(getattr(cfg, "render", {}).get("show_unavailable", "yes")).lower() not in ("no", "false", "0")
    if not show_unavail:
        offers = [o for o in offers if not o.get("availability_note")]
    active = sort_active(offers)
    all_display = [o for o in offers if is_displayable(o)]

    # 清掉上一次构建留下的生成目录：厂商页、详情页、对比页、sitemap 等每次全量重写。
    # 这样从 site.ilang 里删掉一家厂商/一条优惠后，旧页面不会残留在 site/ 里。
    if write:
        for stale in ("deal", "provider"):
            d = out / stale
            if d.is_dir():
                shutil.rmtree(d)
            elif d.exists():
                d.unlink()
        for stale in ("index.html", "compare.html", "about.html", "contact.html", "privacy.html", "404.html", "sitemap.xml", "robots.txt", "feed.xml"):
            f = out / stale
            if f.exists():
                f.unlink()

    pages = {}
    pages["index.html"] = build_home(cfg, doc, active, providers_by_name)
    pages["compare.html"] = build_compare(cfg, doc, active, providers_by_name)
    pages["about.html"] = build_about(cfg, doc)
    pages["contact.html"] = build_contact(cfg)
    pages["privacy.html"] = build_privacy(cfg)
    pages["404.html"] = build_404(cfg)
    # Editorial guides are reviewed source files; include them in every rebuild.
    guides = []
    for guide_file in sorted((ROOT / "guides").glob("*.json")):
        guide = json.loads(guide_file.read_text(encoding="utf-8"))
        path = f'guides/{guide_file.stem}.html'
        body = guide["body"].removeprefix('<main class="container">').removesuffix('</main>')
        # Skip offscreen layout and painting on the storage comparison guide.
        # Keep the table and figures in the document for keyboard and search access.
        guide_head = ""
        if guide_file.stem == "cheap-vps-storage-type-prices":
            guide_head = """<style>
.data-guide > .table-wrap {
  content-visibility: auto;
  contain-intrinsic-block-size: auto 260px;
}
.data-guide > .coverage-figure ~ .coverage-figure {
  content-visibility: auto;
  contain-intrinsic-block-size: auto 200px;
}
</style>"""
        pages[path] = page(cfg, guide["title"], guide["description"], path, body, extra_head=guide_head)
        guides.append((canonical_path(path), guide["date"]))
    if guides:
        links = "".join(f'<li><a href="/{h(path)}">{h(path.split("/")[-1].replace("-", " "))}</a></li>' for path, _ in guides)
        pages["index.html"] = pages["index.html"].replace("</main>", f'<section><h2>VPS guides</h2><ul>{links}</ul></section></main>')
    # 厂商页：site.ilang 里每家都生成（没价也留页并说明）
    for p in cfg.providers:
        p_offers = [o for o in offers if o["provider"] == p.name]
        pages[f"provider/{slug(p.name)}.html"] = build_provider(cfg, doc, p, p_offers, active, providers_by_name)
    # 详情页：每条可展示优惠一页（一个方案一条，slug 里含厂商+方案名）
    deals = []
    for o in all_display:
        sib = [x for x in all_display if x["provider"] == o["provider"]]
        pages[f"deal/{offer_slug(o)}.html"] = build_deal(cfg, doc, o, sib, providers_by_name)
        deals.append(o)

    # 样式与分享图
    assets = out / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    css = (cfg.templates_dir / "style.css").read_text(encoding="utf-8")
    (assets / "style.css").write_text(brand_css(cfg) + "\n" + css, encoding="utf-8")
    (assets / "favicon.svg").write_bytes((cfg.templates_dir / "favicon.svg").read_bytes())
    og = (cfg.templates_dir / "og.svg").read_text(encoding="utf-8")
    og = og.replace("{{brand}}", h(brand_name(cfg))).replace("{{line2}}", h(f'{len(active)} verified plans from {len(cfg.providers)} hosts')).replace("{{line3}}", h(f'Updated {long_date(doc.get("generated_at"))} · prices from official pages')).replace("{{accent}}", getattr(cfg, "render", {}).get("accent", "#0f766e"))
    (assets / "og.svg").write_text(og, encoding="utf-8")

    # 对外的数据副本（给想复用的人）：只留当前配置里的厂商，删掉的厂商不能残留在站点上
    public_doc = dict(doc)
    public_doc["offers"] = offers
    public_doc["providers"] = [p.name for p in cfg.providers]
    (out / "data").mkdir(exist_ok=True)
    (out / "data" / "offers.json").write_text(json.dumps(public_doc, ensure_ascii=False, indent=1), encoding="utf-8")

    gen = doc.get("generated_at") or ""
    urls = [("", gen), ("compare.html", gen), ("about.html", gen), ("contact.html", gen), ("privacy.html", gen)]
    for p in cfg.providers:
        last = max([o.get("fetched_at", gen) for o in offers if o["provider"] == p.name] or [gen])
        urls.append((canonical_path(f"provider/{slug(p.name)}.html"), last))
    for o in deals:
        urls.append((canonical_path(deal_url(o)), o.get("fetched_at") or gen))
    urls.extend(guides)
    pages["sitemap.xml"] = build_sitemap(cfg, urls)
    pages["robots.txt"] = build_robots(cfg)
    pages["feed.xml"] = build_feed(cfg, doc, active)

    if write:
        # 注意：这里不能清空 out —— assets/ 和 data/ 在进入本分支前已经写进 site/ 了
        for rel, content in pages.items():
            fp = out / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(content, encoding="utf-8")
        # 不复制 404.html 进 sitemap（已自然排除）
    if write:
        from agent_support import publish
        records = []
        for o in active:
            if o not in deals:
                continue
            record = {k: o[k] for k in ("key", "provider", "provider_title", "model", "title", "price", "currency", "price_unit", "status", "source_url", "fetched_at", "valid_until", "availability", "ram", "cpu", "storage", "term", "vat_note") if k in o}
            record["id"] = hashlib.sha256(o["key"].encode()).hexdigest()[:20]
            record["url"] = cfg.base_url + "/" + canonical_path(deal_url(o))
            records.append(record)
        publish(out, pages, records, cfg.base_url)
    return {"pages": len(pages), "deals": len(deals), "active": len(active), "providers": len(cfg.providers), "out": str(out)}


def main(argv=None):
    ap = argparse.ArgumentParser(description="data/offers.json + .ilang/site.ilang -> site/")
    ap.add_argument("--config", default=None)
    args = ap.parse_args(argv)
    cfg = load_config(args.config)
    res = build(cfg)
    print(f"[build] pages={res['pages']} deals={res['deals']} active={res['active']} providers={res['providers']} -> {res['out']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

