# -*- coding: utf-8 -*-
# I-LANG-DECL BEGIN
# ILANG
# TYPE module
# PROJECT vps-deals-promo-radar
# ROLE parsers
# BOUNDARY:never:编造价格 型号 有效期；把页面原文当标题|scope:permanent
# I-LANG-DECL END
"""
parsers.py — 每个厂商一个确定性解析器。

约定：parse_<name>(html, source_url) -> (plans, notes)
  plans: list[dict]  每条至少有 model / price / currency / offer_url，取不到价不带 price
  notes: list[str]   解析时被丢弃或标注的原因（写进 offers.json，方便人核查）
不做网络请求、不做任何猜测：页面里读不到当期售价就不产出 price。
"""
from __future__ import annotations

import json
import re

from dom import Node, json_ld_blocks, parse

# ---------------------------------------------------------------- 通用小工具

_NUM_RE = re.compile(r"(\d[\d,]*\.?\d*)")


def _num(s: str):
    if s is None:
        return None
    m = _NUM_RE.search(s.replace("\u00a0", " "))
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except ValueError:
        return None


def _abs(url: str, base: str) -> str:
    from urllib.parse import urljoin
    return urljoin(base, url.strip())


def _infer_currency(symbol: str, fallback="USD") -> str:
    if "$" in symbol:
        return "USD"
    if "€" in symbol:
        return "EUR"
    if "£" in symbol:
        return "GBP"
    return fallback


_GLUE_RE = re.compile(r"(?<=\d)(?=(?:GB|TB|MB|vCPU|vCore|Cores?|CPU)\b)")


def _despace(text: str) -> str:
    """DOM 文本拼接处常出现 "4 GB64 GB" 这种数字粘数字，插个空格再解析，避免把 64 读成 464。"""
    return _GLUE_RE.sub(" ", text.replace("\u00a0", " "))


def _specs(text: str) -> dict:
    """从套餐卡文本里抠规格：内存 / vCPU / 存储。只取明确出现的数字。"""
    out = {}
    t = _despace(text)
    m = re.search(r"(\d+(?:\.\d+)?)\s*(GB|TB)\s*(?:DDR\d\s*)?RAM", t, re.I)
    if not m:
        m = re.search(r"RAM[:\s]*(\d+(?:\.\d+)?)\s*(GB|TB)", t, re.I)
    if m:
        out["ram"] = f"{m.group(1)} {m.group(2).upper()}"
    m = re.search(r"(\d+)\s*(?:vCPU|vCore|Core|Cores|CPU)", t, re.I)
    if m:
        out["cpu"] = f"{m.group(1)} vCPU"
    m = re.search(r"(\d+(?:\.\d+)?)\s*(GB|TB)\s*(?:SSD|NVMe)", t, re.I)
    if m:
        out["storage"] = f"{m.group(1)} {m.group(2).upper()}"
    return out


# ---------------------------------------------------------------- hetzner

