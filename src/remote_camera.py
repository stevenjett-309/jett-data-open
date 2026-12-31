"""An isolated, send-only phone endpoint for a single desktop recording.

The tunnel never receives the desktop server's address, token, files or API.
The phone can send one sequential MediaRecorder stream, not read the result.
"""
from __future__ import annotations

import base64
import json
import math
import queue
import re
import secrets
import shutil
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from src import live_capture

ASSETS = Path(__file__).resolve().parents[1] / "assets"
FILES = {"/": ("remote-camera.html", "text/html"),
         "/camera.js": ("remote-camera.js", "text/javascript"),
         "/camera.css": ("remote-camera.css", "text/css")}
PAIR_SECONDS = 600
GAP_SECONDS = 30
MAX_CHUNK = 4 * 1024 * 1024


class Refused(Exception):
    def __init__(self, status, reason):
        self.status = status
        self.reason = reason


class PhoneServer(ThreadingHTTPServer):
    allow_reuse_address = False
    request_queue_size = 12

    def __init__(self, port, session):
        self.session = session
        self.slots = threading.BoundedSemaphore(12)
        super().__init__(("127.0.0.1", port), PhoneHandler)

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        request.settimeout(15)
        try:
            super().process_request(request, address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        # Do not print any part of a phone request, including headers.
        pass


class PhoneHandler(BaseHTTPRequestHandler):
    server_version = "JETT"
    sys_version = ""

    def log_message(self, *_):
        pass

    def _send(self, status, body, mime="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Permissions-Policy", "camera=(self), microphone=(self), geolocation=()")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'self'; "
                         "media-src 'self' blob:; connect-src 'self'; img-src 'self' data:; "
                         "base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        resource = FILES.get(self.path)
        if not resource or self.server.session.closed.is_set():
            self._send(404, b"{}")
            return
        name, mime = resource
        self._send(200, (ASSETS / name).read_bytes(), mime)

    def do_POST(self):
        session = self.server.session
        try:
            if self.path not in ("/start", "/answer", "/chunk", "/finish"):
                raise Refused(404, "请求无效。")
            ticket = self.headers.get("X-JETT-Pair", "")
            client = self.headers.get("X-JETT-Client", "")
            if (not ticket.isascii() or not secrets.compare_digest(ticket, session.ticket)
                    or not re.fullmatch("[0-9a-f]{32}", client)
                    or self.headers.get("Origin", session.origin) != session.origin):
                raise Refused(403, "链接无效，请向记录员索取新链接。")
            length = self.headers.get("Content-Length", "")
            limit = MAX_CHUNK if self.path == "/chunk" else 32768 if self.path == "/answer" else 1024
            if (not re.fullmatch("[0-9]{1,8}", length) or not 0 < int(length) <= limit
                    or len(self.headers.get_all("Content-Length")) != 1 or "Transfer-Encoding" in self.headers):
                raise Refused(413, "上传片段大小无效。")
            data = self.rfile.read(int(length))
            if len(data) != int(length):
                raise Refused(408, "片段不完整，请重传。")
            if self.path == "/chunk":
                seq = self.headers.get("X-JETT-Seq", "")
                if not re.fullmatch("[0-9]{1,9}", seq):
                    raise Refused(400, "片段编号无效。")
                result = session.chunk(client, int(seq), data)
            else:
                body = json.loads(data)
                if not isinstance(body, dict):
                    raise Refused(400, "请求无效。")
                if self.path == "/start":
                    result = session.begin(client, body.get("format"))
                elif self.path == "/answer":
                    result = session.accept_answer(client, body.get("answer"))
                else:
                    result = session.finish(client, body.get("next"))
            self._send(200, json.dumps(result).encode())
        except Refused as exc:
            self._send(exc.status, json.dumps({"error": exc.reason}).encode())
        except (ValueError, RecursionError):
            self._send(400, b'{"error":"Invalid request"}')


def endpoint(root):
    """Optional dedicated HTTPS origin reverse-proxied to a loopback-only port."""
    config = root / "remote-camera.json"
    if not config.exists():
        return "", 0
    try:
        data = json.loads(config.read_text(encoding="utf-8"))
        origin = data["url"].rstrip("/")
        url = urlsplit(origin)
        port = data["port"]
        if (url.scheme == "https" and url.hostname and not url.username and not url.password
                and origin == "https://" + url.netloc and re.fullmatch(r"[a-z0-9.-]+(:[0-9]+)?", url.netloc)
                and url.port != 0 and type(port) is int and 1024 <= port <= 65535 and port != 8765):
            return origin, port
    except (OSError, ValueError, AttributeError, TypeError, KeyError):
        pass
    raise ValueError("请检查 remote-camera.json 中的 HTTPS 域名和本地接收端口。")


class RemoteCapture:
    """Expose the same session/status/fragment interface as LiveCapture."""

    def __init__(self, project, executable, support_root, provider="cloudflare", offer=""):
        self.project = project
        self.executable = executable
        self.support_root = support_root
        self.session = secrets.token_hex(12)
        self.ticket = secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        self.closed = threading.Event()
        self.notified = threading.Event()
        self.done = threading.Event()
        self.error = ""
        self.capture = None
        self.client = self.format = ""
        self.offer = offer if isinstance(offer, str) and len(offer) <= 16384 else ""
        self.answer = ""
        self.next = 0
        self.last = self.expiry = 0
        self.invite = self.qr = ""
        self.provider = provider
        self.origin, port = "", 0
        if provider == "custom":
            self.origin, port = endpoint(support_root)
            if not self.origin:
                raise ValueError("请先配置自有 HTTPS 通道。")
        elif provider not in ("localhost.run", "cloudflare"):
            raise ValueError("请选择有效的远程通道。")
        if shutil.disk_usage(project).free < live_capture.RESERVE:
            raise ValueError("磁盘剩余空间不足，请先清理空间。")
        try:
            self.server = PhoneServer(port, self)
        except OSError as exc:
            raise ValueError("手机接收端口不可用，请检查端口设置。") from exc
        threading.Thread(target=self._run, daemon=True, name="jett-remote").start()

    @property
    def active(self):
        return not self.done.is_set()

    def _run(self):
        tunnel = None
        serving = False
        try:
            from src.remote_qr import svg
            if not self.origin:
                from src.remote_tunnel import open_tunnel
                tunnel = open_tunnel(self.server.server_port, self.support_root, cancel=self.closed,
                                     provider=self.provider)
                self.origin = tunnel.url.rstrip("/")
            if self.closed.is_set():
                return
            invite = self.origin + "/#" + self.ticket
            image = base64.b64encode(svg(invite).encode()).decode("ascii")
            with self.lock:
                self.expiry = time.monotonic() + PAIR_SECONDS
                self.invite, self.qr = invite, "data:image/svg+xml;base64," + image
            threading.Thread(target=self.server.serve_forever, args=(.1,), daemon=True,
                             name="jett-phone-server").start()
            serving = True
            while not self.closed.wait(.25):
                with self.lock:
                    now = time.monotonic()
                    if self.closed.is_set():
                        break
                    if self.capture and not self.capture.active:
                        break
                    if not self.capture and now >= self.expiry:
                        self.error = "配对链接已过期，请重新生成。"
                        break
                    if self.capture and now - self.last > GAP_SECONDS:
                        self.error = "手机连接超时，录像已停止。"
                        break
                    # A connected WebRTC channel no longer needs the original
                    # pairing hostname. Apply the same gap timeout to it.
                    if tunnel and not self.answer and not tunnel.alive():
                        self.error = "远程连接已断开，请重新生成链接。"
                        break
        except ValueError as exc:
            if not self.closed.is_set():
                self.error = str(exc)
        except Exception:
            self.error = "无法建立远程机位，请检查网络后重试。"
        finally:
            self.closed.set()
            try:
                with self.lock:
                    capture = self.capture
                    self.invite = self.qr = ""
                if capture and capture.active:
                    try:
                        capture.stop()
                    except ValueError:
                        capture.done.wait()
                if capture and not self.error:
                    # Let an HTTP-only phone see the stop response before the
                    # relay is torn down, including on a desktop-initiated stop.
                    self.notified.wait(1.5)
                if serving:
                    self.server.shutdown()
            finally:
                try:
                    if tunnel:
                        tunnel.close()
                finally:
                    self.server.server_close()
                    self.done.set()

    def _check(self, client):
        if self.closed.is_set() or (not self.capture and time.monotonic() >= self.expiry):
            if client == self.client:
                self.notified.set()
            raise Refused(410, "连接已结束，请向记录员索取新链接。")
        if self.client and self.client != client:
            raise Refused(409, "已有手机连接，请向记录员索取新链接。")

    def begin(self, client, fmt):
        with self.lock:
            self._check(client)
            if fmt not in ("mp4", "webm"):
                raise Refused(415, "手机录像格式不受支持。")
            if not self.capture:
                # Only accept browser containers on stdin, never a URL, a
                # playlist, a local file reference or a command from the phone.
                source = ["-nostdin", "-protocol_whitelist", "pipe",
                          "-analyzeduration", "500000", "-probesize", "524288",
                          "-f", "mov" if fmt == "mp4" else "webm", "-i", "pipe:0"]
                try:
                    capture = live_capture.LiveCapture(self.project, self.executable, source, upload=True)
                except (ValueError, OSError) as exc:
                    self.error = str(exc) if isinstance(exc, ValueError) else "电脑未能启动录像。"
                    self.closed.set()
                    raise Refused(409, "电脑无法启动录像，请联系记录员。") from exc
                self.capture, self.client, self.format = capture, client, fmt
                self.last = time.monotonic()
                self.invite = self.qr = ""
            if fmt != self.format or self.next:
                raise Refused(409, "本次录像已开始，请重新配对。")
            return {"ok": True, "next": 0, "offer": self.offer}

    def accept_answer(self, client, answer):
        with self.lock:
            self._check(client)
            if (not self.offer or not self.capture or self.next or not isinstance(answer, str)
                    or len(answer) > 16384 or not answer.startswith("v=0")
                    or not re.search(r"^m=application ", answer, re.M)
                    or re.search(r"^m=(?!application )", answer, re.M)
                    or (self.answer and self.answer != answer)):
                raise Refused(400, "直连协商失败。")
            self.answer = answer
            self.last = time.monotonic()
            return {"ok": True}

    def direct_chunk(self, seq, block):
        # Only the authenticated, loopback desktop API may submit a WebRTC
        # frame. A lost acknowledgement can safely be retried over HTTPS.
        if not self.answer:
            raise ValueError("手机尚未直连。")
        try:
            return self.chunk(self.client, seq, block)
        except Refused as exc:
            raise ValueError(exc.reason) from exc

    def direct_finish(self, count):
        if not self.answer:
            raise ValueError("手机尚未直连。")
        try:
            return self.finish(self.client, count)
        except Refused as exc:
            raise ValueError(exc.reason) from exc

    def chunk(self, client, seq, block):
        with self.lock:
            self._check(client)
            if not self.capture or not self.capture.active or self.capture.stop_requested.is_set():
                raise Refused(410, "录像未开始或已结束。")
            if seq > self.next:
                raise Refused(409, "缺少前一个片段。")
            if seq == self.next:
                try:
                    self.capture.incoming.put_nowait(block)
                except queue.Full:
                    raise Refused(429, "正在写入录像，请稍后重传。")
                self.next += 1
                self.last = time.monotonic()
            return {"ok": True, "next": self.next}

    def finish(self, client, count):
        with self.lock:
            if not self.client or self.client != client or type(count) is not int or count != self.next:
                raise Refused(409, "片段尚未上传完毕。")
            self.notified.set()
            self.closed.set()
            return {"ok": True}

    def fragment(self, index):
        if not self.capture:
            raise ValueError("手机画面尚未送达。")
        return self.capture.fragment(index)

    def stop(self):
        self.closed.set()
        if not self.done.wait(10):
            raise ValueError("远程机位正在关闭，请稍候。")
        return self.status()

    def status(self):
        with self.lock:
            state = dict(self.capture.status()) if self.capture else {
                "count": 0, "name": "", "duration": 0, "bytes": 0, "mime": "", "error": ""}
            now = time.monotonic()
            phase = "opening"
            if self.capture:
                phase = "reconnecting" if now - self.last > 5 else "sending"
            elif self.invite:
                phase = "waiting"
            if self.closed.is_set():
                phase = "closing"
            state.update(active=self.active, project=str(self.project), session=self.session, remote=True,
                         error=self.error or state["error"], phase=phase)
            if phase == "waiting":
                state.update(invite=self.invite, qr=self.qr, remaining=max(0, math.ceil(self.expiry - now)))
            if self.answer and not self.next and self.active:
                state.update(answer=self.answer)
            return state
