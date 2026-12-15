"""“问 AI”用哪些模型：设置里一张短名单（默认 Claude Opus 5.5、Claude Sonnet 5.5、GPT），可以增删改。

每一项：{"id", "name", "engine": "claude" | "codex" | "workbuddy" | "codebuddy" | "grok" | "agy" | "cursor" | "openai", "model", "preset"（API 服务商）, "base_url"（自定义地址时）,
         "api"（chat | responses，不填跟服务商默认）}
API 的 Key 用翻译引擎那边按服务商存的同一份（openai.keys），不用填两次。
"""
from __future__ import annotations

import copy
import re
from pathlib import Path

from ..engines import engines
from ..engines.presets import PRESETS
from ..app.i18n import tr

# opus / sonnet 是 Claude Code 的别名：它会用自己支持的最新版（升级 Claude Code 后自动变成 Opus 5.5 等），
# 实际用的是哪个版本，第一次回答时记下来显示在名单上。
DEFAULT_MODELS = [
    {"id": "opus", "name": "Claude Opus", "engine": "claude", "model": "opus"},
    {"id": "sonnet", "name": "Claude Sonnet", "engine": "claude", "model": "sonnet"},
    {"id": "gpt", "name": "GPT", "engine": "codex", "model": ""},
]
_SEEN_PATH = None  # config.HOME / ".models-seen.json"，懒加载避免循环导入


def _seen_path():
    from ..app import config
    return config.HOME / ".models-seen.json"


def pretty(model_id: str) -> str:
    """claude-opus-5-5 → Claude Opus 5.5；claude-sonnet-5 → Claude Sonnet 5。"""
    m = re.fullmatch(r"claude-(opus|sonnet|haiku|fable)-(\d+)(?:-(\d{1,2}))?(?:-\d{8})?", model_id or "")
    if not m:
        return model_id
    return f"Claude {m.group(1).capitalize()} {m.group(2)}" + (f".{m.group(3)}" if m.group(3) else "")


def remember(alias: str, actual: str) -> None:
    """记下别名实际对应的模型（Claude Code 在每次回答开头会报）。"""
    if not alias or not actual or alias == actual:
        return
    from ..library.store import read_json, write_json_atomic
    seen = read_json(_seen_path(), {}) or {}
    if seen.get(alias) != actual:
        seen[alias] = actual
        write_json_atomic(_seen_path(), seen)


def actual_of(alias: str) -> str:
    from ..library.store import read_json
    return (read_json(_seen_path(), {}) or {}).get(alias, "")
DEFAULT_CHAT = {"models": DEFAULT_MODELS, "default": "opus"}


def codex_default_model() -> str:
    """Codex CLI 没指定模型时用它自己配置里的（~/.codex/config.toml 的 model）。"""
    return codex_config_value("model")


def codex_config_value(key: str) -> str:
    """Read a top-level string for display, without exposing the full CLI config."""
    import os
    try:
        home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        text = (home / "config.toml").read_text(encoding="utf-8-sig")
    except OSError:
        return ""
    m = re.search(r'''(?m)^\s*''' + re.escape(key) + r'''\s*=\s*["']([^"']+)["']''', re.split(r"(?m)^\s*\[", text, maxsplit=1)[0])
    return m.group(1) if m else ""


def models(cfg: dict) -> list[dict]:
    """问 AI 能切换的模型：自己加的项（API、别的 CLI、改过推理强度的）在前，
    后面自动补上本机检测到的 Claude Code 别名和 Codex 模型目录，不用在设置里手动维护名单。"""
    stored = list((cfg.get("chat") or {}).get("models") or DEFAULT_MODELS)
    try:
        return _with_detected(cfg, stored)
    except Exception:  # noqa: BLE001 —— 检测出错时退回已存的名单
        return stored


def _with_detected(cfg: dict, stored: list[dict]) -> list[dict]:
    from ..app import cli_models  # cli_models 引用了本文件，放这里免得循环导入
    out = list(stored)
    # 已存的同一型号（哪怕带了推理强度）就不再补一个同名的
    have = {(m.get("engine"), m.get("model") or "") for m in out}
    ids = {m.get("id") for m in out}

    def add(engine, model, name, mid, **extra):
        if (engine, model) in have:
            return
        while mid in ids:
            mid += "-2"
        ids.add(mid)
        have.add((engine, model))
        out.append({"id": mid, "name": name, "engine": engine, "model": model, "auto": True, **extra})

    if engines.claude_path(cfg.get("claude") or {}):
        for alias, name, _ in cli_models.CLAUDE_ALIASES:
            add("claude", alias, "Claude " + name, "claude-" + alias)
    if engines.codex_path(cfg.get("codex") or {}):
        for m in cli_models.codex(cfg.get("codex"))["models"]:
            add("codex", m["id"], m["name"], "codex-" + m["id"])
    if engines.cli_path("workbuddy", cfg.get("workbuddy") or {}):  # WorkBuddy 只分四档，不给具体型号
        from ..engines.workbuddy_cli import MODELS
        for mid, tier in MODELS:
            add("workbuddy", mid, "WorkBuddy · " + tr(tier), "workbuddy-" + mid.removesuffix("-model"))
    for p in PRESETS:  # 填过 Key 的服务商（DeepSeek 等）：推荐的模型直接出现在名单里
        if p.get("key") and cfg.get("openai") and _key(cfg, p["id"]):
            for m in p.get("models") or []:
                add("openai", m["id"], m["name"], p["id"] + "-" + re.sub(r"[^a-z0-9]+", "-", m["id"].lower()).strip("-"), preset=p["id"])
    return out