def parse_hetzner(html: str, source_url: str):
    """Hetzner Cloud 套餐矩阵：div.cloud-matrix-product（服务端渲染的月度封顶价）。"""
    root = parse(html)
    plans, notes = [], []
    for card in root.find_all("div", cls="cloud-matrix-product"):
        name_n = card.first("div", cls="name-cell")
        model = name_n.text() if name_n else ""
        if not model or len(model) > 24 or not re.match(r"^[A-Z]{2,4}\d", model):
            notes.append("hetzner: 卡片没有可识别的型号名，丢弃")
            continue
        t = card.text()
        # 月价只认 "€ 5.99 per month" 这种完整写法；小时价不算
        m = re.search(r"([€$£])\s*(\d+[.,]\d{2})\s*per month", t, re.I)
        if not m:
            notes.append(f"hetzner: {model} 没有服务端渲染的月价，丢弃")
            continue
        price = float(m.group(2).replace(",", "."))
        cur = _infer_currency(m.group(1))
        plan = {"model": model, "price": price, "currency": cur, "price_unit": "month",
                "source_url": source_url}
        not_avail = "not-available" in (card.attrs.get("class") or "").split()
        if not_avail:
            plan["available"] = False
            notes.append(f"hetzner: {model} 页面标着 not available（仅价格可查）")
        # 规格：卡片头部形如 "CX23 not available 2 Intel®/AMD 4 GB 40 GB NVMe"
        head = _despace(t.split("from /month")[0])
        hm = re.search(r"not available\s+(\d+)\s+\S+\s+(\d+)\s*GB\s+(\d+)\s*GB\s*(NVMe|SSD)?", head)
        if hm:
            plan["cpu"] = hm.group(1) + " vCPU"
            plan["ram"] = hm.group(2) + " GB"
            plan["storage"] = hm.group(3) + " GB" + ((" " + hm.group(4)) if hm.group(4) else "")
        elif re.search(r"(\d+)\s+Intel", head):
            m2 = re.search(r"(\d+)\s+Intel\S*\s+(\d+)\s*GB\s+(\d+)\s*GB", head)
            if m2:
                plan["cpu"] = m2.group(1) + " vCPU"
                plan["ram"] = m2.group(2) + " GB"
                plan["storage"] = m2.group(3) + " GB"
        # 购买链接：指向控制台创建页的按钮（没有联盟链接时是官网裸链）
        for a in card.find_all("a"):
            href = a.attrs.get("href", "")
            if "console.hetzner.com" in href and "type=" in href:
                plan["offer_url"] = href if href.startswith("http") else _abs(href, source_url)
                break
        plan.setdefault("offer_url", source_url)
        plans.append(plan)
    return plans, notes


# ---------------------------------------------------------------- netcup

def _netcup_specs(card) -> dict:
    """netcup 卡片规格在 <li> 里（<span>4 GB</span> RAM），按 li 文本单独取，单位在数字后面。"""
    out = {}
    for li in card.find_all("li"):
        t = _despace(li.text())
        m = re.search(r"(\d+)\s*vCore", t)
        if m and "cpu" not in out:
            out["cpu"] = m.group(1) + " vCPU"
        m = re.search(r"(\d+)\s*GB\s*RAM", t)
        if m and "ram" not in out:
            out["ram"] = m.group(1) + " GB"
        m = re.search(r"(\d+(?:\.\d+)?\s*(?:GB|TB))\s*SSD", t)
        if m and "storage" not in out:
            out["storage"] = m.group(1)
    return out


_NETCUP_SKIP = ("12 months contract", "contract period", "incl.", "VAT", "Order now", "monthly")


def parse_netcup(html: str, source_url: str):
    """netcup vServer (VPS)：每个卡片里第一个 € 数字是当期月价，第二个是划线原价，不算。"""
    root = parse(html)
    grids = [n for n in root.find_all("div") if "product-group-card-grid" in (n.attrs.get("class") or "")]
    plans, notes = [], []
    if not grids:
        return plans, ["netcup: 页面上找不到 product-group-card-grid，页面结构可能变了"]
    grid = grids[0]
    cards = [c for c in grid.children if isinstance(c, Node)]
    for card in cards:
        h3 = card.first("h3")
        model = h3.text() if h3 else ""
        if not model or len(model) > 40:
            continue
        t = card.text()
        m = re.search(r"([€$£])\s*(\d+[.,]\d{2})", t)
        if not m:
            notes.append(f"netcup: {model} 没有读到价格，丢弃")
            continue
        plan = {"model": model, "price": float(m.group(2).replace(",", ".")),
                "currency": _infer_currency(m.group(1)), "price_unit": "month",
                "source_url": source_url}
        if "contract period" in t:
            cm = re.search(r"(\d+)\s*months? contract period", t)
            if cm:
                plan["contract_months"] = int(cm.group(1))
        if "VAT" in t:
            vm = re.search(r"incl\.?\s*(\d+(?:\.\d+)?)\s*%?\s*VAT", t)
            plan["vat_note"] = f"incl. {vm.group(1)}% VAT" if vm else "incl. VAT"
        plan.update(_netcup_specs(card))
        # 购买链接：卡片里指向本套餐的订购页（/en/server/vps/vps-...）
        href = None
        for a in card.find_all("a"):
            h = a.attrs.get("href", "")
            if "/server/vps/" in h and "g1" in h:
                href = _abs(h, source_url)
                break
        plan["offer_url"] = href or source_url
        plans.append(plan)
    return plans, notes


