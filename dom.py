# -*- coding: utf-8 -*-
# I-LANG-DECL BEGIN
# ILANG
# TYPE module
# PROJECT vps-deals-promo-radar
# ROLE dom
# BOUNDARY:never:编造页面里没有的数据|scope:permanent
# I-LANG-DECL END
"""
dom.py — 极简 HTML DOM（只用标准库 html.parser）。

只做三件事：把 HTML 解析成节点树、按 tag/class 查节点、取节点上的可见文本。
不执行 JS，所以只负责「服务端渲染进 HTML 的价格」——拿不到就返回空，由上层丢条目。
"""
from __future__ import annotations

import re
from html.parser import HTMLParser

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
        "param", "source", "track", "wbr"}


class Node:
    __slots__ = ("tag", "attrs", "parent", "children")

    def __init__(self, tag, attrs, parent=None):
        self.tag = tag
        self.attrs = dict(attrs)
        self.parent = parent
        self.children = []

    # ---- 文本 ----
    def itext(self, skip=None):
        out = []
        for c in self.children:
            if isinstance(c, str):
                out.append(c)
            elif c.tag not in (skip or ("script", "style", "noscript", "svg", "template")):
                out.append(c.itext(skip))
        return "".join(out)

    def text(self, skip=None) -> str:
        """可见文本，空白折叠成单个空格。"""
        return re.sub(r"\s+", " ", self.itext(skip)).strip()

    def own_text(self) -> str:
        """只取直接挂在节点上的文字（用于 <td>CPU</td>1 CPU 这类拼接）。"""
        return re.sub(r"\s+", " ", "".join(c for c in self.children if isinstance(c, str))).strip()

    # ---- 查询 ----
    def find_all(self, tag=None, cls=None, attr=None):
        res = []
        for c in self.children:
            if isinstance(c, Node):
                ok = True
                if tag is not None:
                    ok = c.tag == tag or (isinstance(tag, tuple) and c.tag in tag)
                if ok and cls is not None:
                    classes = (c.attrs.get("class") or "").split()
                    ok = cls in classes if isinstance(cls, str) else any(cl in classes for cl in cls)
                if ok and attr is not None:
                    ok = attr in c.attrs
                if ok:
                    res.append(c)
                res.extend(c.find_all(tag, cls, attr))
        return res

    def first(self, tag=None, cls=None, attr=None):
        r = self.find_all(tag, cls, attr)
        return r[0] if r else None

    def has_class(self, cls: str) -> bool:
        return cls in (self.attrs.get("class") or "").split()

    def iter(self):
        for c in self.children:
            if isinstance(c, Node):
                yield c
                yield from c.iter()


class _Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root", {})
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        n = Node(tag, attrs, self.cur)
        self.cur.children.append(n)
        if tag not in VOID:
            self.cur = n

    def handle_startendtag(self, tag, attrs):
        n = Node(tag, attrs, self.cur)
        self.cur.children.append(n)

    def handle_endtag(self, tag):
        n = self.cur
        while n is not self.root and n.tag != tag:
            n = n.parent
        if n is not self.root:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.children.append(data)


def parse(html_text: str) -> Node:
    p = _Parser()
    p.feed(html_text)
    p.close()
    return p.root


def json_ld_blocks(html_text: str) -> list[str]:
    """取出页面里所有 <script type="application/ld+json"> 的原文。"""
    return re.findall(r'(?is)<script[^>]*application/ld\+json[^>]*>(.*?)</script>', html_text)


def looks_like_html(text: str) -> bool:
    head = text[:2000].lower()
    return "<html" in head or "<!doctype html" in head
