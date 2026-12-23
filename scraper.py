# -*- coding: utf-8 -*-
# I-LANG-DECL BEGIN
# ILANG
# TYPE module
# PROJECT vps-deals-promo-radar
# ROLE scraper
# BOUNDARY:never:编造优惠 价格 有效期；编造佣金；绕过 robots.txt 或反爬；抓登录后的内容|scope:permanent
# I-LANG-DECL END
"""
scraper.py — 抓 .ilang/site.ilang 里列出的厂商公开优惠页，解析成 data/offers.json。

流程（全确定性，零推理、零 API 密钥）：
  1. load_config() 读 .ilang/site.ilang 拿 @SITE / PROVIDERS / @BUILD —— 厂商清单不写死在代码里
  2. 每个来源页：先查 robots.txt（urllib.robotparser），被禁就跳过并记原因
  3. 抓 HTML（单次尝试，失败不重试，不伪装浏览器），按 providers 行的 parse: 选解析器
  4. 规整、去重（厂商+方案名+币种 一个方案一条），按 @SITE.currency 换算参考价
  5. 合并旧数据：上次有、这次没抓到的条目保留但标 stale（不当新条目展示），价格变了记 price_history
  6. 写 data/offers.json（覆盖）和 data/raw/<厂商>.html（原始页缓存，可溯源）

用法：python scraper.py [--config .ilang/site.ilang] [--no-raw]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from datetime import datetime, timezone
from pathlib import Path

from ilang_config import ROOT, load_config
from parsers import get_parser

# 汇率只用于“换算参考价”展示，不是优惠数据本身；可在 .ilang/site.ilang 里用
# ::RULE{render:fx_<CUR>=<对 USD 的汇率>} 覆盖。缺失的币种不换算（页面就不显示换算价）。
DEFAULT_FX = {"USD": 1.0}

ROBOTS_TOKEN = "vps-deals-bot"

# 仅用于显示的大小写（不是厂商清单；清单以 site.ilang 的 PROVIDERS 为准）
DISPLAY_NAMES = {"accuwebhosting": "AccuWeb Hosting", "knownhost": "KnownHost", "ovhcloud": "OVHcloud",
                 "hetzner": "Hetzner", "netcup": "netcup", "ionos": "IONOS", "cloudzy": "Cloudzy",
                 "lunanode": "LunaNode", "hostwinds": "Hostwinds"}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _slug(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s or "x"


def load_fx(cfg) -> dict:
    fx = dict(DEFAULT_FX)
    for k, v in getattr(cfg, "render", {}).items():
        if k.startswith("fx_"):
            try:
                fx[k[3:].upper()] = float(v)
            except ValueError:
                pass
    return fx


class Fetcher:
    """礼貌的单次抓取器：遵守 robots.txt，不重试、不伪装、限速。"""

    def __init__(self, user_agent: str, min_interval: float = 1.0):
        self.ua = user_agent
        self.min_interval = min_interval
        self._last = {}
        self._robots = {}

    def _robots_for(self, url: str):
        p = urllib.parse.urlparse(url)
        origin = f"{p.scheme}://{p.netloc}"
        if origin in self._robots:
            return self._robots[origin]
        rp = urllib.robotparser.RobotFileParser()
        rp.set_url(origin + "/robots.txt")
        try:
            req = urllib.request.Request(origin + "/robots.txt", headers={"User-Agent": self.ua})
            with urllib.request.urlopen(req, timeout=15) as r:
                body = r.read(300000).decode("utf-8", "replace")
                ct = (r.headers.get("Content-Type") or "").lower()
            if "html" in ct or "<html" in body[:500].lower():
                # robots.txt 返回了一个网页（没有真正的规则文件）：按“无规则”处理
                rp.disallow_all = False
                rp.allow_all = True
            else:
                rp.parse(body.splitlines())
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                rp.allow_all = True
            else:
                # 403 等：拿不到规则，保守按不允许处理
                rp.disallow_all = True
        except Exception:  # noqa: BLE001
            rp.disallow_all = True
        self._robots[origin] = rp
        return rp

    def allowed(self, url: str) -> tuple[bool, str]:
        rp = self._robots_for(url)
        ok = rp.can_fetch(ROBOTS_TOKEN, url) or rp.can_fetch(self.ua, url)
        return ok, ""

    def get(self, url: str):
        """返回 (status, final_url, body_text) 或抛 RuntimeError。"""
        p = urllib.parse.urlparse(url)
        origin = f"{p.scheme}://{p.netloc}"
        wait = self.min_interval - (time.time() - self._last.get(origin, 0))
        if wait > 0:
            time.sleep(wait)
        self._last[origin] = time.time()
        req = urllib.request.Request(url, headers={
            "User-Agent": self.ua,
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
            "Accept-Language": "en-US,en;q=0.8",
        })
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read(4_000_000)
                return r.status, r.geturl(), raw.decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"HTTP {e.code}") from e


def _key(provider: str, model: str, currency: str, unit: str) -> str:
    return f"{provider}|{_slug(model)}|{currency.upper()}|{unit}"


def normalise(provider, raw: dict, fetched_at: str, source_url: str, fx: dict, default_currency: str) -> dict:
    """把解析器输出规整成站内统一的优惠记录；缺关键字段直接返回 None（丢条目）。"""
    model = re.sub(r"\s+", " ", (raw.get("model") or "")).strip()
    if not model or len(model) > 48:
        return None
    if raw.get("price") is None:
        return None  # 规则：抓不到 price 就不写 price，也不进结构化数据（这里直接不出条目）
    try:
        price = round(float(raw["price"]), 2)
    except (TypeError, ValueError):
        return None
    if price <= 0 or price > 100000:
        return None
    currency = (raw.get("currency") or default_currency).upper()
    unit = raw.get("price_unit") or "month"
    display = DISPLAY_NAMES.get(provider.name.lower(), provider.name)
    title = f"{display} {model}"
    rec = {
        "key": _key(provider.name, model, currency, unit),
        "provider": provider.name,
        "provider_title": display,
        "model": model,
        "title": title,
        "price": price,
        "currency": currency,
        "price_unit": unit,
        "offer_url": raw.get("offer_url") or source_url,
        "source_url": raw.get("source_url") or source_url,
        "fetched_at": fetched_at,
        "status": "active",
    }
    if raw.get("valid_until"):
        rec["valid_until"] = raw["valid_until"]
    if raw.get("available") is False:
        # 页面把该机型标为暂不可开（not available）：仍显示官方挂出价，但打上标签、降权排序
        rec["availability_note"] = "marked not available on the official page"
    if raw.get("availability"):
        rec["availability"] = raw["availability"]
    for k in ("ram", "cpu", "storage", "price_note", "vat_note", "contract_months"):
        if raw.get(k) not in (None, ""):
            rec[k] = raw[k]
    # 换算参考价（只在配置了汇率时才有；没有就不写）
    rate = fx.get(currency)
    if rate is not None:
        target = "USD"
        if currency != target:
            rec["price_usd"] = round(price * rate, 2)
            rec["fx_rate"] = rate
            rec["fx_note"] = "reference conversion, not the billed price"
    return rec


def scrape(cfg, save_raw: bool = True) -> dict:
    fetched_at = now_utc()
    fx = load_fx(cfg)
    fetcher = Fetcher(cfg.user_agent)
    providers_out = []
    all_offers = {}
    new_count = 0

    for p in cfg.providers:
        entry = {
            "name": p.name,
            "homepage": p.homepage,
            "parse": p.parse,
            "sources": list(p.sources),
            "fetched_at": fetched_at,
            "status": "ok",
            "notes": [],
            "offer_count": 0,
        }
        seen_in_provider = set()
        for src in p.sources:
            ok, _ = fetcher.allowed(src)
            if not ok:
                entry["notes"].append(f"robots.txt 不允许抓取 {src}，已跳过")
                entry["status"] = "robots-blocked"
                continue
            try:
                _, final_url, html = fetcher.get(src)
            except Exception as e:  # noqa: BLE001
                entry["notes"].append(f"抓取失败 {src}: {e}")
                entry["status"] = "fetch-failed" if entry["status"] == "ok" else entry["status"]
                continue
            if save_raw:
                raw_dir = cfg.raw_cache
                raw_dir.mkdir(parents=True, exist_ok=True)
                fname = _slug(p.name) + ("-" + hashlib.sha1(src.encode()).hexdigest()[:6] if len(p.sources) > 1 else "") + ".html"
                (raw_dir / fname).write_text(html, encoding="utf-8")
            try:
                parser = get_parser(p.parse)
            except KeyError as e:
                entry["notes"].append(str(e))
                entry["status"] = "config-error"
                break
            plans, notes = parser(html, final_url)
            entry["notes"].extend(notes[:20])
            for raw in plans:
                rec = normalise(p, raw, fetched_at, final_url, fx, cfg.currency)
                if not rec or rec["key"] in seen_in_provider:
                    continue
                seen_in_provider.add(rec["key"])
                if rec.get("valid_until") and rec["valid_until"] < fetched_at[:10]:
                    rec["status"] = "expired"
                all_offers[rec["key"]] = rec
        entry["offer_count"] = len(seen_in_provider)
        if entry["status"] == "ok" and entry["offer_count"] == 0:
            entry["status"] = "no-verified-price"
            entry["notes"].append("这条暂无可用价格：页面这次没有核实出任何服务端渲染的当期售价（没有用估算值填充）")
        providers_out.append(entry)

    # ---- 与旧数据合并 ----
    old = {}
    data_path = cfg.offers_data
    if data_path.exists():
        try:
            old_doc = json.loads(data_path.read_text(encoding="utf-8"))
            old = {o["key"]: o for o in old_doc.get("offers", []) if "key" in o}
        except Exception:  # noqa: BLE001
            old = {}

    merged = {}
    # 1) 本次抓到的
    for k, rec in all_offers.items():
        prev = old.get(k)
        if prev and prev.get("price") != rec["price"]:
            hist = prev.get("price_history") or []
            hist.append({"date": fetched_at, "price": rec["price"]})
            rec["price_history"] = hist[-12:]
            rec["price_changed_from"] = prev["price"]
        elif prev and prev.get("price_history"):
            rec["price_history"] = prev["price_history"]
        if prev and prev.get("first_seen") and prev.get("status") == "active":
            rec["first_seen"] = prev["first_seen"]
        else:
            rec["first_seen"] = fetched_at
        if not prev or prev.get("status") != "active":
            new_count += 1
        merged[k] = rec
    # 2) 旧数据里这次没抓到的：保留但标 stale，不当有效条目展示
    for k, prev in old.items():
        if k in merged:
            continue
        if prev.get("status") == "stale":
            continue  # 已经不在售的就不再带回
        stale = dict(prev)
        stale["status"] = "stale"
        stale["stale_since"] = fetched_at
        merged[k] = stale

    offers = sorted(merged.values(), key=lambda o: (o["status"] != "active", bool(o.get("availability_note")),
                                                     o.get("price_usd", 10**9), o["provider"], o["price"]))
    doc = {
        "schema": 1,
        "brand": cfg.brand,
        "niche": cfg.niche,
        "generated_at": fetched_at,
        "locale": cfg.locale,
        "currency": cfg.currency,
        "fx": fx,
        "counts": {
            "active": sum(1 for o in offers if o["status"] == "active"),
            "stale": sum(1 for o in offers if o["status"] == "stale"),
            "expired": sum(1 for o in offers if o["status"] == "expired"),
            "new_this_run": new_count,
            "providers": len(providers_out),
            "providers_with_offers": sum(1 for e in providers_out if e["offer_count"] > 0),
        },
        "providers": providers_out,
        "offers": offers,
    }
    data_path.parent.mkdir(parents=True, exist_ok=True)
    data_path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    return doc


def main(argv=None):
    ap = argparse.ArgumentParser(description="抓公开优惠页 -> data/offers.json")
    ap.add_argument("--config", default=None, help="site.ilang 路径（默认 .ilang/site.ilang）")
    ap.add_argument("--no-raw", action="store_true", help="不缓存原始页面 HTML")
    args = ap.parse_args(argv)
    cfg = load_config(args.config)
    doc = scrape(cfg, save_raw=not args.no_raw)
    c = doc["counts"]
    print(f"[scraper] {doc['generated_at']} active={c['active']} stale={c['stale']} expired={c['expired']} "
          f"providers_with_offers={c['providers_with_offers']}/{c['providers']}")
    for e in doc["providers"]:
        print(f"  - {e['name']:16} {e['status']:18} offers={e['offer_count']}  notes={len(e['notes'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
