"""Short-lived HTTPS ingress for the isolated phone camera listener only."""
from __future__ import annotations

import atexit
import hashlib
import http.client
import json
import os
import platform
import re
import shutil
import signal
import ssl
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request
from pathlib import Path


_VERSION = "2026.12.2"
# https://github.com/cloudflare/cloudflared/releases/tag/2026.12.2
# GitHub asset ID, SHA256 from the release notes (executable), and, on macOS,
# SHA256 of the .tgz from the GitHub release asset's digest field.
_RELEASE = {
    ("Darwin", "arm64"): (896956640,
        "fc141a98e7ea45a691b9c5b72fde614b1e5f17bf4ae3e499084a8da6d6595082",
        "9a01239dc2fbdb1af4b7ea7230db612069ae2e6a2ca4466ee70e18b04b7156e3"),
    ("Darwin", "amd64"): (896957065,
        "9baf2bba0c2d8e7cf4e78e7a452cd69a045d4c02d4b46e2267d2bb8e5230bbe7",
        "f64432dc7b116f78f70853900cc2bb2fd8bc2d9b38acd704b23dcdce2cacfa97"),
    ("Windows", "amd64"): (896961150,
        "6957105acaf646bd45a85f651057bde93738a7124dc41d6324f8abfe530a7264", None),
    ("Linux", "amd64"): (896958609,
        "758796d8fdea3c095a6899865e50a7a80b99d12d63a6e0e881ac14dcb1da51c2", None),
    ("Linux", "arm64"): (896959253,
        "4dcab96c353485a9b7f3919c2762f2875560553469460c821a696b6f16e2d947", None),
}
_START_TIMEOUT = 30
_MAX_BYTES = 70 * 1024 * 1024
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_QUICK_URL = re.compile(rb"https://[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.trycloudflare\.com(?=[\s|\"']|$)")


def _check_cancel(cancel):
    if cancel is not None and cancel.is_set():
        raise ValueError("已取消远程机位连接。")


def _sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def _download(asset, target, cancel):
    context = ssl.create_default_context()
    # The macOS standalone Python may have no bundled root certificates.
    if sys.platform == "darwin" and Path("/etc/ssl/cert.pem").is_file():
        context.load_verify_locations(cafile="/etc/ssl/cert.pem")
    request = urllib.request.Request(
        f"https://api.github.com/repos/cloudflare/cloudflared/releases/assets/{asset}",
        headers={"Accept": "application/octet-stream", "User-Agent": "JETT-DATA"})
    deadline = time.monotonic() + 100
    with urllib.request.urlopen(request, context=context, timeout=15) as source, target.open("xb") as out:
        if not source.url.startswith("https://"):
            raise ValueError("远程组件下载地址无效。")
        while block := source.read1(256 * 1024):
            _check_cancel(cancel)
            if out.tell() + len(block) > _MAX_BYTES or time.monotonic() > deadline:
                raise OSError("download limit")
            out.write(block)


def _install(support_root, release, cancel):
    asset, expected, archive_digest = release
    folder = support_root / "cache" / "cloudflared" / _VERSION
    target = folder / ("cloudflared.exe" if os.name == "nt" else "cloudflared")
    folder.mkdir(parents=True, exist_ok=True)
    if (not target.is_symlink() and target.is_file() and target.stat().st_size <= _MAX_BYTES
            and os.access(target, os.X_OK) and _sha256(target) == expected):
        return target
    with tempfile.TemporaryDirectory(dir=folder) as work:
        binary = Path(work) / target.name
        if archive_digest:
            package = Path(work) / "cloudflared.tgz"
            _download(asset, package, cancel)
            if _sha256(package) != archive_digest:
                raise ValueError("远程组件下载不完整或校验失败，请重试。")
            # Never extract archive paths, links, ownership or mode bits.
            with tarfile.open(package, "r:gz") as archive:
                member = archive.next()
                if not (member and member.name == "cloudflared" and member.isreg()
                        and 0 < member.size <= _MAX_BYTES):
                    raise ValueError("远程组件安装包格式无效。")
                with archive.extractfile(member) as source, binary.open("xb") as out:
                    shutil.copyfileobj(source, out)
        else:
            _download(asset, binary, cancel)
        if _sha256(binary) != expected:
            raise ValueError("远程组件下载不完整或校验失败，请重试。")
        _check_cancel(cancel)
        binary.chmod(0o700)
        os.replace(binary, target)
    return target