# ---------------------------------------------------------------- ovh

def parse_ovh(html: str, source_url: str):
    """OVHcloud VPS 卡片：div.ods_product_card，标题在 .product-card__title。"""
    root = parse(html)
    plans, notes = [], []
    for card in root.find_all("div", cls="ods_product_card"):
        title = card.first("div", cls="product-card__title")
        model = title.text() if title else ""
        if not model or len(model) > 40:
            continue
        t = card.text()
        m = re.search(r"([€$£])\s*(\d+[.,]\d{2})\s*/month", t)
        if not m:
            notes.append(f"ovh: {model} 没有读到月价，丢弃")
            continue
        plan = {"model": model, "price": float(m.group(2).replace(",", ".")),
                "currency": _infer_currency(m.group(1)), "price_unit": "month",
                "source_url": source_url}
        if "tax-excluded" in (card.attrs.get("class") or "") or "From" in t:
            plan["price_note"] = "from / month"
        # 规格在 p.ods-spec 里：形如 "2 vCores" / "4 GB RAM" / "40 GB SSD NVMe"
        for spec in card.find_all("p", cls="ods-spec"):
            st = _despace(spec.text())
            cm = re.search(r"(\d+)\s*vCores?", st)
            rm = re.search(r"(\d+)\s*GB\s*RAM", st)
            sm_ = re.search(r"(\d+)\s*GB\s*SSD(?:\s*NVMe)?", st)
            if cm and "cpu" not in plan: plan["cpu"] = cm.group(1) + " vCPU"
            if rm and "ram" not in plan: plan["ram"] = rm.group(1) + " GB"
            if sm_ and "storage" not in plan: plan["storage"] = sm_.group(0)
        for a in card.find_all("a"):
            h = a.attrs.get("href", "")
            if "configurator" in h:
                plan["offer_url"] = _abs(h, source_url)
                break
        plan.setdefault("offer_url", source_url)
        plans.append(plan)
    return plans, notes


# ---------------------------------------------------------------- ionos

_IONOS_PLAN = re.compile(r"(VPS\s+[A-Za-z0-9]+(?:\+)?)\s+Only\b")


def parse_ionos(html: str, source_url: str):
    """IONOS VPS 卡片：div.keen-slider__slide，文本形如 'VPS S+ Only$6/monthCancel anytime ...'。
    （'Bestseller VPS L+ Only$25/month' 这类促销角标也要能认，所以前缀不锚在行首。）

    “Add to cart”在页面里共用一个配置器链接，不写进 offer_url（那会让人误以为是单个套餐页），
    offer_url 用来源页锚点。
    """
    root = parse(html)
    plans, notes = [], []
    seen = set()
    for slide in root.find_all("div", cls="keen-slider__slide"):
        t = slide.text()
        m = _IONOS_PLAN.search(t)
        if not m:
            notes.append("ionos: 跳过非套餐卡（推广 / 客户评价）")
            continue
        model = m.group(1)
        pm = re.search(r"([€$£])\s*(\d+(?:[.,]\d{2})?)\s*/\s*month", t)
        if not pm:
            notes.append(f"ionos: {model} 没有读到月价，丢弃")
            continue
        if model in seen:
            continue
        seen.add(model)
        plan = {"model": model, "price": float(pm.group(2).replace(",", ".")),
                "currency": _infer_currency(pm.group(1)), "price_unit": "month",
                "source_url": source_url, "offer_url": source_url + "#" + re.sub(r"[^a-z0-9]+", "-", model.lower()).strip("-")}
        plan.update(_specs(t.replace(model, "", 1)))
        plans.append(plan)
    if not plans:
        notes.append("ionos: 页面里没有找到 VPS 套餐卡（价格可能改成 JS 渲染了）")
    return plans, notes


