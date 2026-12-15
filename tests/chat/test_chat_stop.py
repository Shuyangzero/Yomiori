"""点“停止”后服务端要马上停下模型，并把已经答出的部分存进对话；不调用真实模型。"""
import json
import socket
import tempfile
import threading
import time
import unittest
from contextlib import nullcontext
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from yomiori.chat import chat_store
from yomiori.engines import engines
from yomiori.library.store import Workspace


class ChatStopTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.ws = Workspace(Path(temporary.name))
        (self.ws.root / "paper.json").write_text('{"meta": {}, "blocks": []}', encoding="utf-8")
        from yomiori.server.server import Handler
        app = SimpleNamespace(token="t", lib=SimpleNamespace(ws=lambda pid: self.ws if pid == "paper" else None),
                              location=SimpleNamespace(status="idle", request=lambda *args: nullcontext()))
        handler = type("StopHandler", (Handler,), {"app": app, "log_message": lambda *args: None})
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_port

    def ask_then_stop(self, body: dict, stop_after_lines: int) -> None:
        """像浏览器的 fetch 那样发问题，读到几行回答后断开连接（AbortController.abort）。"""
        data = json.dumps(body).encode()
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=10)
        sock.sendall(b"POST /api/p/paper/chat HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
                     b"X-Token: t\r\nContent-Length: " + str(len(data)).encode() + b"\r\n\r\n" + data)
        got = b""
        while got.split(b"\r\n\r\n", 1)[-1].count(b"\n") < stop_after_lines or b"\r\n\r\n" not in got:
            chunk = sock.recv(4096)
            if not chunk:
                break
            got += chunk
        sock.close()

    def run_engine(self, first_pieces: list[str]):
        """假模型：先吐出几段，然后像 Codex / Claude 读文件时那样长时间没有输出，直到被取消。"""
        seen = {}

        def fake_stream(ecfg, text, cwd, cancel, *args, **kwargs):
            seen["cancel"] = cancel
            yield from first_pieces
            if cancel.wait(5):
                seen["cancelled_at"] = time.monotonic()
                raise engines.Cancelled()
            yield "迟到的内容"

        model = {"id": "fixture", "name": "Fixture", "engine": "codex", "model": "fake"}
        return seen, [patch("yomiori.server.server.config.load", return_value={}),
                      patch("yomiori.server.server.chat_models.engine_cfg", return_value=({"engine": "codex", "codex": {}}, model)),
                      patch("yomiori.server.server.chat.stream", side_effect=fake_stream)]

    def test_stop_cancels_the_model_promptly_and_keeps_the_partial_answer(self):
        seen, patches = self.run_engine(["已经答出的一部分"])
        with patches[0], patches[1], patches[2]:
            self.ask_then_stop({"text": "问题"}, stop_after_lines=2)  # 开头一行 + 一段回答
            closed = time.monotonic()
            deadline = closed + 4
            while "cancelled_at" not in seen and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertIn("cancelled_at", seen, "读者点了停止，模型还在跑")
            self.assertLess(seen["cancelled_at"] - closed, 2)
            saved = None
            while time.monotonic() < deadline and not saved:
                saved = chat_store.threads(self.ws)
                time.sleep(0.05)
        self.assertEqual(len(saved), 1)
        messages = saved[0]["messages"]
        self.assertEqual([m["role"] for m in messages], ["user", "assistant"])
        self.assertTrue(messages[1]["content"].startswith("已经答出的一部分"))
        self.assertIn("（已停止）", messages[1]["content"])
        self.assertNotIn("迟到的内容", messages[1]["content"])

    def test_stop_before_any_output_cancels_the_model(self):
        seen, patches = self.run_engine([])
        with patches[0], patches[1], patches[2]:
            self.ask_then_stop({"text": "问题"}, stop_after_lines=1)  # 只读到开头一行
            closed = time.monotonic()
            while "cancelled_at" not in seen and time.monotonic() < closed + 4:
                time.sleep(0.05)
        self.assertIn("cancelled_at", seen, "读者点了停止，模型还在跑")
        self.assertLess(seen["cancelled_at"] - closed, 2)


if __name__ == "__main__":
    unittest.main()