def _binary(support_root, cancel):
    override = os.getenv("JETT_CLOUDFLARED")
    if override:
        binary = Path(override).expanduser()
        if not binary.is_file() or not os.access(binary, os.X_OK):
            raise ValueError("指定的 cloudflared 不可用，请检查 JETT_CLOUDFLARED。")
        return binary.resolve()
    installed = shutil.which("cloudflared")
    if installed:
        return Path(installed).resolve()
    arch = platform.machine().lower()
    arch = {"x86_64": "amd64", "aarch64": "arm64"}.get(arch, arch)
    release = _RELEASE.get((platform.system(), arch))
    if not release:
        raise ValueError("此平台请先安装 Cloudflare 官方 cloudflared，再重试。")
    try:
        return _install(support_root, release, cancel)
    except (OSError, EOFError, http.client.HTTPException, tarfile.TarError):
        raise ValueError("远程组件下载失败，请检查网络和磁盘空间，或手动安装 cloudflared。") from None


def _ssh_arguments(binary, port, known_hosts):
    # An anonymous, provider-specific connection. Never use personal SSH keys,
    # agent forwarding, shared master sockets or a user's existing SSH config.
    return [binary, "-T", "-F", "none", "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
            "-o", "IdentityFile=none", "-o", "IdentityAgent=none", "-o", "PubkeyAuthentication=no",
            "-o", "ForwardAgent=no", "-o", "StrictHostKeyChecking=accept-new",
            "-o", f'UserKnownHostsFile="{known_hosts}"', "-o", "ConnectTimeout=12",
            "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3", "-o", "ExitOnForwardFailure=yes",
            "-R", f"80:127.0.0.1:{port}", "nokey@localhost.run", "--", "--output", "json"]


def _registered_address(line):
    try:
        msg = json.loads(line)
        if msg["type"] == "run.localhost.tunnel.registered":
            host = msg["data"]["address"]
            if re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}\.(?:app\.)?lhr\.life", host):
                return "https://" + host
    except (KeyError, ValueError, TypeError):
        pass
    return ""


def _supervise(binary, port, known_hosts=None):
    # The only writer of our stdin is the desktop service. Even a crash closes
    # that pipe. Reap cloudflared before the listener's port can be reused.
    stop = threading.Event()

    def watch_parent():
        try:
            os.read(0, 1)
        finally:
            stop.set()

    threading.Thread(target=watch_parent, daemon=True).start()
    with tempfile.TemporaryDirectory(prefix="jett-remote-") as home:
        config = Path(home) / "empty.yml"
        config.write_text("{}\n", encoding="ascii")
        # An existing user/system config could contain unrelated ingress rules.
        env = dict(os.environ, HOME=home, USERPROFILE=home, XDG_CONFIG_HOME=home)
        args = [binary, "tunnel", "--config", str(config), "--no-autoupdate",
                "--protocol", "http2", "--metrics", "127.0.0.1:0", "--grace-period", "1s",
                "--url", f"http://127.0.0.1:{port}"]
        if known_hosts:
            args = _ssh_arguments(binary, port, known_hosts)
        if stop.is_set():
            return
        proc = subprocess.Popen(args, env=env, cwd=home, stdin=subprocess.DEVNULL,
                                stderr=subprocess.STDOUT, creationflags=_NO_WINDOW)
        try:
            while proc.poll() is None and not stop.wait(.2):
                pass
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