# ---------------------------------------------------------------- accuweb（官方 JSON-LD）

def parse_accuweb_ld(html: str, source_url: str):
    """AccuWeb Hosting：读官网自己发布的 schema.org Product.offers（服务端渲染的 ld+json）。"""
    plans, notes = [], []

    def walk(o):
        if isinstance(o, dict):
            if o.get("@type") == "Offer" and o.get("price") is not None:
                yield o
            for v in o.values():
                yield from walk(v)
        elif isinstance(o, list):
            for v in o:
                yield from walk(v)

    found = False
    for block in json_ld_blocks(html):
        try:
            data = json.loads(block.strip())
        except Exception as e:  # noqa: BLE001
            notes.append(f"accuweb: 有 ld+json 块解析失败: {str(e)[:60]}")
            continue
        if "Offer" in block:
            found = True
        for o in walk(data):
            model = (o.get("name") or "").strip()
            if not model or len(model) > 40:
                continue
            price = _num(str(o.get("price")))
            if price is None:
                notes.append(f"accuweb: {model} 的 Offer 没有 price，按规则不写 price")
                continue
            plan = {"model": model, "price": price,
                    "currency": (o.get("priceCurrency") or "USD").upper(),
                    "price_unit": "month", "source_url": source_url,
                    "offer_url": o.get("url") or source_url}
            if o.get("priceValidUntil"):
                plan["valid_until"] = o["priceValidUntil"]
            if isinstance(o.get("availability"), str):
                plan["availability"] = o["availability"].rsplit("/", 1)[-1]
            plans.append(plan)
    if not found:
        notes.append("accuweb: 页面里没有 Offer 结构化数据（价格可能改成 JS 渲染了）")
    return plans, notes


# ---------------------------------------------------------------- knownhost

def parse_knownhost(html: str, source_url: str):
    """KnownHost 管理型 VPS：div.kh_card（先按 class 找，再按 'Starting At $xx/mo' 文案兜底）。"""
    root = parse(html)
    cards = [n for n in root.iter() if n.has_class("kh_card") and "Starting At" in n.text()]
    if not cards:
        cards = [n for n in root.iter() if n.tag == "div" and re.search(r"Starting At \$[\d.,]+/mo", n.text()) and len(n.text()) < 700]
    plans, notes = [], []
    seen = set()
    for card in cards:
        t = re.sub(r"\s+", " ", card.itext(skip=("script", "style", "noscript", "svg", "template"))).strip()
        m = re.search(r"Starting At\s*([$€£])\s*(\d+[.,]\d{2})\s*/\s*(mo|month)", t)
        if not m:
            continue
        head = re.split(r"Starting At", t, maxsplit=1)[0]
        # 取卡片标题：第一个非空、非 "recommended" 的短词串
        title = card.find_all("h1") + card.find_all("h2") + card.find_all("h3") + card.find_all("h4")
        model = title[0].text() if title else ""
        if not model:
            parts = [p.strip() for p in re.findall(r"[A-Z][A-Za-z]+(?:\s+VPS(?:\s+Server)?)", head)]
            model = parts[-1] if parts else ""
        if not model or len(model) > 40 or model in seen:
            continue
        seen.add(model)
        plan = {"model": model, "price": float(m.group(2).replace(",", ".")),
                "currency": _infer_currency(m.group(1)), "price_unit": "month",
                "source_url": source_url, "price_note": "starting at"}
        after = _despace(t.split("/mo", 1)[1] if "/mo" in t else "")
        rm = re.search(r"(\d+)\s*GB\s+Guaranteed\s+RAM", after) or re.search(r"(\d+)\s*GB\s+RAM", after)
        cm = re.search(r"(\d+)\s*Core", after)
        sm_ = re.search(r"(\d+)\s*GB\s*(?:NVMe|SSD)", after)
        if rm: plan["ram"] = rm.group(1) + " GB"
        if cm: plan["cpu"] = cm.group(1) + " vCPU"
        if sm_: plan["storage"] = sm_.group(1) + " GB"
        for a in card.find_all("a"):
            h = a.attrs.get("href", "")
            if "order" in h.lower() or "my.knownhost.com" in h:
                plan["offer_url"] = _abs(h, source_url)
                break
        plan.setdefault("offer_url", source_url)
        plans.append(plan)
    if not plans:
        notes.append("knownhost: 没有找到带起售价的套餐卡（价格可能改成 JS 渲染了）")
    return plans, notes


