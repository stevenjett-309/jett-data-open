from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import importlib.util
import io
import json
import mimetypes
import os
import platform
import secrets
import shutil
import signal
import subprocess
import sys
# Keep the signed application resources immutable during normal use.
sys.dont_write_bytecode = True
import threading
import time
import unicodedata
import webbrowser
from src.event_schema import EVENT_COLUMNS, normalize_event_columns
from src.preferences import validate_settings
from src.playback_proxy import PlaybackProxyManager
from src.media_paths import references as media_references, resolve_media
from src.localization import EVENT_FIELDS, localize_event_value, normalize_event_value, translate
from datetime import datetime
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse
from urllib.request import urlopen


APP_ROOT = Path(__file__).resolve().parent
HTML_FILE = APP_ROOT / "JETT篮球数据系统.html"
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".mkv"}
CSV_HEADER = "Team,Player,Time,Event,Info,Object,Description\n"


def _default_data_root() -> Path:
    configured = os.environ.get("JETT_DATA_ROOT")
    if configured:
        return Path(configured).expanduser().resolve()
    return (Path.home() / "Documents" / "JETT比赛数据").resolve()


def _support_root() -> Path:
    configured = os.environ.get("JETT_SUPPORT_ROOT")
    if configured:
        return Path(configured).expanduser().resolve()
    if sys.platform == "darwin":
        return (
            Path.home()
            / "Library"
            / "Application Support"
            / "JETT篮球桌面软件"
        ).resolve()
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home()))
        return (base / "JETT篮球桌面软件").resolve()
    return (Path.home() / ".local" / "share" / "jett-basketball").resolve()


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _safe_component(value: str, fallback: str = "比赛") -> str:
    normalized = unicodedata.normalize("NFKC", str(value or "")).strip()
    cleaned = "".join(
        "_" if char in '/\\:*?"<>|\r\n\t' else char for char in normalized
    )
    cleaned = " ".join(cleaned.split()).strip(" ._")
    return (cleaned or fallback)[:80]


def _read_json(path: Path, fallback: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return fallback


def _project_metadata(project: Path) -> Path:
    hidden = project / ".jett" / "project.json"
    return hidden if hidden.exists() else project / "project.json"


def _folder_videos(project: Path) -> list[Path]:
    videos = []
    for root, dirs, files in os.walk(project, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in {"output", "生成结果", "JETT生成结果", "logs"})
        videos.extend(Path(root) / name for name in sorted(files)
                      if not name.startswith(".") and Path(name).suffix.lower() in VIDEO_EXTENSIONS)
    return videos


def _video_fingerprint(path: Path) -> str:
    before = path.stat()
    checksum = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(4 * 1024 * 1024), b""):
            checksum.update(block)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("视频仍在下载或被修改，请完成后重试。")
    return checksum.hexdigest()


def _atomic_write_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    # Preserve CSV line endings, including newlines inside quoted cells, on Windows.
    with temporary.open("w", encoding="utf-8", newline="") as stream:
        stream.write(value)
    temporary.replace(path)


def _atomic_write_json(path: Path, value: Any) -> None:
    _atomic_write_text(
        path,
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
    )


def _events_from_csv(value: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(value.lstrip("\ufeff")))
    reader.fieldnames = normalize_event_columns(reader.fieldnames or [])
    return [
        {str(key): normalize_event_value(str(item or ""), str(key)) for key, item in row.items() if key is not None}
        for row in reader
        if any(str(item or "").strip() for item in row.values())
    ]


def _localized_event_records(value: str, language: str) -> list[dict[str, str]]:
    labels = dict(zip(EVENT_COLUMNS, EVENT_FIELDS[language]))
    return [
        {labels.get(key, key): localize_event_value(item, key, language) for key, item in row.items()}
        for row in _events_from_csv(value)
    ]


def _canonical_event_records(records: Any) -> list[Any]:
    if not isinstance(records, list):
        return []
    result = []
    for row in records:
        if not isinstance(row, dict):
            result.append(row)
            continue
        keys = list(row)
        canonical = normalize_event_columns(keys)
        result.append({key: normalize_event_value(str(row[source] or ""), key) for source, key in zip(keys, canonical)})
    return result


def _project_team_names(
    metadata: Any,
    match_config: dict[str, Any],
    roster: dict[str, Any],
) -> dict[str, str]:
    metadata = metadata if isinstance(metadata, dict) else {}
    game = match_config.get("game")
    game = game if isinstance(game, dict) else {}
    system_type = str(metadata.get("systemType") or "").strip().lower()

    def first_value(*values: Any) -> str:
        return next(
            (text for value in values if (text := str(value or "").strip())),
            "",
        )

    candidates = {
        "A": (
            game.get("team_a_name"),
            metadata.get("personalName") if system_type == "personal" else None,
            metadata.get("teamAName"),
            "Team A",
        ),
        "B": (
            game.get("team_b_name"),
            metadata.get("teamBName"),
            "Team B",
        ),
        "C": (metadata.get("teamCName"), "Team C"),
        "D": (metadata.get("teamDName"), "Team D"),
        "E": (metadata.get("teamEName"), "Team E"),
        "F": (metadata.get("teamFName"), "Team F"),
    }
    return {
        key: first_value(*candidates[key])
        for key in ("A", "B", "C", "D", "E", "F")
        if isinstance(roster.get(key), list) and roster[key]
    }