class Tunnel:
    def __init__(self, binary, port, known_hosts=None):
        self.url = ""
        self.ssh = known_hosts is not None
        self.rate_limited = False
        self._lock = threading.Lock()
        self._ready = threading.Event()
        # Do not inherit any Cloudflare credentials, tunnel settings, proxy
        # directives or application secrets. Keep only OS runtime essentials.
        env = {k: v for k, v in os.environ.items()
               if k.upper() in {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "TMPDIR", "LANG"}}
        self._proc = subprocess.Popen(
            [sys.executable, "-I", "-B", str(Path(__file__).resolve()), str(binary), str(port),
             *([str(known_hosts)] if self.ssh else [])],
            env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            creationflags=_NO_WINDOW, start_new_session=os.name != "nt")
        self._reader = threading.Thread(target=self._drain, name="remote-camera-link", daemon=True)
        self._reader.start()
        atexit.register(self.close)

    def _drain(self):
        url = ""
        try:
            with self._proc.stdout as pipe:
                # The SSH registration JSON includes a terminal QR drawing.
                while line := pipe.readline(65536):
                    if self.ssh:
                        address = _registered_address(line)
                        if address:
                            if self.url and address != self.url:
                                # The free provider can rotate the domain. The old
                                # invitation must not be shown as usable anymore.
                                break
                            self.url = address
                            self._ready.set()
                        continue
                    if b"provisioning failed with status 429" in line:
                        self.rate_limited = True
                    # The URL is assigned before a successful edge connection.
                    # Discard all log entries, including URLs and request data.
                    if not url:
                        match = _QUICK_URL.search(line)
                        if match:
                            url = match[0].decode("ascii")
                    if url and b"registered tunnel connection" in line.lower():
                        self.url = url
                        self._ready.set()
        finally:
            self._ready.set()

    def alive(self) -> bool:
        return self._proc.poll() is None and self._reader.is_alive()

    def close(self):
        with self._lock:
            atexit.unregister(self.close)
            self._proc.stdin.close()
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                if os.name == "nt":
                    self._proc.kill()
                else:
                    try:
                        os.killpg(self._proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                self._proc.wait()
            self._reader.join(timeout=1)


def open_tunnel(port: int, support_root: Path, *, cancel=None, provider="cloudflare") -> Tunnel:
    """Open only the explicitly chosen service, with no automatic failover."""
    if type(port) is not int or not 0 < port <= 65535:
        raise ValueError("远程机位端口无效。")
    _check_cancel(cancel)
    known_hosts = None
    if provider == "localhost.run":
        binary = shutil.which("ssh")
        if not binary:
            raise ValueError("使用 localhost.run 需要安装 OpenSSH 客户端。")
        known_hosts = Path(support_root).resolve() / "cache" / "remote_known_hosts"
        known_hosts.parent.mkdir(parents=True, exist_ok=True)
    elif provider == "cloudflare":
        binary = _binary(Path(support_root), cancel)
    else:
        raise ValueError("请选择有效的远程通道。")
    _check_cancel(cancel)
    try:
        tunnel = Tunnel(binary, port, known_hosts)
    except OSError:
        raise ValueError("无法启动远程连接工具。") from None
    try:
        deadline = time.monotonic() + _START_TIMEOUT
        while not tunnel._ready.wait(.1):
            _check_cancel(cancel)
            if time.monotonic() >= deadline:
                raise ValueError("连接超时，请检查网络后重试。")
        _check_cancel(cancel)
        if tunnel.rate_limited:
            raise ValueError("Cloudflare 暂时限制创建链接，请稍后再试。")
        if not tunnel.url or not tunnel.alive():
            if known_hosts:
                raise ValueError("无法建立 localhost.run 远程连接，请检查网络或更换通道。")
            raise ValueError("无法建立远程连接，请检查网络和 cloudflared 后重试。")
        return tunnel
    except BaseException:
        tunnel.close()
        raise


if __name__ == "__main__":
    _supervise(sys.argv[1], int(sys.argv[2]), *sys.argv[3:4])