# ---------------------------------------------------------------- cloudzy

def parse_cloudzy(html: str, source_url: str):
    """Cloudzy 价格表：当前价在 td > div > div第一行（au-pp），划线原价在第二行（au-pp-was），只取第一行。"""
    root = parse(html)
    plans, notes = [], []
    for tb in root.find_all("table"):
        rows = tb.find_all("tr")
        if not rows:
            continue
        headers = [c.text() for c in rows[0].children if isinstance(c, Node)]
        if "Memory" not in headers or "Price" not in headers:
            continue
        idx = {h: i for i, h in enumerate(headers)}
        for r in rows[1:]:
            tds = [c for c in r.children if isinstance(c, Node)]
            if len(tds) < len(headers):
                continue
            mem = tds[idx["Memory"]].text()
            cpu = tds[idx["vCPU"]].text() if "vCPU" in idx else ""
            stor = tds[idx["Storage"]].text() if "Storage" in idx else ""
            price_td = tds[idx["Price"]]
            # 当前价：优先取带 au-pp 的 span（不是 au-pp-was），没有就取 td 文本里的第一个金额
            cur_span = None
            for sp in price_td.find_all("span"):
                cl = sp.attrs.get("class") or ""
                if "au-pp" in cl.split() and "au-pp-was" not in cl.split():
                    cur_span = sp
                    break
            cur_text = cur_span.text() if cur_span else price_td.text()
            pm = re.search(r"([$€£])\s*(\d+(?:[.,]\d{2})?)", cur_text)
            if not pm:
                continue
            model = f"{mem.split()[0]} {mem.split()[1] if len(mem.split())>1 else ''} / {cpu} / {stor}".strip()
            model = re.sub(r"\s+", " ", model)[:40]
            plan = {"model": model, "price": float(pm.group(2).replace(",", ".")),
                    "currency": _infer_currency(pm.group(1)), "price_unit": "month",
                    "source_url": source_url,
                    "offer_url": source_url + "#vps",
                    "ram": mem, "cpu": cpu, "storage": stor}
            plans.append(plan)
        if plans:
            break
    if not plans:
        notes.append("cloudzy: 没有找到 Memory/Price 表头的价格表（价格可能改成 JS 渲染了）")
    return plans, notes


# ---------------------------------------------------------------- lunanode

