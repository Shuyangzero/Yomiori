"""成批导入的接口：找 Zotero 数据目录；看一眼有多少、开始 / 停止、查进度（Zotero 和文件夹共用）；把文献库推回 Zotero。"""
from __future__ import annotations

from ..app.i18n import tr
from ..zotero import locate, push
from .runner import Migration


def _mig(app) -> Migration:
    if not getattr(app, "bulk", None):
        app.bulk = Migration(app)
    return app.bulk


def _push(app) -> push.Push:
    if not getattr(app, "zotero_push", None):
        app.zotero_push = push.Push(app)
    return app.zotero_push


def _ids(body: dict) -> list[str] | None:
    ids = body.get("ids")
    return [str(i) for i in ids] if isinstance(ids, list) and ids else None


def get(app, path: str):
    if path == "/api/zotero/detect":
        return {"candidates": locate.candidates()}
    if path == "/api/zotero/push/status":
        return _push(app).info()
    if path == "/api/migrate/status":
        return _mig(app).status
    return None


def post(app, path: str, body: dict):
    source, where, base = str(body.get("source") or "zotero"), str(body.get("path") or ""), str(body.get("base") or "")
    if path == "/api/migrate/scan":
        result = _mig(app).scan(source, where, base)
        if source == "folder":
            result["watch"] = app.folder_watch.options(result["path"])
        return result
    if path == "/api/library/project-folder":
        if type(body.get("enabled")) is not bool:
            raise ValueError(tr("请选择是否启用项目文件夹"))
        project = app.folder_watch.configure_project(where, body["enabled"])
        return {"id": project}
    if path == "/api/migrate/watch":
        app.folder_watch.configure(where, body.get("enabled") is True, body.get("link") is True,
                                   body.get("keep_filename") is True)
        return {"ok": True}
    if path == "/api/migrate/start":
        return _mig(app).start(source, where, base, with_tags=body.get("tags", True) is not False,
                               fetch=body.get("fetch") is True, link=body.get("link") is True,
                               keep_filename=source == "folder" and body.get("keep_filename") is True)
    if path == "/api/migrate/stop":
        return _mig(app).stop()
    if path == "/api/zotero/push/start":  # 推进正在运行的 Zotero（带 PDF、分类）
        return _push(app).start(_ids(body), skip_existing=body.get("skip_existing", True) is not False)
    if path == "/api/zotero/push/package":  # Zotero 没开：导出成文件夹，再到 Zotero 里“文件 → 导入”
        result = _push(app).package(where, _ids(body))
        try:  # 做完直接打开那个文件夹，下一步就是在 Zotero 里选它
            from ..library.reader_files import reveal
            reveal(result["path"])
        except Exception:  # noqa: BLE001  打不开文件夹不算失败，页面上也写着路径
            pass
        return result
    return None


GET = {"/api/zotero/detect", "/api/migrate/status", "/api/zotero/push/status"}
POST = {"/api/library/project-folder", "/api/migrate/watch", "/api/migrate/scan", "/api/migrate/start", "/api/migrate/stop",
        "/api/zotero/push/start", "/api/zotero/push/package"}
