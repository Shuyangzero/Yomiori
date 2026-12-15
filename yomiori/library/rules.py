"""自动加标签的规则，像 Zotero 的条件检索：几条“字段 · 条件 · 值”，满足全部（或任一）就给论文加上这些标签。

规则存在偏好 prefs.json 的 library.rules 里，用户在文献库侧栏“标签”标题上的齿轮里编辑。
论文入库、抽完元数据后各跑一次；规则编辑器里也可以对已有论文跑一遍。只加标签，不删。

一条规则：{"id", "name", "enabled", "match": "all" | "any",
           "conditions": [{"field", "op", "value"}], "labels": [...]}
"""
from __future__ import annotations

import logging
import re

from ..app import prefs

log = logging.getLogger(__name__)

FIELDS = {"title", "authors", "venue", "year", "doi", "abstract", "kind", "source", "category", "label"}
OPS = {"contains", "not_contains", "is", "is_not", "empty", "not_empty", "gte", "lte", "regex"}
KINDS = ("journal", "conference", "preprint", "book")  # 文献类型：从检索记录（OpenAlex / Crossref）认出来的
SOURCES = ("search", "daily", "doi", "capture", "import")  # 怎么进的库

JOURNAL_TYPES = {"article", "journal-article", "review"}
BOOK_TYPES = {"book", "book-chapter", "monograph", "edited-book", "reference-entry"}


def kind(rec: dict) -> str:
    """检索记录 → 文献类型。认不出来就空着，规则里“类型 是 …”不会命中。"""
    t, vt = rec.get("type") or "", rec.get("venue_type") or ""
    if rec.get("venue") == "arXiv" or t in ("preprint", "posted-content") or vt == "repository":
        return "preprint"
    if t == "proceedings-article" or vt == "conference":
        return "conference"
    if t in BOOK_TYPES or vt == "book-series":
        return "book"
    if t in JOURNAL_TYPES and rec.get("doi"):
        return "journal"
    return ""


def load() -> list[dict]:
    rules = (prefs.load().get("library") or {}).get("rules")
    return [r for r in rules if isinstance(r, dict)] if isinstance(rules, list) else []


def _text(v) -> str:
    if isinstance(v, (list, tuple)):
        return "\n".join(str(x) for x in v)
    return "" if v is None else str(v)


def view(summary: dict, item: dict) -> dict:
    """论文 → 规则看的字段（题录以用户改过的为准）。"""
    year = summary.get("year") or ""
    m = re.search(r"\d{4}", str(year))
    found = item.get("found_by") or ""
    found = "daily" if found.startswith("topic") else found
    return {
        "title": " ".join(x for x in (summary.get("title_en"), summary.get("title_zh"), summary.get("display_title")) if x),
        "authors": _text(summary.get("authors")), "venue": summary.get("venue") or "",
        "year": int(m.group()) if m else None, "doi": summary.get("doi") or "",
        "abstract": summary.get("abstract") or "",
        "kind": item.get("work_type") or ("preprint" if summary.get("arxiv") and not summary.get("doi") else ""),
        "source": found if found in SOURCES else "import",
        "category": _text(item.get("tags")), "label": _text(item.get("labels")),
    }


def _hit(c: dict, v: dict) -> bool:
    field, op, want = c.get("field"), c.get("op"), str(c.get("value") or "").strip()
    if field not in FIELDS or op not in OPS:
        return False
    have = v.get(field)
    if field == "year":
        if op in ("empty", "not_empty"):
            return (have is None) == (op == "empty")
        try:
            n = int(want)
        except ValueError:
            return False
        if have is None:
            return op in ("is_not",)
        return {"is": have == n, "is_not": have != n, "gte": have >= n, "lte": have <= n}.get(op, False)
    have = _text(have)
    if op == "empty":
        return not have.strip()
    if op == "not_empty":
        return bool(have.strip())
    if field in ("kind", "source"):  # 选项字段：整词比较
        return (have == want) == (op in ("is", "contains"))
    if field in ("category", "label") and op in ("is", "is_not"):  # 多值：有一个对上就算“是”
        hit = want.lower() in [x.lower() for x in have.split("\n")]
        return hit == (op == "is")
    h, w = have.lower(), want.lower()
    if op == "contains":
        return bool(w) and w in h
    if op == "not_contains":
        return not w or w not in h
    if op == "is":
        return h.strip() == w
    if op == "is_not":
        return h.strip() != w
    if op == "regex":
        try:
            return bool(re.search(want, have, re.I))
        except re.error:
            return False
    return False


def matches(rule: dict, v: dict) -> bool:
    conds = [c for c in rule.get("conditions") or [] if isinstance(c, dict)]
    if not rule.get("enabled", True) or not conds:
        return False
    hits = (_hit(c, v) for c in conds)
    return any(hits) if rule.get("match") == "any" else all(hits)


def labels_for(v: dict, rules: list[dict] | None = None) -> list[str]:
    out = []
    for r in load() if rules is None else rules:
        if matches(r, v):
            out += [str(x).strip()[:40] for x in r.get("labels") or [] if str(x).strip()]
    return list(dict.fromkeys(out))


def apply(lib, ws, rules: list[dict] | None = None) -> bool:
    """给一篇论文跑规则，加上命中的标签。返回是否加了新标签。"""
    try:
        rules = load() if rules is None else rules
    except Exception:  # noqa: BLE001  规则读不出来就跳过，入库照常完成
        log.warning("自动标签：读不出规则", exc_info=True)
        return False
    if not rules:
        return False
    try:
        item = ws.load("item") or {}
        want = labels_for(view(lib.summary(ws), item), rules)
    except Exception:  # noqa: BLE001  一篇读不出来不影响入库
        log.warning("自动标签：读不出 %s", ws.id, exc_info=True)
        return False
    if not want or set(want) <= set(item.get("labels") or []):
        return False
    changed = []

    def add(it):
        old = it.get("labels") or []
        it["labels"] = list(dict.fromkeys([*old, *want]))[:50]
        changed.append(it["labels"] != old)
        return it

    ws.update("item", add)
    return bool(changed and changed[0])


def apply_all(lib) -> int:
    rules = load()
    return sum(apply(lib, ws, rules) for ws in lib.all()) if rules else 0