def parse_lunanode(html: str, source_url: str):
    """LunaNode 价格页：div.package，名称在 .name，月价在 .pricing > .big（数字在 .big，币种在 sup），
    规格在 li（直接文字是标签如 'RAM'，<strong> 里是值如 '2 GB'）。"""
    root = parse(html)
    plans, notes = [], []
    for pkg in root.find_all("div", cls="package"):
        name_n = pkg.first("div", cls="name")
        pricing = pkg.first("div", cls="pricing")
        big = pricing.first("div", cls="big") if pricing else None
        if not name_n or not big:
            continue
        model = name_n.text()
        if not model or len(model) > 24:
            continue
        pm = re.search(r"(\d+(?:\.\d+)?)", big.text())
        if not pm:
            notes.append(f"lunanode: {model} 没有读到月价，丢弃")
            continue
        cur = big.attrs.get("data-currency") or ""
        if not cur:
            cur = "USD" if "$" in big.text() else ("EUR" if "€" in big.text() else "USD")
        plan = {"model": model, "price": float(pm.group(1)), "currency": cur,
                "price_unit": "month", "source_url": source_url}
        for li in pkg.find_all("li"):
            label = (li.own_text() or "").upper()
            strong = li.first("strong")
            val = strong.text() if strong else ""
            if not val:
                continue
            if "RAM" in label and "ram" not in plan:
                plan["ram"] = val if "GB" in val.upper() else val + " GB"
            elif "CORE" in label and "cpu" not in plan:
                plan["cpu"] = f"{val} vCPU"
            elif "STORAGE" in label and "storage" not in plan:
                plan["storage"] = val
        for a in pkg.find_all("a"):
            if a.attrs.get("href") and "hidden" not in (a.attrs.get("class") or ""):
                plan["offer_url"] = _abs(a.attrs["href"], source_url)
                break
        plan.setdefault("offer_url", source_url)
        plans.append(plan)
    if not plans:
        notes.append("lunanode: 没有找到 div.package 套餐块（价格可能改成 JS 渲染了）")
    return plans, notes


# ---------------------------------------------------------------- hostwinds

def parse_hostwinds(html: str, source_url: str):
    """Hostwinds Linux VPS 价格表：当前价是“Price”单元格里排在后面的那个数，划线原价是第一个，不算。"""
    root = parse(html)
    plans, notes = [], []
    for tb in root.find_all("table"):
        rows = tb.find_all("tr")
        if not rows:
            continue
        headers = [c.text() for c in rows[0].children if isinstance(c, Node)]
        if not {"CPU", "RAM", "Price"} <= set(headers):
            continue
        idx = {h: i for i, h in enumerate(headers)}
        for r in rows[1:]:
            tds = [c for c in r.children if isinstance(c, Node)]
            if len(tds) < len(headers):
                continue
            cpu = tds[idx["CPU"]].text()
            ram = tds[idx["RAM"]].text()
            stor = tds[idx["Storage"]].text() if "Storage" in idx else ""
            price_cell = tds[idx["Price"]]
            # 价格单元格里：第一个 $ 是原价，第二个（或“Order”后面的）是现价
            order_td = tds[-1]
            pm = re.search(r"([$€£])\s*(\d+[.,]\d{2})\s*/\s*mo", order_td.text())
            if not pm:
                pm = re.search(r"([$€£])\s*(\d+[.,]\d{2})\s*/\s*mo", price_cell.text())
            if not pm:
                continue
            c = re.sub(r"^CPU", "", cpu)
            r_ = re.sub(r"^RAM", "", ram)
            s_ = re.sub(r"^Storage", "", stor)
            model = f"{c} CPU / {r_} RAM / {s_}".strip(" /")
            plan = {"model": model[:40], "price": float(pm.group(2).replace(",", ".")),
                    "currency": _infer_currency(pm.group(1)), "price_unit": "month",
                    "source_url": source_url, "ram": r_, "cpu": c, "storage": s_}
            for a in r.find_all("a"):
                if a.attrs.get("href"):
                    plan["offer_url"] = _abs(a.attrs["href"], source_url)
                    break
            plan.setdefault("offer_url", source_url)
            plans.append(plan)
        if plans:
            break
    if not plans:
        notes.append("hostwinds: 没有找到带 CPU/RAM/Price 表头的价格表（价格可能改成 JS 渲染了）")
    return plans, notes


PARSERS = {
    "hetzner": parse_hetzner,
    "netcup": parse_netcup,
    "ovh": parse_ovh,
    "ionos": parse_ionos,
    "accuweb-ld": parse_accuweb_ld,
    "knownhost": parse_knownhost,
    "cloudzy": parse_cloudzy,
    "lunanode": parse_lunanode,
    "hostwinds": parse_hostwinds,
}


def get_parser(name: str):
    if name not in PARSERS:
        raise KeyError(f"site.ilang 里写了未知的解析器 parse:{name}；可用: {', '.join(sorted(PARSERS))}")
    return PARSERS[name]