def clean_id(mid) -> str:
    return re.sub(r"[^\w\-]", "-", str(mid))[:40]


def _by_id(ms: list[dict], mid: str | None) -> dict | None:
    """自动列出的型号 ID 带点（codex-gpt-5.6-sol），存进名单时变成横线：两种写法当成同一项。"""
    if not mid:
        return None
    return next((m for m in ms if m.get("id") == mid), None) or next((m for m in ms if clean_id(m.get("id")) == clean_id(mid)), None)


def _usable(cfg: dict, m: dict) -> bool:
    e = m.get("engine")
    if e in engines.CLI_ENGINES:
        return bool(engines.cli_path(e, cfg.get(e) or {}))
    from ..engines.detect import needs_key
    return bool(cfg.get("openai") and _key(cfg, m.get("preset") or "", m.get("base_url") or "")) or not needs_key(m)


def find(cfg: dict, mid: str | None) -> dict:
    """指名的那一项；没指名、或名单里已经没有了，就用默认模型。
    自己选过的默认用不了时照样返回它，报错会说清缺哪个 CLI，不悄悄换成别家。
    出厂默认是 Claude，没选过也没装的：用翻译那个模型，再不行用第一个能用的。"""
    ms = models(cfg)
    default = str((cfg.get("chat") or {}).get("default") or "")
    chosen = _by_id(ms, mid) or _by_id(ms, default)
    if chosen and (chosen.get("id") != DEFAULT_CHAT["default"] or chosen.get("id") == mid or _usable(cfg, chosen)):
        return chosen
    if not chosen:  # 选过的型号从名单里没了（Codex 换了型号、更新后路径变了）：留在同一个来源
        source = next((e for e in engines.CLI_ENGINES if default.startswith(e + "-")), None)
        same = next((m for m in ms if m.get("engine") == source), None)
        if same:
            return same
    ready = [m for m in ms if _usable(cfg, m)]
    translate = translation_id(cfg)
    return next((m for m in ready if m["id"] == translate), None) or next((m for m in ready if m["engine"] == cfg.get("engine")), None) \
        or next(iter(ready), None) or chosen or (ms[0] if ms else DEFAULT_MODELS[0])


def _key(cfg: dict, preset: str, base_url: str = "") -> str:
    from ..app.api_keys import resolve
    return resolve(cfg["openai"], preset, base_url)


def engine_cfg(cfg: dict, mid: str | None) -> tuple[dict, dict]:
    """名单里的一项 → (engines 认的配置, 这一项)。"""
    m = find(cfg, mid)
    out = copy.deepcopy(cfg)
    out["engine"] = m["engine"]
    if m["engine"] in engines.CLI_ENGINES:
        out[m["engine"]]["model"] = m.get("model") or ""
        for key in ("reasoning_effort", "service_tier"):
            out[m["engine"]][key] = m.get(key) or ""
    elif m["engine"] == "openai":
        p = next((x for x in PRESETS if x["id"] == m.get("preset")), None)
        out["openai"] = {**out["openai"], "preset": m.get("preset") or "", "vision": False,
                         "base_url": m.get("base_url") or (p["base_url"] if p else out["openai"].get("base_url", "")),
                         "model": m.get("model") or (p["model"] if p else ""), "api_key": _key(cfg, m.get("preset") or "", m.get("base_url") or ""),
                         "api": m.get("api") or (p or {}).get("api") or "chat",
                         "reasoning_effort": m.get("reasoning_effort") or "", "service_tier": m.get("service_tier") or ""}
    else:
        raise engines.EngineError(tr("不认识的模型来源：{engine}", engine=m.get("engine")))
    return out, m


def translation_id(cfg: dict) -> str:
    """名单里哪一张就是翻译用的那个模型（设置里标着“翻译”的卡片）；对不上返回空。"""
    e = cfg.get("engine")
    for m in models(cfg):
        if m.get("engine") != e:
            continue
        if any((m.get(k) or "") != (cfg.get(e, {}).get(k) or "") for k in ("reasoning_effort", "service_tier")):
            continue
        if e in engines.CLI_ENGINES and (m.get("model") or "") == (cfg.get(e, {}).get("model") or ""):
            return m["id"]
        if e == "openai":
            o = cfg.get("openai", {})
            if (m.get("preset") or "") == (o.get("preset") or "") and (m.get("model") or "") == (o.get("model") or ""):
                return m["id"]
    return ""


