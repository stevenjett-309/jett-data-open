from __future__ import annotations

import shlex
import sys
import traceback
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from main import run_match


def main() -> None:
    match_dir = _match_dir_from_args(sys.argv[1:])
    if match_dir is None:
        match_dir = _prompt_for_match_dir()

    print("")
    print(f"比赛文件夹: {match_dir}")
    print("开始出数据：数据表 + 图片 + 视频集锦")
    print("剪视频时终端可能几分钟不输出，这是正常的。")
    print("")

    try:
        outputs = run_match(match_dir, force_images=True, force_video=True)
    except Exception as exc:
        print("")
        print(f"出数据失败: {exc}")
        print("")
        traceback.print_exc()
        _pause()
        raise SystemExit(1) from exc

    print("")
    print("出数据完成")
    print(f"数据表: {outputs['stats_dir']}")
    if outputs["images_dir"]:
        print(f"图片: {outputs['images_dir']}")
    if outputs["videos_dir"]:
        print(f"视频: {outputs['videos_dir']}")
    print(f"交付文件: {outputs['delivery_dir']}")
    _pause()


def _match_dir_from_args(args: list[str]) -> Path | None:
    if not args:
        return None
    return _parse_dragged_path(" ".join(args))


def _prompt_for_match_dir() -> Path:
    while True:
        print("把比赛文件夹拖到这个窗口，然后按回车：")
        raw = input("> ")
        if raw.strip().lower() in {"q", "quit", "exit"}:
            raise SystemExit(0)
        match_dir = _parse_dragged_path(raw)
        if not match_dir:
            print("没有识别到文件夹路径，重新拖一次。")
            continue
        missing = _missing_required_files(match_dir)
        if missing:
            print(f"这个文件夹缺少: {', '.join(missing)}")
            print("需要把 events.csv、match_config.json 和视频放在同一个比赛文件夹里。")
            continue
        return match_dir


def _parse_dragged_path(raw: str) -> Path | None:
    text = raw.strip()
    if not text:
        return None
    if text.startswith("file://"):
        parsed = urlparse(text)
        return Path(unquote(parsed.path)).expanduser().resolve()
    try:
        parts = shlex.split(text)
    except ValueError:
        parts = [text.strip("'\"")]
    if not parts:
        return None
    return Path(parts[0]).expanduser().resolve()


def _missing_required_files(match_dir: Path) -> list[str]:
    missing: list[str] = []
    if not match_dir.exists() or not match_dir.is_dir():
        return ["比赛文件夹"]
    for name in ["events.csv", "match_config.json"]:
        if not (match_dir / name).exists():
            missing.append(name)
    return missing


def _pause() -> None:
    try:
        input("按回车关闭这个窗口...")
    except EOFError:
        pass


if __name__ == "__main__":
    main()
