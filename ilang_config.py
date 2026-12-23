# -*- coding: utf-8 -*-
# I-LANG-DECL BEGIN
# ILANG
# TYPE module
# PROJECT vps-deals-promo-radar
# ROLE ilang_config
# BOUNDARY:never:编优惠 编价格 编佣金；把站点规则写死在代码里 只从 .ilang/site.ilang 读|scope:permanent
# I-LANG-DECL END
"""
ilang_config.py — 解析 .ilang/site.ilang（纯文本 I-Lang 配置，不是可执行代码）。

这是站点规则的唯一读取入口：scraper.py 和 build.py 都只通过这里拿配置。
本文件只做「读文本 + 结构化」，不联网、不写文件，也不内置任何厂商清单。
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG = ROOT / ".ilang" / "site.ilang"

_BLOCK_RE = re.compile(r"::([A-Z_]+)\{([^{}]*)\}")
_STATE_RE = re.compile(r"::STATE\{@([A-Z_]+),\s*(.*?)\}", re.S)
_MODULE_RE = re.compile(r"::MODULE\{([A-Z_]+)(?:\|[^{}]*)?\}\s*\n(.*?)(?=\n::|\Z)", re.S)
_RULE_RE = re.compile(r"::(RULE|BOUNDARY)\{([^{}]*)\}")
_SPLIT_TOP = re.compile(r"\s*\|\s*")


class ConfigError(ValueError):
    """site.ilang 写错时抛出，信息里带行号方便改。"""


def _split_fields(body: str) -> list[str]:
    """按 | 切字段，尊重双引号（引号内允许出现 |）。"""
    out, buf, in_quote = [], [], False
    i = 0
    while i < len(body):
        ch = body[i]
        if ch == '"':
            in_quote = not in_quote
            buf.append(ch)
        elif ch == "|" and not in_quote:
            out.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
        i += 1
    out.append("".join(buf).strip())
    return out


def _unquote(v: str) -> str:
    v = v.strip()
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        return v[1:-1]
    return v


def _parse_kv(body: str) -> dict:
    """STATE 里的字段用逗号分隔（值里可能有冒号，所以以逗号切，不按 | 切）。"""
    d = {}
    for part in body.split(","):
        part = part.strip()
        if not part:
            continue
        if ":" not in part:
            raise ConfigError(f"STATE 字段缺少冒号: {part!r}")
        k, v = part.split(":", 1)
        d[k.strip()] = _unquote(v)
    return d


class Provider(dict):
    """一家厂商 = site.ilang 里 ::MODULE{PROVIDERS} 的一行。"""
    @property
    def name(self): return self["name"]
    @property
    def homepage(self): return self["homepage"]
    @property
    def sources(self): return self["sources"]
    @property
    def parse(self): return self["parse"]
    @property
    def affiliate(self): return self.get("affiliate", "")


class SiteConfig:
    def __init__(self, path=None):
        self.path = Path(path) if path else DEFAULT_CONFIG
        if not self.path.exists():
            raise ConfigError(f"找不到站点规则文件: {self.path}")
        self.text = self.path.read_text(encoding="utf-8")
        self.site: dict = {}
        self.build: dict = {}
        self.runtime: dict = {}
        self.providers: list[Provider] = []
        self.fields: list[str] = []
        self.rules: list[str] = []
        self.boundaries: list[str] = []
        self._parse()

    # ---------- 解析 ----------
    def _parse(self):
        lines = self.text.splitlines()
        if not lines or lines[0].strip() != "ILANG":
            raise ConfigError("site.ilang 第一行必须是 ILANG 抬头")
        for m in _STATE_RE.finditer(self.text):
            section, body = m.group(1), m.group(2)
            kv = _parse_kv(body)
            if section == "SITE":
                self.site.update(kv)
            elif section == "BUILD":
                self.build.update(kv)
            elif section == "RUNTIME":
                self.runtime.update(kv)

        # 模块
        for m in _MODULE_RE.finditer(self.text):
            name, body = m.group(1), m.group(2)
            if name == "PROVIDERS":
                for ln in body.splitlines():
                    ln = ln.strip()
                    if not ln or ln.startswith("::") or ln.startswith("["):
                        continue
                    self.providers.append(self._parse_provider(ln))
            elif name == "FIELDS":
                for ln in body.splitlines():
                    ln = ln.strip()
                    if not ln or ln.startswith("::"):
                        continue
                    self.fields.extend(t for t in ln.split() if t)
        for m in _RULE_RE.finditer(self.text):
            kind, body = m.group(1), m.group(2)
            self.rules.append(f"::{kind}{{{body}}}")
            if kind == "BOUNDARY":
                self.boundaries.append(body)

        # 渲染规则：::RULE{render:key=value} 会被 build.py 当可调参数读取
        self.render = {}
        for m in re.finditer(r"::RULE\{render:([a-z_]+)=([^}|]+)\}", self.text):
            self.render[m.group(1).strip()] = m.group(2).strip()

        # 校验必填
        for key in ("brand", "niche"):
            if not self.site.get(key):
                raise ConfigError(f"@SITE 缺少必填字段: {key}")
        if not self.providers:
            raise ConfigError("PROVIDERS 模块为空：至少需要一家厂商")
        seen = set()
        for p in self.providers:
            if p.name.lower() in seen:
                raise ConfigError(f"厂商名重复: {p.name}")
            seen.add(p.name.lower())
            if not p.sources:
                raise ConfigError(f"厂商 {p.name} 没有优惠页入口")

    def _parse_provider(self, ln: str) -> Provider:
        fields = _split_fields(ln)
        if len(fields) < 3:
            raise ConfigError(f"PROVIDERS 行格式错误（至少 名称|官网|优惠页）: {ln!r}")
        name, homepage = fields[0], fields[1]
        sources, parse, affiliate = [], "", ""
        for f in fields[2:]:
            if f.startswith("parse:"):
                parse = f.split(":", 1)[1].strip()
            elif f.startswith("affiliate:"):
                affiliate = f.split(":", 1)[1].strip()
            elif f.startswith("http://") or f.startswith("https://"):
                sources.append(f)
        if not sources:
            raise ConfigError(f"厂商 {name} 没有 http(s) 优惠页入口")
        if not parse:
            raise ConfigError(f"厂商 {name} 缺少 parse: 解析器名（例如 parse:hetzner）")
        return Provider(name=name, homepage=homepage, sources=sources, parse=parse, affiliate=affiliate)

    # ---------- 派生值 ----------
    @property
    def brand(self): return self.site["brand"]
    @property
    def niche(self): return self.site["niche"]
    @property
    def base_url(self): return (self.site.get("base_url") or "").rstrip("/")
    @property
    def domain(self): return self.site.get("domain") or self.base_url.replace("https://", "").replace("http://", "")
    @property
    def locale(self): return self.site.get("locale") or "en-US"
    @property
    def language(self): return self.site.get("language") or self.locale.split("-")[0]
    @property
    def currency(self): return self.site.get("currency") or "USD"
    @property
    def timezone(self): return self.site.get("timezone") or "UTC"
    @property
    def output_dir(self): return ROOT / (self.build.get("output_dir") or "site")
    @property
    def offers_data(self): return ROOT / (self.build.get("offers_data") or "data/offers.json")
    @property
    def raw_cache(self): return ROOT / (self.build.get("raw_cache") or "data/raw")
    @property
    def templates_dir(self): return ROOT / (self.build.get("templates_dir") or "templates")
    @property
    def user_agent(self): return self.runtime.get("user_agent") or f"{self.brand}-promo-radar/1.0"
    @property
    def update_hours(self) -> int:
        f = (self.build.get("frequency") or "6h").lower()
        m = re.search(r"(\d+)", f)
        return max(1, int(m.group(1))) if m else 6

    def set_field(self, key: str, value: str, section: str = "SITE"):
        """把 @SITE 里某个字段改写成新值（用于部署后回写真实 base_url / domain）。

        写入时给值加双引号，因为 URL 里可能有冒号、逗号；读的一侧会自动去引号。
        """
        quoted = '"' + value.replace('"', "") + '"'
        pattern = re.compile(r"(::STATE\{@" + re.escape(section) + r",)([^\n]*?)(\})")

        def repl(m):
            body = m.group(2)
            parts, buf, in_quote = [], [], False
            for ch in body:
                if ch == '"':
                    in_quote = not in_quote
                    buf.append(ch)
                elif ch == "," and not in_quote:
                    parts.append("".join(buf).strip())
                    buf = []
                else:
                    buf.append(ch)
            if buf:
                parts.append("".join(buf).strip())
            done = False
            out = []
            for part in parts:
                if part.startswith(key + ":"):
                    out.append(f"{key}:{quoted}")
                    done = True
                else:
                    out.append(part)
            if not done:
                out.append(f"{key}:{quoted}")
            return m.group(1) + ", ".join(out) + m.group(3)

        new_text, n = pattern.subn(repl, self.text, count=1)
        if n != 1:
            raise ConfigError(f"没有找到 ::STATE{{@{section}, ...}}")
        self.path.write_text(new_text, encoding="utf-8")
        self.text = new_text
        if section == "SITE":
            self.site[key] = value


def load_config(path=None) -> SiteConfig:
    return SiteConfig(path)


if __name__ == "__main__":
    import json
    import sys

    cfg = load_config(sys.argv[1] if len(sys.argv) > 1 else None)
    print(json.dumps({
        "site": cfg.site,
        "build": cfg.build,
        "fields": cfg.fields,
        "render": cfg.render,
        "rules": cfg.rules,
        "providers": [dict(p) for p in cfg.providers],
    }, ensure_ascii=False, indent=2))
