"""Minimal headless-browser driver over the Chrome DevTools Protocol.

Stdlib only: launches Edge/Chrome/Brave headless with its own profile,
opens a page, waits in real time (Cloudflare-style checks need actual
seconds, which --dump-dom's virtual time skips) and reads the rendered DOM.
"""
from __future__ import annotations

import base64
import json
import os
import socket
import struct
import subprocess
import time
import urllib.request
from pathlib import Path


class WebSocket:
    """Just enough RFC 6455 for CDP: masked text frames out, text frames in."""

    def __init__(self, url: str, timeout: float = 30):
        assert url.startswith("ws://")
        hostport, _, path = url[5:].partition("/")
        host, _, port = hostport.partition(":")
        self.sock = socket.create_connection((host, int(port or 80)), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET /{path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
                           "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("websocket handshake closed")
            head += chunk
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise ConnectionError(f"websocket handshake refused: {head[:80]!r}")
        self.buf = head.split(b"\r\n\r\n", 1)[1]

    def _read(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(max(65536, n - len(self.buf)))
            if not chunk:
                raise ConnectionError("websocket closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def send(self, text: str) -> None:
        data = text.encode()
        head = bytearray([0x81])
        n = len(data)
        if n < 126:
            head.append(0x80 | n)
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        head += mask
        self.sock.sendall(bytes(head) + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def recv(self) -> str:
        parts = []
        while True:
            b0, b1 = self._read(2)
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            if b1 & 0x80:
                mask = self._read(4)
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(self._read(n)))
            else:
                payload = self._read(n)
            op = b0 & 0x0F
            if op == 0x8:
                raise ConnectionError("websocket closed by browser")
            if op in (0x9, 0xA):  # ping/pong: ignore
                continue
            parts.append(payload)
            if b0 & 0x80:
                return b"".join(parts).decode("utf-8", "replace")

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


class Browser:
    """One headless browser process with a private profile directory."""

    def __init__(self, exe: str, profile: Path, *, lang: str = "en-US", timeout: float = 30,
                 user_agent: str | None = None, headless: bool = True):
        profile.mkdir(parents=True, exist_ok=True)
        port_file = profile / "DevToolsActivePort"
        port_file.unlink(missing_ok=True)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.proc = subprocess.Popen(
            [exe] + (["--headless=new"] if headless else ["--window-position=-32000,-32000", "--window-size=1280,900"])
            + ["--disable-gpu", "--no-first-run", "--no-default-browser-check",
             "--disable-extensions", "--mute-audio", f"--lang={lang}", f"--user-data-dir={profile}",
             # random loopback port; no --remote-allow-origins, so web pages
             # (which send an Origin header) cannot attach - this client sends none
             "--remote-debugging-port=0",
             "--disable-blink-features=AutomationControlled"]
            + ([f"--user-agent={user_agent}"] if user_agent else []) + ["about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, creationflags=flags)
        t0 = time.time()
        while not port_file.exists() or not port_file.read_text().strip():
            if self.proc.poll() is not None or time.time() - t0 > timeout:
                self.close()
                raise RuntimeError("headless browser did not start (profile in use by another run?)")
            time.sleep(0.1)
        self.port = int(port_file.read_text().split()[0])
        self.ws: WebSocket | None = None
        self.msg_id = 0

    def open(self, url: str) -> None:
        """New tab at `url`, presenting as the regular (non-headless) browser:
        anti-bot pages hold a headless user agent at their check forever."""
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{self.port}/json/version", timeout=30) as r:
            ua = json.loads(r.read()).get("User-Agent", "").replace("HeadlessChrome", "Chrome")
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/json/new?about:blank", method="PUT")
        with opener.open(req, timeout=30) as r:
            target = json.loads(r.read())
        self.ws = WebSocket(target["webSocketDebuggerUrl"])
        if ua:
            self.call("Network.setUserAgentOverride", userAgent=ua)
        self.call("Page.navigate", url=url)

    def call(self, method: str, **params):
        assert self.ws is not None
        self.msg_id += 1
        mid = self.msg_id
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error'].get('message')}")
                return msg.get("result", {})

    def eval(self, expr: str):
        r = self.call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        return (r.get("result") or {}).get("value")

    def html(self) -> str:
        return self.eval("document.documentElement ? document.documentElement.outerHTML : ''") or ""

    def wait_for(self, js_condition: str, timeout: float, poll: float = 0.5) -> bool:
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                if self.eval(js_condition):
                    return True
            except (RuntimeError, ConnectionError):
                pass  # mid-navigation: the context is being replaced
            time.sleep(poll)
        return False

    def close(self) -> None:
        ws = getattr(self, "ws", None)
        if ws is not None:
            ws.close()
        try:
            self.proc.kill()
            self.proc.wait(timeout=10)
        except Exception:
            pass