def _is_inside(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _working_binary(
    candidates: list[str | None],
    version_args: tuple[str, ...] = ("-version",),
) -> tuple[str, str]:
    seen: set[str] = set()
    failures: list[str] = []
    for raw in candidates:
        if not raw:
            continue
        path = Path(raw).expanduser()
        key = str(path)
        if key in seen or not path.exists():
            continue
        seen.add(key)
        try:
            result = subprocess.run(
                [str(path), *version_args],
                capture_output=True,
                text=True,
                timeout=8,
            )
        except Exception as exc:
            failures.append(f"{path}: {exc}")
            continue
        if result.returncode == 0:
            return str(path), ""
        detail = (result.stderr or result.stdout or f"exit {result.returncode}").strip()
        failures.append(f"{path}: {' '.join(detail.split())[:160]}")
    return "", "；".join(failures[:3])


class AppState:
    def __init__(self) -> None:
        self.data_root = _default_data_root()
        self.support_root = _support_root()
        self.registry_path = self.support_root / "projects.json"
        self.token = secrets.token_urlsafe(32)
        self.lock = threading.RLock()
        self.video_import_lock = threading.Lock()
        self.live = None
        self.live_start_lock = threading.Lock()
        self.playback_proxies = PlaybackProxyManager(self.support_root / "playback-cache")
        self.vision_jobs = None
        self.interpretations = None
        self.current_project: Path | None = None
        self.job: dict[str, Any] = {
            "running": False,
            "status": "idle",
            "message": "尚未开始出数据",
            "log": [],
            "result_path": "",
            "log_path": "",
            "return_code": None,
        }
        self._prepare_directory(
            self.data_root,
            "比赛数据目录",
            "可通过环境变量 JETT_DATA_ROOT 指定其他位置。",
        )
        self._prepare_directory(
            self.support_root,
            "软件运行目录",
            "可通过环境变量 JETT_SUPPORT_ROOT 指定其他位置。",
        )

    @staticmethod
    def _prepare_directory(path: Path, label: str, hint: str) -> None:
        try:
            path.mkdir(parents=True, exist_ok=True)
            probe = path / f".jett_write_test_{secrets.token_hex(4)}"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
        except OSError as exc:
            raise RuntimeError(
                f"{label}不可写：{path}。请检查磁盘权限和可用空间。{hint}"
            ) from exc

    def registry(self) -> dict[str, Any]:
        value = _read_json(self.registry_path, {})
        projects = value.get("projects", []) if isinstance(value, dict) else []
        return {"projects": [str(item) for item in projects if str(item).strip()]}

    def settings(self) -> dict[str, Any]:
        try:
            return validate_settings(_read_json(self.support_root / "settings.json", {}))
        except (ValueError, TypeError):
            return validate_settings({})

    def update_settings(self, value: dict[str, Any]) -> dict[str, Any]:
        settings = validate_settings(value)
        with self.lock:
            _atomic_write_json(self.support_root / "settings.json", settings)
        return settings

    def match_templates(self) -> list[dict[str, Any]]:
        from src.match_presets import BUILTINS, conditions
        saved = _read_json(self.support_root / "match-templates.json", [])
        result = [dict(item, builtin=True) for item in BUILTINS]
        for item in saved if isinstance(saved, list) else []:
            try:
                if not str(item["id"]).startswith("custom-"):
                    continue
                result.append({"id": item["id"], "name": str(item["name"]), "builtin": False,
                               "conditions": conditions(item["conditions"])})
            except (KeyError, ValueError, TypeError):
                continue
        return result

    def update_match_template(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        from src.match_presets import conditions
        with self.lock:
            saved = [item for item in self.match_templates() if not item["builtin"]]
            identifier = str(payload.get("id") or "")
            if identifier and not any(item["id"] == identifier for item in saved):
                raise ValueError("该模板不能修改或已经删除，请重新选择。")
            if payload.get("action") == "delete":
                if not identifier:
                    raise ValueError("请选择要删除的自定义模板。")
                saved = [item for item in saved if item["id"] != identifier]
            else:
                name = str(payload.get("name") or "").strip()
                if not name or len(name) > 60:
                    raise ValueError("请填写 1 至 60 字的模板名称。")
                normalized = conditions(payload.get("conditions"))
                if len(saved) >= 100 and not identifier:
                    raise ValueError("最多保存 100 个自定义模板，请先删除不需要的模板。")
                identifier = identifier or "custom-" + secrets.token_hex(8)
                saved = [item for item in saved if item["id"] != identifier]
                saved.append({"id": identifier, "name": name, "conditions": normalized})
            _atomic_write_json(self.support_root / "match-templates.json", saved)
            return self.match_templates()

    def save_registry(self, project: Path) -> None:
        registry = self.registry()
        resolved = str(project.resolve())
        projects = [resolved]
        projects.extend(item for item in registry["projects"] if item != resolved)
        _atomic_write_json(self.registry_path, {"projects": projects[:20]})

    def projects(self) -> list[dict[str, Any]]:
        candidates: list[Path] = []
        for raw in self.registry()["projects"]:
            candidates.append(Path(raw).expanduser())
        if self.data_root.exists():
            candidates.extend(
                path for path in self.data_root.iterdir() if path.is_dir()
            )

        summaries: list[dict[str, Any]] = []
        seen: set[str] = set()
        for candidate in candidates:
            try:
                resolved = candidate.resolve()
            except OSError:
                continue
            key = str(resolved)
            if key in seen or not resolved.is_dir():
                continue
            seen.add(key)
            summaries.append(self.project_summary(resolved))
        return sorted(
            summaries,
            key=lambda item: item.get("updated_at", ""),
            reverse=True,
        )

    def require_stopped(self):
        if self.live and self.live.active:
            raise ValueError("现场录像进行中，请先停止录像。")

    def live_session(self, identity):
        live = self.live
        if not live or live.project != self.current_project or live.session != identity:
            raise ValueError("现场录像已变化，请重新打开比赛。")
        return live

    def live_request(self, action, payload):
        from src import live_capture
        with self.lock:
            project = self.current_project
            if not project or str(project) != payload.get("project"):
                raise ValueError("当前比赛已变化，请重新打开比赛。")
            if action == "status":
                if not payload.get("session"):
                    if not self.live or self.live.project != project or not self.live.active:
                        return {"active": False, "custom_remote": (self.support_root / "remote-camera.json").is_file()}
                    return self.live.status()
                return self.live_session(payload["session"]).status()
            if action == "remote-finish":
                from src.remote_camera import RemoteCapture
                live = self.live_session(payload.get("session"))
                if not isinstance(live, RemoteCapture):
                    raise ValueError("手机尚未直连。")
                return live.direct_finish(payload.get("next"))
            if action == "stop":
                live = self.live_session(payload.get("session"))
        if action == "stop":
            return live.stop()
        if action == "devices":
            from src.live_devices import devices
            return devices(live_capture.binary())
        if action != "start":
            raise ValueError("现场操作无效。")
        if not self.live_start_lock.acquire(blocking=False):
            raise ValueError("正在连接视频源，请稍候。")
        try:
            self.require_stopped()
            executable = live_capture.binary()
            remote = payload.get("kind") == "remote"
            source = None if remote else live_capture.inputs(executable, payload)
            with self.lock:
                if self.current_project != project:
                    raise ValueError("当前比赛已变化，请重新打开比赛。")
                if self.job.get("running"):
                    raise ValueError("请等待当前生成任务结束。")
                if remote:
                    from src.remote_camera import RemoteCapture
                    self.live = RemoteCapture(project, executable, self.support_root,
                                              payload.get("provider", "cloudflare"), payload.get("offer"))
                else:
                    self.live = live_capture.LiveCapture(project, executable, source, payload["kind"] == "camera")
                return self.live.status()
        finally:
            self.live_start_lock.release()

    def create_project(self, display_name: str) -> dict[str, Any]:
        self.require_stopped()
        safe_name = _safe_component(display_name)
        prefix = datetime.now().strftime("%Y%m%d_%H%M%S")
        candidate = self.data_root / f"{prefix}_{safe_name}"
        suffix = 2
        while candidate.exists():
            candidate = self.data_root / f"{prefix}_{safe_name}_{suffix}"
            suffix += 1
        candidate.mkdir(parents=True)
        self._ensure_project(candidate, display_name=safe_name)
        self.activate(candidate)
        return self.project_summary(candidate)

    def activate(self, project: Path) -> dict[str, Any]:
        resolved = project.expanduser().resolve()
        if resolved != self.current_project:
            self.require_stopped()
        if not resolved.exists() or not resolved.is_dir():
            raise ValueError("选择的比赛文件夹不存在。")
        if _is_inside(resolved, APP_ROOT):
            raise ValueError("比赛数据不能放在软件安装目录内，请选择其他文件夹。")
        if resolved == self.data_root.resolve():
            raise ValueError("请选择一场具体比赛的文件夹，不能选择“JETT比赛数据”总目录。")
        if _is_inside(resolved, self.support_root):
            raise ValueError("比赛数据不能放在软件运行环境目录内，请选择其他文件夹。")
        engine_markers = (
            resolved / "main.py",
            resolved / "src",
            resolved / "templates",
            resolved / "tools",
        )
        if all(path.exists() for path in engine_markers):
            raise ValueError("这里是出数据程序目录，不是比赛项目；为保护旧系统，未写入任何文件。")
        existing_items = list(resolved.iterdir())
        is_existing_project = (_project_metadata(resolved)).is_file()
        if existing_items and not is_existing_project:
            return self.import_legacy_match(resolved)
        self._ensure_project(resolved)
        with self.lock:
            if resolved != self.current_project:
                self.require_stopped()
            self.current_project = resolved
        self.save_registry(resolved)
        return self.project_summary(resolved)

    def import_legacy_match(self, source: Path) -> dict[str, Any]:
        from src.legacy_import import discover
        detected = discover(source)
        with self.lock:
            if self.job.get("running"):
                raise ValueError("当前比赛正在生成结果，请完成后再打开其他比赛。")
            stat = source.stat()
            folder_identity = f"{stat.st_dev}:{stat.st_ino}"
            for summary in self.projects():
                prior = _read_json(_project_metadata(Path(summary["path"])), {})
                imported = prior.get("legacy_import", {})
                if imported.get("identity") == detected["identity"] and (imported.get("folder_identity") == folder_identity or imported.get("folder") == str(source)):
                    if prior.get("video_folder") == str(source):
                        return self.activate(Path(summary["path"]))
                    project = Path(summary["path"])
                    checked = []
                    for name, info in prior.get("video_imports", {}).items():
                        media = source / info["folder_relative"]
                        if not _is_inside(media, source) or not media.is_file() or _video_fingerprint(media) != info.get("sha256"):
                            raise ValueError("录像内容与原比赛不一致，请检查文件。")
                        checked.append((name, info, media))
                    for name, info, media in checked:
                        link = project / "videos" / name
                        if link.is_symlink():link.unlink();link.symlink_to(media)
                        info["source"] = str(media)
                    prior.update(video_folder=str(source), video_folder_identity=folder_identity)
                    prior["legacy_import"]["folder"] = str(source)
                    _atomic_write_json(_project_metadata(project), prior)
                    return self.activate(project)
            previous = self.current_project
            created = self.create_project(detected["metadata"]["matchName"])
            project = Path(created["path"])
            try:
                videos = _folder_videos(source)
                result = self.import_video_paths(project, videos, "reference")
                if result["errors"]:
                    raise ValueError("关联录像失败：" + "；".join(item["error"] for item in result["errors"]))
                config = detected["config"]
                doc = _read_json(_project_metadata(project), {})
                video_map = {}
                for name, info in doc.get("video_imports", {}).items():
                    info["folder_relative"] = str(Path(info["source"]).relative_to(source))
                    video_map[info["folder_relative"]] = "videos/" + name
                game = config.setdefault("game", {})
                if isinstance(game.get("period_to_video"), dict):
                    game["period_to_video"] = {str(k):video_map.get(str(v),v) for k,v in game["period_to_video"].items()}
                # Preserve exported time semantics, event rows, and original backups.
                _atomic_write_text(project / "events.csv", "\ufeff" + detected["csv"])
                _atomic_write_json(project / "events.json", _events_from_csv(detected["csv"]))
                _atomic_write_json(project / "match_config.json", config)
                (project / "imported").mkdir()
                for original, raw in [(detected["csv_path"],detected["csv_raw"]),(detected["config_path"],detected["config_raw"])]:
                    if original.read_bytes() != raw:
                        raise ValueError("导入期间 CSV 或 JSON 发生变化，请完成编辑后重试。")
                    (project / "imported" / original.name).write_bytes(raw)
                doc.update(name=detected["metadata"]["matchName"], storage_mode="library", video_folder=str(source), video_folder_identity=folder_identity,
                           match_metadata=detected["metadata"], roster_snapshot=detected["roster"], team_names=detected["names"],
                           legacy_import={"folder":str(source),"folder_identity":folder_identity,"identity":detected["identity"],"csv":detected["csv_path"].name,"config":detected["config_path"].name},
                           import_warnings=detected["warnings"], record_state={"current_quarter":1,"period_to_video":game.get("period_to_video",{}),"period_video_start_seconds":game.get("period_video_start_seconds",{})})
                if detected["rows"]:doc["completed_at"] = _now_iso()
                _atomic_write_json(_project_metadata(project), doc)
                return self.project_summary(project)
            except Exception:
                shutil.rmtree(project)
                self.current_project = previous
                registry = self.registry()
                registry["projects"] = [p for p in registry["projects"] if p != str(project)]
                _atomic_write_json(self.registry_path, registry)
                raise

    def select_match_folder(self, folder: Path, *, new_match: bool = False) -> dict[str, Any]:
        self.require_stopped()
        source = folder.expanduser().resolve()
        if not source.is_dir() or _is_inside(source, APP_ROOT) or _is_inside(source, self.support_root):
            raise ValueError("请选择保存这场比赛原视频的文件夹。")
        videos = _folder_videos(source)
        if not videos:
            raise ValueError("这个文件夹中没有视频，请选择已下载好比赛视频的文件夹。")
        with self.lock:
            if self.job.get("running"):
                raise ValueError("当前比赛正在生成结果，请完成后再切换比赛。")
            # Opening an old project remains compatible; new matches never write beside source videos.
            if not new_match and (_project_metadata(source).exists() or any(p.is_file() and p.suffix.lower()==".csv" for p in source.iterdir())):
                return self.activate(source)
            stat = source.stat()
            identity = f"{stat.st_dev}:{stat.st_ino}"
            if not new_match:
                for summary in self.projects():
                    project = Path(summary["path"])
                    doc = _read_json(_project_metadata(project), {})
                    if doc.get("storage_mode") != "library":
                        continue
                    if doc.get("video_folder_identity") != identity and doc.get("video_folder") != str(source):
                        continue
                    imports = doc.get("video_imports", {})
                    # Verify every file before changing any link, including after a folder rename.
                    resolved = []
                    for name, metadata in imports.items():
                        relative = metadata.get("folder_relative")
                        media = source / relative if relative else Path(metadata["source"])
                        if not _is_inside(media, source) or not media.is_file() or _video_fingerprint(media) != metadata.get("sha256"):
                            raise ValueError("视频与这场比赛原来关联的内容不一致，请从比赛库打开并检查视频。")
                        resolved.append((name, metadata, media))
                    for name, metadata, media in resolved:
                        link = project / "videos" / name
                        if link.is_symlink():
                            link.unlink()
                            link.symlink_to(media)
                        metadata["source"] = str(media)
                    doc.update(video_folder=str(source), video_folder_identity=identity)
                    _atomic_write_json(_project_metadata(project), doc)
                    return self.activate(project)
            previous_project = self.current_project
            created = self.create_project("未命名比赛")
            project = Path(created["path"])
            result = self.import_video_paths(project, videos, "reference")
            if result["errors"]:
                # Only this newly created, empty project is discarded on import failure.
                shutil.rmtree(project)
                self.current_project = previous_project
                raise ValueError("关联视频失败：" + "；".join(item["error"] for item in result["errors"]))
            doc = _read_json(_project_metadata(project), {})
            doc.update(storage_mode="library", video_folder=str(source), video_folder_identity=identity)
            for metadata in doc.get("video_imports", {}).values():
                metadata["folder_relative"] = str(Path(metadata["source"]).relative_to(source))
            _atomic_write_json(_project_metadata(project), doc)
            return self.project_summary(project)

    def _ensure_project(self, project: Path, display_name: str = "") -> None:
        if _read_json(_project_metadata(project), {}).get("storage_mode") == "folder":
            return
        for name in ("videos", "output", "logs"):
            (project / name).mkdir(parents=True, exist_ok=True)
        project_path = _project_metadata(project)
        existing = _read_json(project_path, {})
        if not isinstance(existing, dict):
            existing = {}
        now = _now_iso()
        existing.setdefault("schema_version", 1)
        existing.setdefault("project_id", project.name)
        existing.setdefault("name", display_name or project.name)
        existing.setdefault("created_at", now)
        existing["updated_at"] = existing.get("updated_at") or now
        files = existing.get("files")
        if not isinstance(files, dict):
            files = {}
        files.setdefault("events_csv", "events.csv")
        files.setdefault("events_json", "events.json")
        files.setdefault("match_config", "match_config.json")
        files.setdefault("videos", "videos")
        files.setdefault("output", "output/交付文件")
        files.setdefault("logs", "logs")
        existing["files"] = files
        events_csv_path = project / "events.csv"
        events_json_path = project / "events.json"
        if events_csv_path.exists() and not events_json_path.exists():
            try:
                csv_text = events_csv_path.read_text(encoding="utf-8-sig")
                _atomic_write_json(events_json_path, _events_from_csv(csv_text))
            except (OSError, UnicodeError, csv.Error):
                pass
        _atomic_write_json(project_path, existing)

    def home_summary(self, target: Path, doc: dict[str, Any]) -> dict[str, Any]:
        """Read recent-match labels without activation, audit, or writes."""
        if doc.get("sport") in {"football", "volleyball", "badminton", "tabletennis", "tennis"}:
            from src.sports_store import load, response
            try:
                stat = (target / "sport_state.json").stat()
                fingerprint = (stat.st_mtime_ns, stat.st_size)
                cache = getattr(self, "_sports_home_cache", {})
                cached = cache.get(str(target))
                value = cached[1] if cached and cached[0] == fingerprint else response(load(target))
                cache[str(target)] = (fingerprint, value)
                if len(cache) > 100: cache.pop(next(iter(cache)))
                self._sports_home_cache = cache
            except (OSError, ValueError, KeyError, TypeError):
                return {"sport":doc["sport"],"system_type":"friendly","match_date":"","event_count":None,
                        "scoreboard":[],"current_quarter":None,"recording_status":"saved"}
            report = value["analysis"]
            config = value["config"]
            recording_mode = config.get("recording_mode", "match")
            board = [{"team": team["name"], "points": report["display_score"][i]} for i, team in enumerate(report["teams"])]
            if recording_mode == "personal":
                board = [{"team": config["teams"]["A"]["players"][0], "points": report["display_score"][0]}]
            if recording_mode == "rotation":
                report = value["session_analysis"]
                board = [{"team": row["name"], "points":row["wins"]} for row in report["standings"]]
            return {"sport":doc["sport"], "recording_mode":recording_mode, "format":config["format"], "system_type":"friendly", "match_date":config.get("date", ""),
                    "event_count":report["event_count"], "scoreboard":board,
                    "current_quarter":None, "recording_status":"completed" if value["activity_closed"] else "in_progress"}
        draft = _read_json(target / ".jett" / "draft.json", {})
        draft = draft if isinstance(draft, dict) else {}
        config = draft.get("match_config") or _read_json(target / "match_config.json", {})
        config = config if isinstance(config, dict) else {}
        metadata = draft.get("metadata") or doc.get("match_metadata") or {}
        metadata = metadata if isinstance(metadata, dict) else {}
        game = config.get("game") or {}
        game = game if isinstance(game, dict) else {}
        mode = str(metadata.get("systemType") or game.get("recording_scope") or "")
        if mode not in {"personal", "friendly", "pickup"}:
            match_mode = str(config.get("match_mode") or game.get("match_mode") or "")
            if match_mode in {"run", "pickup", "multi_team", "multi-team", "ball_run", "open_run"}:
                mode = "pickup"
            elif game.get("team_b_name"):
                mode = "friendly"
            else:
                mode = ""
        count = None
        home_events = []
        try:
            if isinstance(draft.get("events_csv"), str):
                home_events = _events_from_csv(draft["events_csv"])
                count = len(home_events)
            elif (target / "events.csv").is_file():
                raw = (target / "events.csv").read_bytes()
                for encoding in ("utf-8-sig", "gb18030"):
                    try:
                        home_events = _events_from_csv(raw.decode(encoding))
                        count = len(home_events)
                        break
                    except UnicodeDecodeError:
                        continue
        except (OSError, ValueError, TypeError, csv.Error):
            pass
        # Reuse counting-stat attribution without activating or auditing matches.
        scoreboard = []
        court_marks = []
        if home_events:
            fingerprint = json.dumps([home_events, config, doc.get("roster_snapshot"), doc.get("team_names")], sort_keys=True, ensure_ascii=False)
            cache = getattr(self, "_home_score_cache", {})
            cached = cache.get(str(target))
            if cached and cached[0] == fingerprint:
                scoreboard, court_marks = cached[1:]
            else:
                try:
                    import pandas as pd
                    from src.image_generator import SHOT_X_COLUMNS, SHOT_Y_COLUMNS, _team_shots
                    from src.stats_engine import compute_stats
                    from src.project_roster import normalize_project_roster
                    counting_config = dict(config, match_mode="run")
                    # Some imported games store positions in separate CSV columns.
                    shot_columns = [key for key in SHOT_X_COLUMNS + SHOT_Y_COLUMNS if key in home_events[0]]
                    frame = pd.DataFrame(home_events, columns=EVENT_COLUMNS + shot_columns).fillna("")
                    frame.insert(0, "source_row_index", range(1, len(frame) + 1))
                    result = compute_stats(frame, counting_config, roster_players=normalize_project_roster(doc, config))
                    scoreboard = [{"team": str(row["球队名"]), "points": int(row["得分"])} for _, row in result.team_stats.iterrows()]
                except (ValueError, KeyError, TypeError):
                    scoreboard = []
                if 0 < len(scoreboard) <= 6:
                    # Render the library thumbnail from the same field goals as the
                    # report. Opening a preview here would also run a data audit.
                    try:
                        court_marks = [
                            [index, shot["x"], shot["y"]]
                            for index, team in enumerate(scoreboard)
                            for shot in _team_shots(team["team"], result.raw_events, config)
                            if shot["made"] and 0 <= shot["x"] <= 100 and 0 <= shot["y"] <= 100
                        ]
                    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
                        # Legacy coordinates are optional, including on scored games.
                        court_marks = []
                cache[str(target)] = (fingerprint, scoreboard, court_marks)
                if len(cache) > 100:
                    cache.pop(next(iter(cache)))
                self._home_score_cache = cache
        record = draft.get("record_state") or doc.get("record_state") or {}
        record = record if isinstance(record, dict) else {}
        return {
            "system_type": mode,
            "match_date": str(metadata.get("matchDate") or game.get("date") or ""),
            "event_count": count,
            "scoreboard": scoreboard,
            "court_marks": court_marks,
            "current_quarter": record.get("current_quarter"),
            "recording_status": "in_progress" if draft else "completed" if doc.get("completed_at") else "saved" if count is not None else "ready",
        }

    def project_summary(self, project: Path | None = None) -> dict[str, Any]:
        target = project or self.current_project
        if target is None:
            return {
                "active": False,
                "path": "",
                "name": "",
                "has_events": False,
                "has_events_json": False,
                "has_config": False,
                "videos": [],
                "result_path": "",
                "source_game_id": "",
                "updated_at": "",
            }
        doc = _read_json(_project_metadata(target), {})
        if not isinstance(doc, dict):
            doc = {}
        video_paths: list[Path] = []
        videos_dir = target / "videos"
        if videos_dir.exists():
            video_paths.extend(
                path
                for path in videos_dir.iterdir()
                if (path.is_file() or path.is_symlink()) and path.suffix.lower() in VIDEO_EXTENSIONS
            )
        video_paths.extend(
            path
            for path in target.iterdir()
            if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS
        )
        linked = media_references(target,doc)
        for alias in linked:
            virtual=target/alias
            if virtual not in video_paths:video_paths.append(virtual)
        videos = [
            {
                "name": path.name,
                "relative_path": path.relative_to(target).as_posix(),
                "size": resolve_media(target,path).stat().st_size if resolve_media(target,path).is_file() else 0,
                "available": resolve_media(target,path).is_file(),
                "storage": "reference" if path.is_symlink() or path.relative_to(target).as_posix() in linked else "copy",
                "source_path": str(resolve_media(target,path).resolve()) if path.is_symlink() or path.relative_to(target).as_posix() in linked else "",
            }
            for path in sorted(set(video_paths), key=lambda item: item.name)
        ]
        direct = doc.get("storage_mode") == "folder"
        if direct:
            videos = [{"name": str(path.relative_to(target)), "relative_path": path.relative_to(target).as_posix(),
                       "size": path.stat().st_size if path.is_file() else 0, "available": path.is_file(),
                       "storage": "reference", "source_path": str(path)} for path in _folder_videos(target)]
        result = target / "output" / "交付文件"
        if doc.get("result_path"):
            result = target / doc["result_path"]
        return {
            "active": target == self.current_project,
            "sport": doc.get("sport", "basketball"),
            "path": str(target),
            "name": str(doc.get("name") or target.name),
            "storage_mode": doc.get("storage_mode", "project"),
            "legacy_imported": bool(doc.get("legacy_import")),
            "import_warnings": doc.get("import_warnings", []),
            "video_folder": doc.get("video_folder", str(target) if direct else ""),
            "project_id": doc.get("project_id", target.name),
            "audit_revision": doc.get("audit_revision", ""),
            "results_stale": bool(doc.get("results_stale", False)),
            **self.home_summary(target, doc),
            "folder_mode": direct,
            "has_draft": (target / ".jett" / "draft.json").exists(),
            "has_events": (target / "events.csv").is_file(),
            "has_events_json": (target / "events.json").is_file(),
            "has_config": (target / "match_config.json").is_file(),
            "videos": videos,
            "result_path": str(result) if result.exists() else "",
            "source_game_id": str(doc.get("source_game_id") or ""),
            "updated_at": str(doc.get("updated_at") or ""),
        }

    def sync(self, payload: dict[str, Any], *, finalize: bool = False) -> dict[str, Any]:
        from src.sports_store import supported
        from src.data_audit import recover
        with self.lock:
            if finalize:
                self.require_stopped()
            if self.current_project and supported(self.current_project):
                raise ValueError("这场比赛使用专项运动记录，请先回到对应记录页。")
            if self.current_project: recover(self.current_project)
            return self._sync_locked(payload, finalize=finalize)

    def _sync_locked(self, payload: dict[str, Any], *, finalize: bool = False) -> dict[str, Any]:
        project = self.current_project
        if project is None:
            raise ValueError("请先创建或选择比赛项目。")
        if payload.get("project") and payload["project"] != str(project):
            raise ValueError("当前比赛已变化，请重新打开这场比赛后再保存。")

        events_csv = payload.get("events_csv")
        match_config = payload.get("match_config")
        if not isinstance(events_csv, str):
            raise ValueError("记录系统没有提供可保存的 CSV。")
        if not isinstance(match_config, dict):
            raise ValueError("记录系统没有提供有效的比赛 JSON。")
        from src.project_conditions import merge_config
        draft_before = _read_json(project / ".jett" / "draft.json", {})
        existing_config = draft_before.get("match_config") or _read_json(project / "match_config.json", {})
        match_config = merge_config(existing_config, match_config)
        match_config.setdefault("output", {})["language"] = self.settings()["language"]
        payload = dict(payload, match_config=match_config)

        header = next(csv.reader(io.StringIO(events_csv.lstrip("\ufeff"))), [])
        if normalize_event_columns(header) != EVENT_COLUMNS:
            raise ValueError("CSV 表头不符合现有出数据系统要求。")
        project_path = _project_metadata(project)
        doc = _read_json(project_path, {})
        if not isinstance(doc, dict):
            doc = {}
        direct = doc.get("storage_mode") == "folder"
        if str(payload.get("audit_revision") or "") != str(doc.get("audit_revision") or ""):
            raise ValueError("记录版本已有修复，请刷新后继续，旧草稿不能覆盖修复结果。")
        snapshot_path = project / ".jett" / "creation_conditions.json"
        if not snapshot_path.exists():
            was_existing = bool(existing_config or doc.get("legacy_import") or doc.get("source_game_id"))
            _atomic_write_json(snapshot_path, {"origin":"existing" if was_existing else "creation",
                "saved_at":_now_iso(), "metadata":payload.get("metadata") or {}, "match_config":match_config})
        if direct and not finalize:
            _atomic_write_json(project / ".jett" / "draft.json", payload)
        else:
            _atomic_write_text(project / "events.csv", "\ufeff" + events_csv.lstrip("\ufeff"))
            _atomic_write_json(project / "events.json", _localized_event_records(events_csv, self.settings()["language"]))
            _atomic_write_json(project / "match_config.json", match_config)
            if direct:
                (project / ".jett" / "draft.json").unlink(missing_ok=True)
            if finalize:
                doc["completed_at"] = _now_iso()
        metadata = payload.get("metadata")
        roster = payload.get("roster")
        record_state = payload.get("record_state")
        doc["schema_version"] = 1
        doc["project_id"] = str(doc.get("project_id") or project.name)
        doc["name"] = str(
            (metadata or {}).get("matchName")
            or (metadata or {}).get("pickupName")
            or doc.get("name")
            or project.name
        )
        doc["source_game_id"] = str(payload.get("game_id") or "")
        doc["updated_at"] = _now_iso()
        if isinstance(metadata, dict):
            doc["match_metadata"] = merge_config(doc.get("match_metadata"), metadata)
        if isinstance(roster, dict):
            doc["roster_snapshot"] = roster
            doc["team_names"] = _project_team_names(metadata, match_config, roster)
        if isinstance(record_state, dict):
            doc["record_state"] = record_state
        if doc.get("result_data_version"):
            from src.data_audit import version
            rows = [[r.get(c, "") for c in EVENT_COLUMNS] for r in _events_from_csv(events_csv)]
            doc["results_stale"] = version(rows, match_config) != doc["result_data_version"]
        doc.setdefault("created_at", doc["updated_at"])
        files = doc.get("files")
        if not isinstance(files, dict):
            files = {}
        files.setdefault("events_csv", "events.csv")
        files.setdefault("events_json", "events.json")
        files.setdefault("match_config", "match_config.json")
        files.setdefault("videos", "videos")
        files.setdefault("output", "output/交付文件")
        files.setdefault("logs", "logs")
        doc["files"] = files
        _atomic_write_json(project_path, doc)
        self.save_registry(project)
        return self.project_summary(project)

    def audit(self, payload=None):
        from src.audit_service import review
        return review(self, payload)

    def team_branding(self, payload=None):
        from src.team_branding import response, mutate
        with self.lock:
            project = self.current_project
            if project is None:
                raise ValueError("请先创建或选择比赛项目。")
            if payload is not None and str(project) != payload.get("project"):
                raise ValueError("当前比赛已切换，请重新打开队标设置。")
            from src.sports_store import supported, load
            if supported(project):
                names = {key:team["name"] for key,team in load(project)["config"]["teams"].items()}
                return mutate(project, self.support_root, names, payload) if payload is not None else response(project, self.support_root, names)
            content = self._project_content_locked()
            document = content["project_json"]
            names = _project_team_names(document.get("match_metadata"), content["match_config"], document.get("roster_snapshot", {}))
            metadata = document.get("match_metadata", {}) or {}
            count = 1 if self.project_summary(project).get("system_type") == "personal" else int(metadata.get("teamCount") or 2)
            names = {k:v for k,v in names.items() if k in "ABCDEF"[:max(1,min(6,count))]}
            if payload is not None:
                return mutate(project, self.support_root, names, payload)
            return response(project, self.support_root, names)

    def choose_team_logo(self, payload):
        expected = str(payload.get("project") or "")
        with self.lock:
            project = self.current_project
            if project is None or str(project) != expected:
                raise ValueError("当前比赛已切换，请重新打开队标设置。")
        # Keep the state lock free while the user is choosing a file.
        chosen = _choose_logo_file()
        with self.lock:
            if self.current_project != project:
                raise ValueError("当前比赛已切换，请重新打开队标设置。")
        if chosen is None:
            return {"cancelled": True}
        mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".svg": "image/svg+xml"}.get(chosen.suffix.lower())
        if not mime:
            raise ValueError("图片无法读取，请使用 PNG、JPG 或 SVG。")
        with chosen.open("rb") as source:
            raw = source.read(10 * 1024 * 1024 + 1)
        if len(raw) > 10 * 1024 * 1024:
            raise ValueError("队标文件过大，请选择 10 MB 以内的图片。")
        return {"name": chosen.name, "data_url": "data:" + mime + ";base64," + base64.b64encode(raw).decode("ascii")}

    def chart_gallery(self, expected=""):
        from src.chart_gallery import fingerprint, listing
        with self.lock:
            project = self.current_project
            if project is None or (expected and expected != str(project)):
                raise ValueError("当前比赛已变化，请重新打开图库。")
            return listing(project, fingerprint(project, self.settings(), APP_ROOT))

    def chart_file(self, expected, identity, key):
        from src.chart_gallery import selected
        with self.lock:
            if not self.current_project or str(self.current_project) != expected:
                raise ValueError("当前比赛已变化，请重新打开图库。")
            return selected(self.current_project, [identity], key)[0][1]

    def export_charts(self, payload, destination):
        from src.chart_gallery import export, fingerprint
        with self.lock:
            project = self.current_project
            if not project or str(project) != payload.get("project"):
                raise ValueError("当前比赛已变化，请重新打开图库。")
            if payload.get("allow_stale") is not True and fingerprint(project, self.settings(), APP_ROOT) != payload.get("key"):
                raise ValueError("数据、风格或队标已变化，请更新图表后下载。")
            # Even an explicitly requested older rendering must match the
            # gallery key and image IDs that were actually shown to the user.
            result = export(project, payload.get("ids"), payload.get("key"), destination, payload.get("archive", True) is not False)
            receipt = secrets.token_urlsafe(16)
            self._last_chart_download = (project, receipt, Path(result["path"]))
            return {**result, "receipt": receipt}

    def show_chart_download(self, payload):
        # The browser can only reveal the last successful export. Never open
        # an arbitrary path from a request or launch a downloaded file.
        with self.lock:
            saved = getattr(self, "_last_chart_download", None)
            if not saved or saved[0] != self.current_project or payload.get("project") != str(saved[0]) or payload.get("receipt") != saved[1]:
                raise ValueError("无法打开下载位置，请检查文件是否已移动。")
            path = saved[2]
        if not path.exists() or path.resolve() != path:
            raise ValueError("无法打开下载位置，请检查文件是否已移动。")
        folder = path if path.is_dir() else path.parent
        if sys.platform == "darwin":
            args = ["open", str(folder)] if path.is_dir() else ["open", "-R", str(path)]
            if subprocess.run(args, capture_output=True).returncode:
                raise ValueError("无法打开下载位置，请检查文件是否已移动。")
        elif os.name == "nt":
            os.startfile(str(folder))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(folder)])
        return {"path": str(folder)}

    def export_match_file(self, payload, destination):
        with self.lock:
            files = self.project_files(str(payload.get("project") or ""))
            kind = payload.get("kind")
            if kind not in {"csv", "json"}: raise ValueError("请选择 CSV 或 JSON 文件。")
            destination = Path(destination).resolve()
            if not destination.is_dir(): raise ValueError("请选择有效的保存文件夹。")
            source = files[kind]
            target = destination / source["name"]
            # Never replace a pre-existing unrelated file, including original inputs.
            if target.exists():
                stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                target = destination / (target.stem + "_" + stamp + target.suffix)
            _atomic_write_text(target, ("\ufeff" if kind == "csv" else "") + source["text"].lstrip("\ufeff"))
            return {"path":str(target), "name":target.name}

    def project_files(self, expected=""):
        from src.project_conditions import compare_conditions
        with self.lock:
            if self.current_project is None or (expected and expected != str(self.current_project)):
                raise ValueError("当前比赛已变化，请重新打开比赛文件。")
            content = self._project_content_locked()
            project = self.current_project
            snapshot = _read_json(project / ".jett" / "creation_conditions.json", {})
            metadata = content["project_json"].get("match_metadata", {})
            config = content["match_config"]
            draft = (project / ".jett" / "draft.json").is_file()
            return {"project":str(project),"name":content["project"]["name"],"draft":draft,
                    "csv":{"name":"events.csv","path":str(project / "events.csv"),"text":content["events_csv"]},
                    "json":{"name":"match_config.json","path":str(project / "match_config.json"),
                            "text":json.dumps(config,ensure_ascii=False,indent=2)},
                    "metadata":metadata,"conditions":compare_conditions(snapshot,config,metadata),
                    "initial_config":snapshot.get("match_config")}

    def project_content(self) -> dict[str, Any]:
        with self.lock:
            return self._project_content_locked()

    def _project_content_locked(self) -> dict[str, Any]:
        from src.sports_store import supported
        if self.current_project and supported(self.current_project):
            raise ValueError("请在对应运动的记录页查看比赛文件，避免使用篮球规则处理这场比赛。")
        from src.data_audit import recover
        if self.current_project: recover(self.current_project)
        with self.lock:
            project = self.current_project
        if project is None:
            raise ValueError("请先创建或选择比赛项目。")
        events_path = project / "events.csv"
        config_path = project / "match_config.json"
        events_json_path = project / "events.json"
        events_csv = ""
        if events_path.exists():
            raw = events_path.read_bytes()
            for encoding in ("utf-8-sig", "utf-8", "gb18030"):
                try:
                    events_csv = raw.decode(encoding)
                    break
                except UnicodeDecodeError:
                    continue
        config = _read_json(config_path, {}) if config_path.exists() else {}
        draft = _read_json(project / ".jett" / "draft.json", {})
        if draft:
            events_csv = draft.get("events_csv", events_csv)
            config = draft.get("match_config", config)
        event_rows = _events_from_csv(events_csv) if events_csv else []
        from src.game_clock import legacy_video_targets, reconcile_bindings, enabled as clock_enabled
        arrays = [[row.get(c, "") for c in EVENT_COLUMNS] for row in event_rows]
        document = _read_json(_project_metadata(project), {})
        targets = legacy_video_targets(project, arrays, config, document)
        config = reconcile_bindings(config, arrays, targets)
        if clock_enabled(config):
            config["game"]["stats_time_basis"] = "video_estimated"
        return {
            "legacy_video_targets": targets,
            "events_csv": events_csv,
            "events_json": (
                _canonical_event_records(_read_json(events_json_path, []))
                if events_json_path.exists() and not draft
                else event_rows
            ),
            "events": [
                [
                    row.get("Team", ""),
                    row.get("Player", ""),
                    row.get("Time", ""),
                    row.get("Event", ""),
                    row.get("Info", ""),
                    row.get("Object", ""),
                    row.get("Description", ""),
                ]
                for row in event_rows
            ],
            "match_config": config if isinstance(config, dict) else {},
            "project": self.project_summary(project),
            "project_json": _read_json(_project_metadata(project), {}),
        }

    def preview(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        with self.lock:
            return self._preview_locked(payload)

    def _preview_locked(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        from src.sports_store import supported
        if self.current_project and supported(self.current_project):
            raise ValueError("请在专项运动记录页预览数据。")
        from src.match_preview import build_preview
        if payload is None:
            content = self.project_content()
            reviewed = self.audit()
            content = self.project_content()
            result = build_preview(content["events"], content["match_config"], content["project_json"])
            result["audit"] = reviewed["audit"]
        else:
            with self.lock:
                project = self.current_project
            if project is None or str(project) != payload.get("project"):
                raise ValueError("当前比赛已切换，请重新打开预览。")
            document = _read_json(_project_metadata(project), {})
            document["roster_snapshot"] = payload.get("roster", {})
            document["team_names"] = payload.get("team_names", {})
            document["match_metadata"] = payload.get("metadata", {})
            from src.data_audit import version
            content = self.project_content()
            if version(payload.get("events"), payload.get("config")) != version(content["events"], content["match_config"]):
                raise ValueError("请先保存最新记录后重新预览。")
            reviewed = self.audit({"project":str(project)})
            result = build_preview(reviewed["events"], reviewed["config"], document)
            result["audit"] = reviewed["audit"]
        result["review_notes"] = self.review_notes()["notes"]
        return result

    def review_notes(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        # Review annotations are deliberately separate from event CSV/JSON and stats.
        with self.lock:
            project = self.current_project
            if project is None:
                raise ValueError("请先创建或选择比赛项目。")
            path = project / ".jett" / "review-notes.json"
            if payload is not None:
                if Path(str(payload.get("project") or "")).resolve() != project.resolve():
                    raise ValueError("当前比赛已切换，请重新打开标注。")
                notes = payload.get("notes")
                if not isinstance(notes, list) or len(notes) > 10000:
                    raise ValueError("标注列表无效。")
                normalized = []
                ids = set()
                for note in notes:
                    if not isinstance(note, dict):
                        raise ValueError("标注内容无效。")
                    try:
                        start, end = float(note["start"]), float(note["end"])
                        period = int(note["period"])
                    except (KeyError, TypeError, ValueError, OverflowError):
                        raise ValueError("标注时间无效。") from None
                    if not (0 <= start <= end < float("inf")) or period < 1:
                        raise ValueError("标注时间无效。")
                    identity = str(note.get("id") or "")
                    if not identity or identity in ids:
                        raise ValueError("标注编号无效。")
                    ids.add(identity)
                    normalized.append({"id": identity, "period": period,
                                       "video": str(note.get("video") or ""),
                                       "start": start, "end": end,
                                       "note": str(note.get("note") or "")})
                _atomic_write_json(path, {"schema_version": 1, "notes": normalized})
            data = _read_json(path, {})
            return {"project": str(project), "notes": data.get("notes", [])}

    def import_video(
        self, source, content_length: int, raw_filename: str,
    ) -> dict[str, Any]:
        if not self.video_import_lock.acquire(blocking=False):
            raise ValueError("已有视频正在导入，请稍候。")
        try:
            return self._import_video(source, content_length, raw_filename)
        finally:
            self.video_import_lock.release()

    def _import_video(
        self,
        source,
        content_length: int,
        raw_filename: str,
    ) -> dict[str, Any]:
        with self.lock:
            project = self.current_project
        if project is None:
            raise ValueError("请先创建或选择比赛项目。")
        filename = _safe_component(unquote(raw_filename), fallback="video.mp4")
        extension = Path(filename).suffix.lower()
        if extension not in VIDEO_EXTENSIONS:
            raise ValueError("只支持 MP4、MOV、M4V、MKV 视频。")
        target = project / "videos" / filename
        stem = target.stem
        suffix = target.suffix
        index = 2
        while target.exists() or target.is_symlink() or target.name in _read_json(_project_metadata(project),{}).get("video_imports",{}):
            target = target.with_name(f"{stem}_{index}{suffix}")
            index += 1
        temporary = target.with_suffix(target.suffix + ".part")
        remaining = content_length
        try:
            with temporary.open("wb") as output:
                while remaining > 0:
                    chunk = source.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise ValueError("视频上传中断，请重试。")
                    output.write(chunk)
                    remaining -= len(chunk)
            temporary.replace(target)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise
        self._touch_project(project)
        return {
            "name": target.name,
            "relative_path": f"videos/{target.name}",
            "size": target.stat().st_size,
            "project": self.project_summary(project),
        }

    def choose_videos(self, kind: str, mode: str, expected_project: str) -> dict[str, Any]:
        if kind not in {"files", "folder"} or mode not in {"copy", "reference"}:
            raise ValueError("请选择有效的导入方式。")
        with self.lock:
            project = self.current_project
        if project is None or str(project) != expected_project:
            raise ValueError("当前比赛已变化，请刷新后重新导入。")
        if not self.video_import_lock.acquire(blocking=False):
            raise ValueError("已有视频正在导入，请稍候。")
        try:
            selected = _choose_video_sources(kind)
            if selected is None:
                return {"cancelled": True, "project": self.project_summary(project)}
            sources = selected
            if kind == "folder":
                sources = []
                for root, dirs, files in os.walk(selected[0], followlinks=False):
                    dirs[:] = sorted(d for d in dirs if not d.startswith("."))
                    sources.extend(
                        Path(root) / name for name in sorted(files)
                        if not name.startswith(".") and Path(name).suffix.lower() in VIDEO_EXTENSIONS
                    )
            return self.import_video_paths(project, sources, mode)
        finally:
            self.video_import_lock.release()

    def import_video_paths(self, project: Path, sources: list[Path], mode: str) -> dict[str, Any]:
        if mode not in {"copy", "reference"}:
            raise ValueError("请选择有效的导入方式。")
        imported, skipped, errors = [], [], []
        for raw_source in sources:
            temporary = None
            try:
                source = raw_source.expanduser().resolve(strict=True)
                if not source.is_file() or source.suffix.lower() not in VIDEO_EXTENSIONS:
                    raise ValueError("仅支持 MP4、MOV、M4V、MKV 视频。")
                stat = source.stat()
                with self.lock:
                    doc = _read_json(_project_metadata(project), {})
                    imports = doc.get("video_imports", {})
                # Re-selecting an unchanged source should not fill the disk with copies.
                duplicate = next((name for name,info in imports.items() if info.get("source")==str(source) and info.get("mode")==mode and info.get("size")==stat.st_size and info.get("mtime_ns")==stat.st_mtime_ns),None)
                for existing in (project / "videos").iterdir():
                    if not existing.is_file():
                        continue
                    metadata = imports.get(existing.name, {})
                    if (existing.samefile(source) and (mode == "reference" or not existing.is_symlink())) or (
                        metadata.get("source") == str(source)
                        and metadata.get("size") == stat.st_size
                        and metadata.get("mtime_ns") == stat.st_mtime_ns
                        and metadata.get("mode") == mode
                    ):
                        duplicate = existing.name
                        break
                if duplicate:
                    skipped.append(duplicate)
                    continue
                target = project / "videos" / _safe_component(source.name)
                stem, suffix, index = target.stem, target.suffix, 2
                while target.exists() or target.is_symlink() or target.name in imports:
                    target = target.with_name(f"{stem}_{index}{suffix}")
                    index += 1
                if mode == "reference":
                    if sys.platform != "win32":target.symlink_to(source)
                else:
                    temporary = target.with_name(f".{target.name}.{secrets.token_hex(6)}.part")
                    shutil.copyfile(source, temporary)
                    after = source.stat()
                    if after.st_size != stat.st_size or after.st_mtime_ns != stat.st_mtime_ns:
                        raise ValueError("视频仍在下载或被修改，请下载完成后重试。")
                    temporary.replace(target)
                with self.lock:
                    doc = _read_json(_project_metadata(project), {})
                    doc.setdefault("video_imports", {})[target.name] = {
                        "source": str(source), "size": stat.st_size,
                        "mtime_ns": stat.st_mtime_ns, "mode": mode,
                        "sha256": _video_fingerprint(source) if mode == "reference" else _video_fingerprint(target),
                    }
                    doc["updated_at"] = _now_iso()
                    _atomic_write_json(_project_metadata(project), doc)
                imported.append(target.name)
            except (OSError, ValueError) as exc:
                errors.append({"name": raw_source.name, "error": str(exc)})
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
        return {
            "cancelled": False, "imported": imported, "skipped": skipped,
            "errors": errors, "project": self.project_summary(project),
        }

    def video_path(self, relative_path: str, expected_project: str) -> Path:
        with self.lock:
            project = self.current_project
        if project is None or str(project) != expected_project:
            raise ValueError("当前比赛已变化，请重新选择视频。")
        videos = self.project_summary(project)["videos"]
        if not any(item["relative_path"] == relative_path for item in videos):
            raise ValueError("该视频不在当前比赛资料中。")
        path = resolve_media(project,project / relative_path)
        if not path.is_file():
            raise ValueError("原视频已移动、删除或所在磁盘未连接，请恢复原位置后重试。")
        return path

    def _touch_project(self, project: Path) -> None:
        project_path = _project_metadata(project)
        doc = _read_json(project_path, {})
        if not isinstance(doc, dict):
            doc = {}
        doc["updated_at"] = _now_iso()
        _atomic_write_json(project_path, doc)

    def dependency_status(self) -> dict[str, Any]:
        packages = {
            name: importlib.util.find_spec(name) is not None
            for name in ("pandas", "openpyxl", "imageio_ffmpeg")
        }
        node_candidates = [
            os.environ.get("JETT_NODE"),
            shutil.which("node"),
        ]
        node, node_detail = _working_binary(
            node_candidates,
            version_args=("--version",),
        )
        playwright_candidates = [
            Path(os.environ["JETT_NODE_MODULES"]).expanduser() / "playwright"
            if os.environ.get("JETT_NODE_MODULES")
            else None,
            APP_ROOT / "node_modules" / "playwright",
        ]
        playwright = next(
            (str(path) for path in playwright_candidates if path and path.exists()),
            "",
        )
        chromium_roots = []
        configured_browsers = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "").strip()
        if configured_browsers and configured_browsers != "0":
            chromium_roots.append(Path(configured_browsers).expanduser())
        chromium = ""
        executable_names = {
            "chrome-headless-shell",
            "headless_shell",
            "chrome",
            "Chromium",
            "Google Chrome for Testing",
            "chrome.exe", "headless_shell.exe", "chrome-headless-shell.exe",
        }
        for chromium_root in chromium_roots:
            if not chromium_root.exists():
                continue
            for candidate in chromium_root.rglob("*"):
                if (
                    candidate.is_file()
                    and candidate.name in executable_names
                    and os.access(candidate, os.X_OK)
                ):
                    chromium = str(candidate)
                    break
            if chromium:
                break

        imageio_ffmpeg_path = ""
        if packages["imageio_ffmpeg"]:
            try:
                import imageio_ffmpeg  # type: ignore

                imageio_ffmpeg_path = str(imageio_ffmpeg.get_ffmpeg_exe())
            except Exception:
                imageio_ffmpeg_path = ""
        ffmpeg, ffmpeg_detail = _working_binary(
            [
                os.environ.get("JETT_FFMPEG"),
                shutil.which("ffmpeg"),
                str(Path.home() / ".local" / "bin" / "ffmpeg"),
                "/opt/homebrew/bin/ffmpeg",
                "/usr/local/bin/ffmpeg",
                imageio_ffmpeg_path,
            ]
        )
        ffprobe, ffprobe_detail = _working_binary(
            [
                os.environ.get("JETT_FFPROBE"),
                shutil.which("ffprobe"),
                str(Path.home() / ".local" / "bin" / "ffprobe"),
                "/opt/homebrew/bin/ffprobe",
                "/usr/local/bin/ffprobe",
                ffmpeg,
            ]
        )
        return {
            "python": {
                "ok": sys.version_info >= (3, 10),
                "version": platform.python_version(),
                "path": sys.executable,
            },
            "python_packages": {
                "ok": all(packages.values()),
                "items": packages,
            },
            "ffmpeg": {
                "ok": bool(ffmpeg),
                "path": ffmpeg,
                "detail": ffmpeg_detail,
            },
            "ffprobe": {
                "ok": bool(ffprobe),
                "path": ffprobe,
                "detail": ffprobe_detail,
            },
            "node": {"ok": bool(node), "path": node, "detail": node_detail},
            "playwright": {"ok": bool(playwright), "path": playwright},
            "chromium": {"ok": bool(chromium), "path": chromium},
        }

    def start_generation(self, options: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            self.require_stopped()
            return self._start_generation_locked(options)

    def sports_project(self, expected: str = "") -> Path:
        from src.sports_store import supported
        project = self.current_project
        if project is None or (expected and expected != str(project)) or not supported(project):
            raise ValueError("当前运动比赛已变化，请重新打开。")
        return project

    def sports_response(self, expected: str = "") -> dict[str, Any]:
        from src.sports_store import load, response
        from src.sports_outputs import listing
        with self.lock:
            project = self.sports_project(expected)
            value = response(load(project))
            return {**value, "project": self.project_summary(project), "outputs": listing(project, value["data_revision"]), "job": self.job_snapshot()}

    def create_sports_project(self, payload: dict[str, Any]) -> dict[str, Any]:
        from src.sports import validate_config
        from src.sports_store import create
        config = validate_config(payload)
        with self.lock:
            if self.job.get("running"): raise ValueError("请等待当前生成任务结束。")
            summary = self.create_project(config["name"])
            project = Path(summary["path"]).resolve()
            create(project, config)
            doc = _read_json(_project_metadata(project), {})
            doc.update(sport=config["sport"], team_names={k:v["name"] for k,v in config["teams"].items()}, match_metadata={"sport":config["sport"],"systemType":"friendly","matchName":config["name"]})
            _atomic_write_json(_project_metadata(project), doc)
            return self.sports_response(str(project))

    def mutate_sports(self, payload: dict[str, Any]) -> dict[str, Any]:
        from src.sports_store import mutate
        with self.lock:
            project = self.sports_project(str(payload.get("project") or ""))
            mutate(project, payload, [v["relative_path"] for v in self.project_summary(project)["videos"]])
            self._touch_project(project)
            return self.sports_response(str(project))

    def start_sports_export(self, payload: dict[str, Any]) -> dict[str, Any]:
        from src.sports_store import load
        from src.sports_outputs import reports, highlights, publish
        with self.lock:
            self.require_stopped()
            project = self.sports_project(str(payload.get("project") or ""))
            if self.job.get("running"): raise ValueError("当前已有生成任务，请稍候。")
            charts, clips = payload.get("charts", True), payload.get("clips", False)
            if not isinstance(charts, bool) or not isinstance(clips, bool) or not (charts or clips): raise ValueError("请选择图表或集锦。")
            data = load(project)
            if payload.get("revision") != data["revision"]: raise ValueError("记录已变化，请刷新后生成。")
            available = {v["relative_path"]: self.video_path(v["relative_path"],str(project)) for v in self.project_summary(project)["videos"] if v.get("available")}
            if clips and not any(e.get("video") in available and not e.get("deleted") for e in data["events"]):
                raise ValueError("集锦需要带录像定位的事件；可取消集锦，仅生成图表。")
            settings = self.settings()
            self.job = {"running":True,"status":"running","message":"正在本机生成运动数据…","log":[],"result_path":"","return_code":None,"project_path":str(project)}
        def work():
            try:
                items = reports(project,data,settings) if charts else []
                if clips: items += highlights(project,data,lambda name:available[name])
                publish(project,data,items)
                with self.lock:self.job.update(running=False,status="success",message="生成完成，可选择保存图表和集锦。",return_code=0)
            except Exception as exc:
                with self.lock:self.job.update(running=False,status="error",message=str(exc),return_code=1)
        threading.Thread(target=work,daemon=True).start()
        return self.job_snapshot()

    def _start_generation_locked(self, options: dict[str, Any]) -> dict[str, Any]:
        from src.sports_store import supported
        if self.current_project and supported(self.current_project):
            raise ValueError("请在这项运动的记录页生成图表或集锦。")
        with self.lock:
            if self.job.get("running"):
                raise ValueError("当前已有一个出数据任务正在运行。")
            project = self.current_project
        if project is None:
            raise ValueError("请先创建或选择比赛项目。")
        if options.get("project") and options["project"] != str(project):
            raise ValueError("当前比赛已变化，请重新打开这场比赛后再生成。")
        if not (project / "events.csv").exists():
            raise ValueError("项目里还没有 events.csv，请先保存记录。")
        if not (project / "match_config.json").exists():
            raise ValueError("项目里还没有 match_config.json，请先保存记录。")

        generation_settings = self.settings()
        output_language = generation_settings["language"]
        make_images = bool(options.get("images", True))
        make_video = bool(options.get("video", False))
        if make_video:
            missing_videos = [v["name"] for v in self.project_summary(project)["videos"] if not v.get("available", True)]
            if missing_videos:
                raise ValueError("原视频无法读取，请恢复原位置或连接所在磁盘：" + "、".join(missing_videos))
        if make_video and not self.project_summary(project)["videos"]:
            raise ValueError("已勾选视频集锦，但项目里还没有视频。")
        dependencies = self.dependency_status()
        missing: list[str] = []
        if not dependencies["python"]["ok"]:
            missing.append("Python 3.10+")
        package_items = dependencies["python_packages"]["items"]
        missing.extend(name for name, ok in package_items.items() if not ok)
        if make_images or make_video:
            for name in ("node", "playwright", "chromium"):
                if not dependencies[name]["ok"]:
                    missing.append(name)
        if make_video:
            for name in ("ffmpeg", "ffprobe"):
                if not dependencies[name]["ok"]:
                    missing.append(name)
        if missing:
            raise ValueError(
                f"运行环境缺少：{'、'.join(dict.fromkeys(missing))}。"
                "请先双击“安装JETT运行环境.command”。"
            )

        reviewed = self.audit()
        delivery = reviewed["audit"]["delivery"]
        required = {"statistics", "timing"}
        if not options.get("basic_only"): required.add("advanced")
        if make_images: required.update({"chart", "image_environment"})
        if make_video: required.add("video")
        blockers = [i["message"] for i in reviewed["audit"].get("issues", []) if i["impact"] in required]
        if blockers or not delivery["statistics"] or (not delivery["advanced"] and not options.get("basic_only")) or (make_images and not delivery["images"]) or (make_video and not delivery["video"]):
            label = "图表" if make_images and not make_video else "集锦" if make_video and not make_images else "数据"
            raise ValueError(label + "生成前需处理：" + ("；".join(dict.fromkeys(blockers)) or "请在数据审查中复核所选内容。"))
        from src.chart_gallery import fingerprint
        gallery_key = fingerprint(project, generation_settings, APP_ROOT)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        log_path = project / "logs" / f"generate_{timestamp}.log"
        generation_project = project
        destination = None
        # Every output choice runs on an isolated snapshot with explicit flags.
        config = _read_json(project / "match_config.json", {})
        available = {v["relative_path"]: self.video_path(v["relative_path"],str(project)) for v in self.project_summary(project)["videos"] if v.get("available")} if make_video else {}
        if make_video:
            from src.game_clock import enabled as official_clock, video_coordinate
            mapping = config.get("game", {}).get("period_to_video", {}) or {}
            if official_clock(config):
                import pandas as pd
                from src.video_generator import _event_category
                frame=pd.DataFrame(_events_from_csv((project/'events.csv').read_text(encoding='utf-8-sig')))
                frame.insert(0,'source_row_index',range(1,len(frame)+1))
                sources=set()
                for _,row in frame.iterrows():
                    if not _event_category(row):continue
                    coordinate=video_coordinate(row,config)
                    if coordinate is None:raise ValueError('事件缺少独立视频定位，请先校准。')
                    sources.add(coordinate[0])
                mapping={name:name for name in sources}
            from src.time_fields import row_period
            periods = {str(row_period(row)) for row in _events_from_csv((project / "events.csv").read_text(encoding="utf-8-sig")) if row_period(row)}
            if not official_clock(config) and periods - set(mapping):
                raise ValueError("请先为每个有记录的节次选择对应视频。")
            doc = _read_json(_project_metadata(project), {})
            for name in mapping.values():
                metadata = doc.get("video_imports", {}).get(Path(str(name)).name, {})
                if metadata.get("sha256"):
                    source = available.get(str(name))
                    if source is None or not source.is_file() or _video_fingerprint(source) != metadata["sha256"]:
                        raise ValueError("原视频失联或内容已改变，请重新连接正确的视频后生成。")
            config.setdefault("video", {})["strict_period_mapping"] = True
            for name in mapping.values():
                if str(name) not in available or not available[str(name)].is_file():
                    raise ValueError(f"找不到已记录的视频：{name}。请恢复原文件后再生成。")
        run_id = f"{timestamp}_{secrets.token_hex(3)}"
        generation_project = project / ".jett" / "runs" / run_id
        generation_project.mkdir(parents=True)
        for name in ("events.csv", "events.json", "match_config.json"):
            shutil.copyfile(project / name, generation_project / name)
        shutil.copyfile(_project_metadata(project), generation_project / "project.json")
        for name in ("player_minutes.csv",):
            if (project / name).is_file():
                shutil.copyfile(project / name, generation_project / name)
        if (project / "assets").is_dir():
            shutil.copytree(project / "assets", generation_project / "assets")
        branding = project / ".jett" / "team-branding.json"
        if branding.is_file():
            (generation_project / ".jett").mkdir(exist_ok=True)
            shutil.copyfile(branding, generation_project / ".jett" / "team-branding.json")
        config.setdefault("output", {}).update(generate_images=make_images, generate_video=make_video, visual_styles=generation_settings["charts"])
        config.setdefault("audit", {})["allow_basic_only"] = bool(options.get("basic_only"))
        _atomic_write_json(generation_project / "match_config.json", config)
        # Explicit references also work without Windows Developer Mode or copying footage.
        (generation_project/".jett").mkdir(exist_ok=True)
        _atomic_write_json(generation_project/".jett/media-links.json", {name:str(source.resolve()) for name,source in available.items()})
        # Run the engine in its own directory so its cleanup never touches user files.
        for name, source in available.items():
            from src.game_clock import enabled as official_clock
            link = generation_project / name if official_clock(config) else generation_project / "videos" / name
            link.parent.mkdir(parents=True, exist_ok=True)
            if sys.platform != "win32":link.symlink_to(source.resolve())
        destination = project / translate("生成结果", output_language) / run_id
        log_path = project / ".jett" / "logs" / f"generate_{run_id}.log"
        command = [
            sys.executable,
            "-X", "utf8",
            str(APP_ROOT / "main.py"),
            "--match",
            str(generation_project),
        ]
        if make_images:
            command.append("--images")
        if make_video:
            command.append("--video")

        with self.lock:
            self.job = {
                "running": True,
                "status": "running",
                "message": "正在校验并生成交付文件…",
                "log": [],
                "result_path": "",
                "log_path": str(log_path),
                "return_code": None,
                "started_at": _now_iso(),
                "finished_at": "",
                "options": {"images": make_images, "video": make_video, "language": output_language, "charts": generation_settings["charts"]},
                "project_path": str(project),
                "audit_version": reviewed["audit"]["version"],
                "gallery_key": gallery_key,
            }
        worker = threading.Thread(
            target=self._run_generation,
            args=(command, project, log_path, generation_project, destination),
            daemon=True,
        )
        worker.start()
        return self.job_snapshot()

    @staticmethod
    def _project_data_version(project: Path) -> str:
        from src.data_audit import version
        draft = _read_json(project / ".jett" / "draft.json", {})
        config = draft.get("match_config", _read_json(project / "match_config.json", {}))
        raw = draft.get("events_csv")
        if raw is None:
            raw = (project / "events.csv").read_text(encoding="utf-8-sig")
        rows = [[r.get(c, "") for c in EVENT_COLUMNS] for r in _events_from_csv(raw)]
        return version(rows, config)

    def _run_generation(
        self,
        command: list[str],
        project: Path,
        log_path: Path,
        generation_project: Path | None = None,
        destination: Path | None = None,
    ) -> None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        environment = os.environ.copy()
        environment["PYTHONUNBUFFERED"] = "1"
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["JETT_PRESERVE_CHARTS"] = "1"
        output_language = self.job_snapshot().get("options", {}).get("language", self.settings()["language"])
        environment["JETT_OUTPUT_LANGUAGE"] = output_language
        environment["JETT_VISUAL_STYLES"] = json.dumps(self.job_snapshot().get("options", {}).get("charts", {}))
        try:
            with log_path.open("w", encoding="utf-8") as log_file:
                log_file.write(f"JETT 一键出数据\n开始时间: {_now_iso()}\n")
                log_file.write(f"比赛项目: {project}\n\n")
                log_file.flush()
                process = subprocess.Popen(
                    command,
                    cwd=APP_ROOT,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    env=environment,
                )
                assert process.stdout is not None
                for raw_line in process.stdout:
                    line = raw_line.rstrip("\r\n")
                    log_file.write(raw_line)
                    log_file.flush()
                    with self.lock:
                        log = list(self.job.get("log", []))
                        log.append(line)
                        self.job["log"] = log[-500:]
                        if line:
                            self.job["message"] = line
                return_code = process.wait()
        except Exception as exc:
            return_code = -1
            with self.lock:
                log = list(self.job.get("log", []))
                log.append(f"启动出数据流程失败: {exc}")
                self.job["log"] = log[-500:]

        if return_code == 0 and self.job_snapshot().get("options", {}).get("images"):
            try:
                from src.chart_gallery import publish
                publish(project, generation_project or project, self.job_snapshot().get("gallery_key", ""))
            except (OSError, ValueError) as exc:
                return_code = -1
                with self.lock:
                    self.job["log"].append(f"保存本地图图库失败：{exc}")

        result_path = (generation_project or project) / "output" / translate("交付文件", output_language)
        if return_code == 0 and result_path.is_dir() and destination is not None:
            try:
                destination.parent.mkdir(parents=True, exist_ok=True)
                result_path.rename(destination)
                result_path = destination
                with self.lock:
                    doc = _read_json(_project_metadata(project), {})
                    doc["result_path"] = str(destination.relative_to(project))
                    doc["results_stale"] = self._project_data_version(project) != self.job.get("audit_version")
                    doc["result_data_version"] = self.job.get("audit_version")
                    _atomic_write_json(_project_metadata(project), doc)
            except OSError as exc:
                return_code = -1
                with self.lock:
                    self.job["log"].append(f"保存生成结果失败：{exc}")
        with self.lock:
            self.job["running"] = False
            self.job["return_code"] = return_code
            self.job["finished_at"] = _now_iso()
            if return_code == 0 and result_path.exists():
                doc = _read_json(_project_metadata(project), {})
                doc["result_path"] = str(result_path.relative_to(project))
                doc["results_stale"] = self._project_data_version(project) != self.job.get("audit_version")
                doc["result_data_version"] = self.job.get("audit_version")
                _atomic_write_json(_project_metadata(project), doc)
                self.job["status"] = "success"
                self.job["message"] = "出数据完成，交付文件已生成。"
                self.job["result_path"] = str(result_path)
            else:
                self.job["status"] = "error"
                self.job["message"] = "出数据失败，请查看下方日志。"

    def job_snapshot(self) -> dict[str, Any]:
        with self.lock:
            return json.loads(json.dumps(self.job, ensure_ascii=False))

    def open_path(self, target: str, expected: str = "") -> str:
        with self.lock:
            project = self.current_project
        if project is None:
            raise ValueError("请先创建或选择比赛项目。")
        if expected and expected != str(project): raise ValueError("当前比赛已变化，请重新打开比赛文件。")
        path = project
        if target == "results":
            result = self.project_summary(project).get("result_path")
            candidate = Path(result) if result else project / "output" / "交付文件"
            if not candidate.exists():
                raise ValueError("交付文件还没有生成。")
            path = candidate
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        elif os.name == "nt":
            os.startfile(str(path))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(path)])
        return str(path)


STATE = AppState()


class JettHTTPServer(ThreadingHTTPServer):
    # Startup scripts and gallery images arrive in parallel on localhost.
    request_queue_size = 64
    daemon_threads = True


class JettHandler(SimpleHTTPRequestHandler):
    server_version = "JETTDesktop/1.0"

    def guess_type(self, path):
        # Windows registry associations must not turn scripts into text/plain.
        portable = {'.js':'text/javascript', '.css':'text/css', '.html':'text/html',
                    '.svg':'image/svg+xml', '.json':'application/json', '.ttf':'font/ttf'}
        return portable.get(Path(path).suffix.lower()) or super().guess_type(path)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(APP_ROOT), **kwargs)

    def log_message(self, format: str, *args: Any) -> None:
        return

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        target = urlparse(self.path)
        # Only the new-match form is embedded by our own home drawer.
        embedded_setup = target.path == "/sports.html" and parse_qs(target.query).get("embed") == ["setup"]
        self.send_header("X-Frame-Options", "SAMEORIGIN" if embedded_setup else "DENY")
        super().end_headers()

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/sports/output":
            query = parse_qs(urlparse(self.path).query)
            if not secrets.compare_digest(query.get("token",[""])[0],STATE.token):
                self._json_error(HTTPStatus.FORBIDDEN,"文件授权已失效。"); return
            try:
                from src.sports_outputs import resolve_output
                project=STATE.sports_project(query.get("project",[""])[0])
                file=resolve_output(project,query.get("id",[""])[0])
                self.send_response(HTTPStatus.OK);self.send_header("Content-Type",mimetypes.guess_type(file.name)[0] or "application/octet-stream");self.send_header("Content-Length",str(file.stat().st_size));self.end_headers()
                with file.open('rb') as source:shutil.copyfileobj(source,self.wfile)
            except (OSError,ValueError) as exc:self._json_error(HTTPStatus.BAD_REQUEST,str(exc))
            return
        if path == "/api/project/chart-file":
            query = parse_qs(urlparse(self.path).query)
            if not secrets.compare_digest(query.get("token", [""])[0], STATE.token):
                self._json_error(HTTPStatus.FORBIDDEN, "图表授权已失效，请刷新页面。")
                return
            try:
                p = STATE.chart_file(query.get("project", [""])[0], query.get("id", [""])[0], query.get("key", [""])[0])
                with p.open("rb") as source:
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(p.stat().st_size))
                    self.end_headers()
                    shutil.copyfileobj(source, self.wfile)
            except (OSError, ValueError) as exc:
                self._json_error(HTTPStatus.BAD_REQUEST, str(exc))
            return
        if path in {"/api/project/video-content", "/api/analytics/video"}:
            query = parse_qs(urlparse(self.path).query)
            if not secrets.compare_digest(query.get("token", [""])[0], STATE.token):
                self._json_error(HTTPStatus.FORBIDDEN, "视频授权已失效，请刷新页面。")
                return
            self._serve_video(query.get("name", [""])[0], query.get("project", [""])[0],
                              query.get("view", [""])[0] == "smooth", analytics=path == "/api/analytics/video")
            return
        if path == "/api/project/playback":
            if not self._authorized():
                return
            query = parse_qs(urlparse(self.path).query)
            try:
                source = STATE.video_path(query.get("name", [""])[0], query.get("project", [""])[0])
                self._json(STATE.playback_proxies.status(source))
            except (OSError, ValueError) as exc:
                self._json_error(HTTPStatus.BAD_REQUEST,str(exc))
            return
        if path == "/api/health":
            self._json({"ok": True, "app": "JETT篮球桌面软件"})
            return
        if path == "/api/bootstrap":
            self._json(
                {
                    "token": STATE.token,
                    "data_root": str(STATE.data_root),
                    "current_project": STATE.project_summary(),
                    "projects": STATE.projects(),
                    "job": STATE.job_snapshot(),
                    "dependencies": STATE.dependency_status(),
                    "settings": STATE.settings(),
                }
            )
            return
        if path.startswith("/api/"):
            if not self._authorized():
                return
            try:
                if path == "/api/live/fragment":
                    query = parse_qs(urlparse(self.path).query)
                    live = STATE.live_session(query.get("session", [""])[0])
                    data = live.fragment(int(query.get("index", ["-1"])[0]))
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "video/mp4")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    try:
                        self.wfile.write(data)
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                    return
                if path == "/api/sports/catalog":
                    from src.sports import catalog
                    self._json({"sports":catalog()}); return
                if path == "/api/sports/state":
                    self._json(STATE.sports_response(parse_qs(urlparse(self.path).query).get("project",[""])[0])); return
                if path == "/api/sports/files":
                    from src.sports_store import files,load
                    project=STATE.sports_project(parse_qs(urlparse(self.path).query).get("project",[""])[0])
                    self._json({"files":files(project,load(project))}); return
                if path == "/api/settings":
                    self._json(STATE.settings())
                    return
                if path == "/api/status":
                    self._json(
                        {
                            "current_project": STATE.project_summary(),
                            "projects": STATE.projects(),
                            "job": STATE.job_snapshot(),
                        }
                    )
                    return
                if path == "/api/project/charts":
                    query = parse_qs(urlparse(self.path).query)
                    self._json(STATE.chart_gallery(query.get("project", [""])[0])); return
                if path == "/api/project/team-branding":
                    self._json(STATE.team_branding()); return
                if path == "/api/match/templates":
                    self._json({"templates": STATE.match_templates()}); return
                if path == "/api/project/files":
                    query = parse_qs(urlparse(self.path).query)
                    self._json(STATE.project_files(query.get("project", [""])[0])); return
                if path == "/api/project/content":
                    self._json(STATE.project_content())
                    return
                if path == "/api/project/preview":
                    self._json(STATE.preview())
                    return
                if path == "/api/project/audit":
                    self._json(STATE.audit({"action":"scan"})); return
                if path == "/api/project/review-notes":
                    self._json(STATE.review_notes())
                    return
                self._json_error(HTTPStatus.NOT_FOUND, "接口不存在。")
            except (OSError, ValueError) as exc:
                self._json_error(HTTPStatus.BAD_REQUEST, str(exc))
            return
        if path in {"/", "/index.html"}:
            self.path = f"/{HTML_FILE.name}"
        try:
            super().do_GET()
        except (BrokenPipeError, ConnectionResetError):
            # WebKit cancels pending static requests when switching views.
            pass

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if not path.startswith("/api/"):
            self._json_error(HTTPStatus.NOT_FOUND, "接口不存在。")
            return
        if not self._authorized():
            return
        if path.startswith("/api/analytics/explain/"):
            host = self.headers.get("Host", "")
            port = self.server.server_port
            if (self.client_address[0] not in ("127.0.0.1", "::1")
                    or host not in (f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}")
                    or self.headers.get("Origin") != "http://" + host
                    or self.headers.get_content_type() != "application/json"):
                self._json_error(HTTPStatus.FORBIDDEN, "请从本机 JETT DATA 窗口操作。")
                return
        try:
            if path == "/api/live/remote-chunk":
                from src.remote_camera import MAX_CHUNK, RemoteCapture
                live = STATE.live_session(self.headers.get("X-JETT-Session"))
                length = self._content_length()
                seq = int(self.headers.get("X-JETT-Seq", "-1"))
                if not isinstance(live, RemoteCapture) or not 0 < length <= MAX_CHUNK or seq < 0:
                    raise ValueError("直连录像片段无效。")
                block = self.rfile.read(length)
                if len(block) != length:
                    raise ValueError("直连录像片段不完整。")
                self._json(live.direct_chunk(seq, block))
                return
            if path == "/api/project/video":
                length = self._content_length()
                if length <= 0:
                    raise ValueError("没有收到视频内容。")
                filename = self.headers.get("X-JETT-Filename", "")
                result = STATE.import_video(self.rfile, length, filename)
                self._json(result)
                return

            payload = self._json_body()
            if path.startswith("/api/analytics/"):
                from src.analytics_store import Library
                library = Library(STATE, payload.get("project"))
                if path.startswith("/api/analytics/explain/"):
                    from src.analytics_explain import Interpretations
                    with STATE.lock:
                        if STATE.interpretations is None:
                            STATE.interpretations = Interpretations(STATE)
                    try:
                        reply = STATE.interpretations.handle(library, path.removeprefix("/api/analytics/explain/"), payload)
                    except ValueError:
                        raise
                    except Exception:
                        raise ValueError("解读操作失败，请核对服务商记录后重试。") from None
                    self._json(reply)
                    return
                if path.startswith("/api/analytics/vision/"):
                    from src.analytics_vision import VisionJobs
                    with STATE.lock:
                        if STATE.vision_jobs is None:
                            STATE.vision_jobs = VisionJobs(STATE)
                    self._json(STATE.vision_jobs.handle(library, path.removeprefix("/api/analytics/vision/"), payload))
                    return
                self._json(library.request(path.removeprefix("/api/analytics/"), payload,
                                           _choose_chart_destination, _atomic_write_text))
                return
            if path.startswith("/api/live/"):
                self._json(STATE.live_request(path.removeprefix("/api/live/"), payload))
                return
            if path == "/api/sports/create":
                self._json(STATE.create_sports_project(payload)); return
            if path == "/api/sports/mutate":
                self._json(STATE.mutate_sports(payload)); return
            if path == "/api/sports/export":
                self._json(STATE.start_sports_export(payload)); return
            if path in {"/api/sports/save-output", "/api/sports/save-files"}:
                project=STATE.sports_project(str(payload.get("project") or ""))
                destination=_choose_chart_destination("选择运动数据保存位置")
                if destination is None:self._json({"cancelled":True}); return
                if path.endswith("save-output"):
                    from src.sports_outputs import save_selected
                    result=save_selected(project,payload.get("ids"),destination)
                else:
                    from src.sports_store import files,load
                    directory=destination/("JETT_比赛文件_"+secrets.token_hex(4));directory.mkdir()
                    for name,value in files(project,load(project)).items():
                        _atomic_write_text(directory/name, ('\ufeff' if name.endswith('.csv') else '')+value)
                    result=str(directory)
                self._json({"path":result}); return
            if path == "/api/project/files/export":
                STATE.project_files(str(payload.get("project") or ""))
                destination = _choose_chart_destination("选择比赛文件保存位置")
                self._json({"cancelled": True} if destination is None else STATE.export_match_file(payload, destination))
                return
            if path == "/api/project/charts/export":
                # Validate the active project before showing the native save destination.
                gallery = STATE.chart_gallery(str(payload.get("project") or ""))
                if not payload.get("project") or not gallery["key"] or gallery["key"] != payload.get("key"):
                    raise ValueError("图表版本已变化，请刷新图库后下载。")
                if gallery["stale"] and payload.get("allow_stale") is not True:
                    raise ValueError("数据、风格或队标已变化，请更新图表后下载。")
                ids = payload.get("ids")
                available = {item["id"] for item in gallery["items"]}
                if not isinstance(ids, list) or not 1 <= len(ids) <= 10000 or any(not isinstance(i, str) or i not in available for i in ids):
                    raise ValueError("所选图表已变化，请刷新图库。")
                destination = _choose_chart_destination()
                self._json({"cancelled": True} if destination is None else STATE.export_charts(payload, destination))
                return
            if path == "/api/project/charts/show":
                self._json(STATE.show_chart_download(payload))
                return
            if path == "/api/project/team-branding/pick":
                self._json(STATE.choose_team_logo(payload)); return
            if path == "/api/project/team-branding":
                self._json(STATE.team_branding(payload)); return
            if path == "/api/match/choose-folder":
                selected = _choose_video_sources("folder")
                if not selected:
                    self._json({"cancelled": True})
                else:
                    self._json(STATE.select_match_folder(selected[0], new_match=bool(payload.get("new_match"))))
                return
            if path == "/api/match/templates":
                self._json({"templates": STATE.update_match_template(payload)}); return
            if path == "/api/match/finish":
                self._json(STATE.sync(payload, finalize=True))
                return
            if path == "/api/project/videos/import":
                self._json(STATE.choose_videos(
                    str(payload.get("kind") or "files"),
                    str(payload.get("mode") or "copy"),
                    str(payload.get("project") or ""),
                ))
                return
            if path == "/api/projects/create":
                name = str(payload.get("name") or "未命名比赛")
                self._json(STATE.create_project(name))
                return
            if path == "/api/settings":
                self._json(STATE.update_settings(payload))
                return
            if path == "/api/projects/choose":
                selected = _choose_folder()
                self._json(STATE.activate(selected))
                return
            if path == "/api/projects/activate":
                raw_path = str(payload.get("path") or "").strip()
                if not raw_path:
                    raise ValueError("没有提供比赛文件夹路径。")
                self._json(STATE.activate(Path(raw_path)))
                return
            if path == "/api/project/sync":
                self._json(STATE.sync(payload))
                return
            if path == "/api/project/preview":
                self._json(STATE.preview(payload))
                return
            if path == "/api/project/playback":
                source = STATE.video_path(str(payload.get("name") or ""),str(payload.get("project") or ""))
                self._json(STATE.playback_proxies.status(source,start=True))
                return
            if path == "/api/project/audit":
                self._json(STATE.audit(payload)); return
            if path == "/api/project/review-notes":
                self._json(STATE.review_notes(payload))
                return
            if path == "/api/generate":
                self._json(STATE.start_generation(payload))
                return
            if path == "/api/open":
                self._json({"path": STATE.open_path(str(payload.get("target") or "project"), str(payload.get("project") or ""))})
                return
            self._json_error(HTTPStatus.NOT_FOUND, "接口不存在。")
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            self._json_error(HTTPStatus.BAD_REQUEST, str(exc))
        except Exception as exc:
            self._json_error(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                f"软件内部错误: {exc}",
            )

    def _serve_video(self, name: str, project: str, smooth: bool = False, *, analytics=False) -> None:
        try:
            if analytics:
                from src.analytics_store import video_path
                path = video_path(STATE, project, name)
            else:
                path = STATE.video_path(name, project)
            if smooth:
                path = STATE.playback_proxies.ready_path(path)
            stream = path.open("rb")
        except (OSError, ValueError) as exc:
            self._json_error(HTTPStatus.NOT_FOUND, str(exc))
            return
        with stream:
            size = os.fstat(stream.fileno()).st_size
            start, end = 0, size - 1
            byte_range = self.headers.get("Range", "")
            if byte_range:
                try:
                    if not byte_range.startswith("bytes=") or "," in byte_range:
                        raise ValueError()
                    first, last = byte_range[6:].split("-", 1)
                    if first:
                        start = int(first)
                        end = min(int(last), size - 1) if last else size - 1
                    else:
                        if int(last) <= 0:
                            raise ValueError()
                        start = max(0, size - int(last))
                    if start < 0 or start > end or start >= size:
                        raise ValueError()
                except ValueError:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
            self.send_response(HTTPStatus.PARTIAL_CONTENT if byte_range else HTTPStatus.OK)
            self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(max(0, end - start + 1)))
            if byte_range:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            stream.seek(start)
            remaining = end - start + 1
            try:
                while remaining > 0:
                    chunk = stream.read(min(1024 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass  # Seeking or switching videos cancels the previous request.

    def _authorized(self) -> bool:
        if secrets.compare_digest(
            self.headers.get("X-JETT-Token", ""),
            STATE.token,
        ):
            return True
        self._json_error(HTTPStatus.FORBIDDEN, "本地软件授权已失效，请刷新页面。")
        return False

    def _content_length(self) -> int:
        try:
            return int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return 0

    def _json_body(self) -> dict[str, Any]:
        length = self._content_length()
        if length > 50 * 1024 * 1024:
            raise ValueError("保存内容过大。")
        raw = self.rfile.read(length) if length else b"{}"
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("请求内容不是有效 JSON。") from exc
        if not isinstance(value, dict):
            raise ValueError("请求内容格式错误。")
        return value

    def _json(self, value: Any, status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status.value)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json_error(self, status: HTTPStatus, message: str) -> None:
        self._json({"error": translate(message, STATE.settings()["language"])}, status=status)


def _choose_video_sources(kind: str) -> list[Path] | None:
    if sys.platform == "win32":
        from src.windows_dialogs import choose
        result=choose("folder" if kind=="folder" else "videos",translate("选择比赛视频",STATE.settings()["language"]))
        return [Path(p) for p in result] if result else None
    if sys.platform != "darwin":
        raise ValueError("当前版本的视频文件选择器仅支持 macOS。")
    chooser = (
        'app.chooseFolder({withPrompt: "选择已下载的视频文件夹（包含子文件夹）"})'
        if kind == "folder" else
        'app.chooseFile({withPrompt: "选择比赛视频，可按住 Command 多选", multipleSelectionsAllowed: true})'
    )
    for phrase in ['选择已下载的视频文件夹（包含子文件夹）', '选择比赛视频，可按住 Command 多选']:
        chooser = chooser.replace(phrase, translate(phrase, STATE.settings()['language']))
    script = '''const app = Application.currentApplication();
app.includeStandardAdditions = true;
app.activate();
try {
    const chosen = CHOOSER;
    const paths = Array.isArray(chosen) ? chosen : [chosen];
    JSON.stringify(paths.map(p => p.toString()));
} catch (e) {
    if (e.errorNumber === -128) { "null"; } else { throw e; }
}'''.replace("CHOOSER", chooser)
    result = subprocess.run(["osascript", "-l", "JavaScript", "-e", script], capture_output=True, text=True)
    if result.returncode:
        if "-128" in result.stderr:
            return None
        raise ValueError("无法打开视频选择窗口，请重试。")
    selected = json.loads(result.stdout.strip() or "null")
    return [Path(path) for path in selected] if selected else None


def _choose_logo_file() -> Path | None:
    if sys.platform == "win32":
        from src.windows_dialogs import choose
        result=choose("logo",translate("上传 Logo",STATE.settings()["language"]))
        return Path(result[0]) if result else None
    if sys.platform != "darwin":
        raise ValueError("当前版本的原生文件选择器仅支持 macOS。")
    prompt = translate("上传 Logo", STATE.settings()["language"])
    script = """const app = Application.currentApplication();
app.includeStandardAdditions = true;
app.activate();
try {
    JSON.stringify(app.chooseFile({withPrompt: PROMPT, ofType: ["public.png", "public.jpeg", "public.svg-image"]}).toString());
} catch (e) {
    if (e.errorNumber === -128) { "null"; } else { throw e; }
}""".replace("PROMPT", json.dumps(prompt, ensure_ascii=False))
    result = subprocess.run(["osascript", "-l", "JavaScript", "-e", script], capture_output=True, text=True)
    if result.returncode:
        if "-128" in result.stderr:
            return None
        raise ValueError("无法打开文件选择窗口，请重试。")
    selected = json.loads(result.stdout.strip() or "null")
    return Path(selected) if selected else None


def _choose_chart_destination(label="选择图表下载位置") -> Path | None:
    if sys.platform == "win32":
        from src.windows_dialogs import choose
        result=choose("folder",translate(label,STATE.settings()["language"]))
        return Path(result[0]) if result else None
    if sys.platform != "darwin":
        raise ValueError("当前版本的下载文件夹选择器仅支持 macOS。")
    prompt = translate(label, STATE.settings()["language"])
    script = 'POSIX path of (choose folder with prompt ' + json.dumps(prompt, ensure_ascii=False) + ')'
    result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    if result.returncode:
        if "-128" in result.stderr: return None
        raise ValueError("无法选择下载位置，请重试。")
    return Path(result.stdout.strip()) if result.stdout.strip() else None


def _choose_folder() -> Path:
    if sys.platform == "win32":
        result=_choose_chart_destination("选择一个比赛项目文件夹")
        if result is None:raise ValueError("已取消选择文件夹。")
        return result
    if sys.platform != "darwin":
        raise ValueError("当前原型的原生文件夹选择器仅支持 macOS。")
    prompt = translate('选择一个比赛项目文件夹', STATE.settings()['language'])
    script = 'POSIX path of (choose folder with prompt ' + json.dumps(prompt, ensure_ascii=False) + ')' 
    result = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise ValueError("已取消选择文件夹。")
    selected = result.stdout.strip()
    if not selected:
        raise ValueError("没有选择文件夹。")
    return Path(selected)


def _is_existing_jett_server(address: str) -> bool:
    try:
        with urlopen(f"{address.rstrip('/')}/api/health", timeout=1.5) as response:
            body = json.loads(response.read().decode("utf-8"))
    except Exception:
        return False
    return bool(body.get("ok")) and body.get("app") == "JETT篮球桌面软件"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="JETT 篮球桌面软件本地服务")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true", dest="open_browser")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not HTML_FILE.exists():
        raise FileNotFoundError(f"缺少界面文件: {HTML_FILE}")
    requested_address = f"http://{args.host}:{args.port}/"
    try:
        server = JettHTTPServer((args.host, args.port), JettHandler)
    except OSError as exc:
        if _is_existing_jett_server(requested_address):
            if args.open_browser:
                webbrowser.open(requested_address)
            print(f"JETT 篮球桌面软件已在运行: {requested_address}")
            return
        raise RuntimeError(
            f"JETT 固定地址需要端口 {args.port}，但该端口已被其他程序占用。"
            "请关闭占用该端口的程序后重试，以免比赛历史显示在不同地址。"
        ) from exc
    actual_port = int(server.server_address[1])
    address = f"http://{args.host}:{actual_port}/"

    def stop_server(*_: Any) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, stop_server)
    signal.signal(signal.SIGTERM, stop_server)
    if args.open_browser:
        threading.Thread(
            target=lambda: (time.sleep(0.6), webbrowser.open(address)),
            daemon=True,
        ).start()
    print(f"JETT 篮球桌面软件已启动: {address}")
    print(f"比赛数据目录: {STATE.data_root}")
    try:
        server.serve_forever()
    finally:
        if STATE.live and STATE.live.active:
            STATE.live.stop()
        if STATE.vision_jobs:
            STATE.vision_jobs.close()
        STATE.playback_proxies.close()
        server.server_close()


if __name__ == "__main__":
    main()
