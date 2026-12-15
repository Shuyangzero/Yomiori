"""论文自己印的关键词：从前两页抽出来的文字里找“Keywords / Index Terms / 关键词”一行，拆成几个词。

PDF 抽出来的文字很乱：标题和关键词之间可能隔空行，关键词可能一行一个，也可能被分号、逗号、“·”隔开、跨行断词。
认不出两个以上像样的词（比如正文里一句话恰好以“关键词”开头）就当没有，交给模型生成（chat/paper_keywords.py）。
"""
from __future__ import annotations

import re

MAX_LEN, MAX_PAPER = 60, 30
HEAD = re.compile(r"(?im)^[ \t]*(?:key[ \t]*words?|index[ \t]+terms|关[ \t]*键[ \t]*词|关键字)"  # i18n-ok
                  r"(?=[\s:：—–\-.]|$)[ \t]*[:：—–\-.]?[ \t]*")  # i18n-ok
STOP = re.compile(r"(?i)^(?:\d+(?:\.\d+)*\.?\s+|[IVX]+\.\s+)?(?:introduction|abstract|a\s*b\s*s\s*t\s*r\s*a\s*c\s*t|acm reference|"
                  r"ccs concepts|jel\b|msc\b|contents\b|引言|摘要|中图分类号|文献标识码|文章编号|收稿日期|基金项目|作者简介|"  # i18n-ok
                  r"doi\b|received\b|article history|article info|©)")
# 行尾断词留下的连字符（simula-tion、mech-anism）：后半截只是个词尾，接回去；auto-encoder 这种两边都是词的不动
BROKEN = re.compile(r"([a-z])-((?:a?tion|sion|ment|ness|ing|a?nism|ational|ality|ity|ive|able|ance|ence|ical|ally|ous|ure|ization)s?)\b")
WORDY = re.compile(r"[A-Za-z0-9一-鿿]")
SOFT = re.compile(r"([A-Za-z]+)\x02([a-z]+)")


def _soft_hyphen(m) -> str:
    """\x02 是排版断词留下的：两边都是整词（attention·based、Time·series）当连字符，否则是一个词被断开（Fi·nance）。"""
    left, right = m.group(1), m.group(2)
    return f"{left}-{right}" if len(left) >= 4 and len(right) >= 4 else left + right
FOOT = re.compile(r"(?i)^[∗*†‡§]|corresponding author|permission to make|copyright|@\w+\.")
TEMPLATE = {"ieeetran", "latex", "template", "article submission"}  # 期刊模板里没删掉的示例关键词
DELIM = re.compile(r"\s*(?:[;；,，·•|、]|\s[—–]\s)\s*")
CJK = re.compile(r"[一-鿿]")
JEL = re.compile(r"^[A-Z]\d{1,2}$")


def normalize(words, limit: int = MAX_PAPER) -> list[str]:
    """去掉首尾标点和多余空格、超长的、JEL 分类号；大小写不同算同一个，留第一次的写法。"""
    out: dict[str, str] = {}
    for w in words:
        w = " ".join(str(w).split()).strip(" .;,，；。:：")
        if w and len(w) <= MAX_LEN and not JEL.match(w):
            out.setdefault(w.lower(), w)
    return list(out.values())[:limit]


def _lines(text: str) -> list[str]:
    """标题后面属于关键词的那几行。抽出来的文字常常每行之间都隔一个空行，所以空行不算结束；
    碰到摘要、脚注（通讯作者、版权、邮箱）或者像正文的长句就停。"""
    out: list[str] = []
    for raw in text.splitlines():
        s = raw.strip()
        if not s:
            continue
        if (STOP.match(s) or len(out) >= 10 or FOOT.search(s) or not WORDY.search(s)
                or (not DELIM.search(s) and len(s.split()) >= 10)):
            break
        out.append(s)
    return out


def from_text(text: str) -> list[str]:
    text = SOFT.sub(_soft_hyphen, (text or "").replace("­", "")).replace("\x02", "")
    m = HEAD.search(text)
    if not m:
        return []
    lines = _lines(text[m.end():])
    if len(lines) == 1 and not DELIM.search(lines[0]) and CJK.search(lines[0]):
        words = lines[0].split()  # 中文关键词常用空格隔开
    else:
        # 换行一般就是分隔：一行一个，或者一行几个。只有上一行是“a, b, c”式的、又没以分隔符结尾时，
        # 才是同一个词被折行（“multivariate time / series forecasting”“Foundation / Models”），接回去。
        words = []
        prev_list, prev_open = False, False
        for s in lines:
            parts = [p for p in DELIM.split(s) if p]
            if words and parts and prev_list and prev_open:
                words[-1] = words[-1][:-1] + parts[0] if words[-1].endswith("-") else words[-1] + " " + parts[0]
                parts = parts[1:]
            words += parts
            prev_list, prev_open = bool(DELIM.search(s)), not DELIM.search(s[-1:] or ",")
    words = normalize([BROKEN.sub(r"\1\2", w) for w in words], 10)
    if len(words) < 2 or any(w.lower() in TEMPLATE for w in words):
        return []
    return words


def from_pages(ws) -> list[str]:
    pages = [ws.root / "extract" / f"page-{n:03d}.txt" for n in (1, 2)]
    text = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in pages if p.exists())
    return from_text(text)