def label(m: dict) -> str:
    """面板上显示的名字：Claude 别名显示实际版本（Claude Opus 5），Codex 没填模型时带上它实际用的模型。"""
    if not m.get("model") and m.get("engine") in engines.CLI_ENGINES:
        from ..app.cli_models import default_model
        name = default_model(m["engine"])
        if name:
            return tr("跟随默认（{model}）", model=name)
        last = actual_of("last-default:" + m["engine"])
        if last:
            return tr("CLI 默认（上次使用 {model}）", model=last)
        return engines.engine_name(m["engine"]) + " · " + tr("CLI 默认")
    if m.get("engine") == "claude" and m.get("model") in ("opus", "sonnet", "haiku") and actual_of(m["model"]):
        actual = actual_of(m["model"])
        # 经第三方转发时别名会指向别家的模型（比如 gpt-5.6-sol）：两个别名同名时也分得清
        return pretty(actual) if pretty(actual) != actual else "Claude " + m["model"].capitalize() + " · " + actual
    if m.get("engine") == "codex" and (not m.get("name") or m.get("name") in ("GPT", m.get("model"))):
        from ..app import cli_models  # 用 Codex 里 /model 显示的名字，比如 GPT-6-Astra
        slug = m.get("model") or codex_default_model()
        return next((x["name"] for x in cli_models.codex()["models"] if x["id"] == slug), slug or "GPT")
    return m.get("name") or m.get("model") or tr("模型")


def listing(cfg: dict) -> dict:
    """给页面：名单 + 每项能不能用、来源说明。"""
    from ..engines.detect import detect, needs_key
    found = detect(cfg)
    out = []
    for m in models(cfg):
        e = m.get("engine")
        if e in engines.CLI_ENGINES:
            ready = bool(found.get(e, {}).get("found"))
            source = engines.engine_name(e)
            hint = "" if ready else tr("本机没找到 {source}", source=source)
        else:
            p = next((x for x in PRESETS if x["id"] == m.get("preset")), None)
            ready = bool(_key(cfg, m.get("preset") or "", m.get("base_url") or "")) or not needs_key({"preset": m.get("preset"), "base_url": m.get("base_url", "")})
            from ..app.api_keys import key_id
            profile = next((c for c in cfg["openai"].get("custom_apis", [])
                            if key_id("", c.get("base_url", "")) == key_id("", m.get("base_url", ""))), {})
            source = p["name"] if p else profile.get("name") or tr("自定义地址")
            hint = "" if ready else tr("还没填 {source} 的 Key（设置 → 模型 → 点这张卡片 → 修改）", source=source)
        out.append({**m, "label": label(m), "source": source, "ready": ready, "hint": hint,
                    "detail": (actual_of(m.get("model", "")) or m.get("model") or _claude_default()) if e == "claude"
                    else m.get("model") or (tr("{model}（跟随 Codex 默认）", model=codex_default_model()) if e == "codex" and codex_default_model() else "")})
    default = find(cfg, None)["id"]  # 和真正提问时用的是同一个
    return {"models": out, "default": default, "answer_prompts": cfg.get("answer_prompts", {}),
            "translate": translation_id(cfg), "presets": [{"id": p["id"], "name": p["name"], "models": p.get("models", []), "api": p.get("api", "chat")} for p in PRESETS]}


def sanitize(items: list[dict], default: str = "") -> list[dict]:
    """设置页提交的名单：去掉空项、补 id。default 是选作默认的那一项，自动列出的也存下来。"""
    out, seen = [], set()
    for k, m in enumerate(items or []):
        e = m.get("engine")
        if e not in (*engines.CLI_ENGINES, "openai") or (e == "openai" and not (m.get("preset") or m.get("base_url"))):
            continue
        if m.get("auto") and m.get("id") != default and not (m.get("reasoning_effort") or m.get("service_tier")):
            continue  # 自动列出的模型不用存，下次照样检测出来；默认的那个要存，免得 CLI 更新型号后对不上
        mid = clean_id(m.get("id") or f"m{k}") or f"m{k}"
        while mid in seen:
            mid += "-2"
        seen.add(mid)
        out.append({"id": mid, "name": str(m.get("name") or m.get("model") or tr("模型"))[:40], "engine": e,
                    "model": str(m.get("model") or "")[:120], "preset": str(m.get("preset") or ""), "base_url": str(m.get("base_url") or "")[:300],
                    "api": m.get("api") if m.get("api") in ("chat", "responses") else "",
                    "reasoning_effort": m.get("reasoning_effort") if m.get("reasoning_effort") in ("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra") else "",
                    "service_tier": m.get("service_tier") if m.get("service_tier") in ("fast", "default") else ""})
    return out or copy.deepcopy(DEFAULT_MODELS)


def _claude_default() -> str:
    """“跟随 Claude Code 默认”的卡片下面写出实际是哪个：跟随默认（Claude Opus 5.5）"""
    from ..app.cli_models import claude_default  # cli_models 引用了本文件，放这里免得循环导入
    d = claude_default()
    return tr("跟随默认（{model}）", model=d) if d else tr("跟随默认")
