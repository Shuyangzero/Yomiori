"""最小的 Chrome DevTools Protocol 客户端：一条 WebSocket（客户端方向），flatten 模式按 sessionId 收发。

不引入第三方 websocket 库：只需要文本帧、掩码、分片和 ping/pong。
"""
from __future__ import annotations

import base64
import json
import os
import socket
import struct
import threading
from urllib.parse import urlparse


class Closed(Exception):
    pass


class CDP:
    def __init__(self, ws_url: str, on_event):
        u = urlparse(ws_url)
        self.sock = socket.create_connection((u.hostname, u.port), timeout=10)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {u.path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise Closed("handshake")
            head += chunk
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise Closed(head.split(b"\r\n", 1)[0].decode("latin-1"))
        self.buf = head.split(b"\r\n\r\n", 1)[1]
        self.sock.settimeout(None)
        self.on_event = on_event
        self.next_id = 0
        self.waiting: dict[int, list] = {}
        self.send_lock = threading.Lock()
        self.id_lock = threading.Lock()
        self.closed = threading.Event()
        threading.Thread(target=self._reader, name="cdp-reader", daemon=True).start()

    # ---------- 帧 ----------
    def _recv(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(1 << 20)
            if not chunk:
                raise Closed("eof")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _frame(self) -> tuple[int, bool, bytes]:
        b0, b1 = self._recv(2)
        n = b1 & 0x7F
        if n == 126:
            n = struct.unpack(">H", self._recv(2))[0]
        elif n == 127:
            n = struct.unpack(">Q", self._recv(8))[0]
        mask = self._recv(4) if b1 & 0x80 else b""
        data = self._recv(n) if n else b""
        if mask:
            data = bytes(c ^ mask[i % 4] for i, c in enumerate(data))
        return b0 & 0x0F, bool(b0 & 0x80), data

    def _send_frame(self, opcode: int, payload: bytes):
        mask = os.urandom(4)
        n = len(payload)
        head = bytes([0x80 | opcode])
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        # 大消息（回填 PDF 正文）逐块掩码，避免一次性生成 Python 级别的超长循环
        masked = _mask(payload, mask)
        with self.send_lock:
            self.sock.sendall(head + mask + masked)

    def _reader(self):
        parts: list[bytes] = []
        try:
            while True:
                op, fin, data = self._frame()
                if op == 0x9:
                    self._send_frame(0xA, data[:125])
                    continue
                if op == 0x8:
                    break
                if op in (0x1, 0x2, 0x0):
                    parts.append(data)
                    if not fin:
                        continue
                    msg = json.loads(b"".join(parts))
                    parts = []
                    if "id" in msg and msg["id"] in self.waiting:
                        slot = self.waiting.pop(msg["id"])
                        slot.append(msg)
                        slot[0].set()
                    elif "method" in msg:
                        try:
                            self.on_event(msg)
                        except Exception:  # noqa: BLE001  一个事件处理出错不能断掉整条连接
                            import logging
                            logging.getLogger("yomiori").exception("CDP 事件处理出错")
        except (Closed, OSError, ValueError):
            pass
        finally:
            self.closed.set()
            for slot in list(self.waiting.values()):
                slot[0].set()

    # ---------- 调用 ----------
    def send(self, method: str, params: dict | None = None, session: str | None = None, wait: float | None = 30):
        with self.id_lock:
            self.next_id += 1
            mid = self.next_id
        msg = {"id": mid, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        slot = [threading.Event()]
        if wait:
            self.waiting[mid] = slot
        if self.closed.is_set():
            raise Closed("closed")
        self._send_frame(0x1, json.dumps(msg).encode())
        if not wait:
            return None
        if not slot[0].wait(wait) or len(slot) < 2:
            self.waiting.pop(mid, None)
            raise Closed(f"{method} timed out")
        reply = slot[1]
        if "error" in reply:
            raise RuntimeError(f"{method}: {reply['error'].get('message')}")
        return reply.get("result", {})

    def close(self):
        try:
            self._send_frame(0x8, b"")
            self.sock.close()
        except OSError:
            pass


def _mask(payload: bytes, mask: bytes) -> bytes:
    if not payload:
        return b""
    # int 异或比逐字节循环快几百倍，回填几十 MB 的 PDF 也只要零点几秒
    n = len(payload)
    key = int.from_bytes((mask * (n // 4 + 1))[:n], "big")
    return (int.from_bytes(payload, "big") ^ key).to_bytes(n, "big")
