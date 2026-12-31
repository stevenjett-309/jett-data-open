#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.legacy_config import legacy_json_to_match_config
from src.utils import ensure_dir, read_json


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="把旧 jus/jush 比赛 JSON 转成 JETT 标准 match_config.json"
    )
    parser.add_argument("legacy_json", help="旧系统导出的 jus.json / jush.json 路径")
    parser.add_argument(
        "--match-dir",
        help="比赛文件夹；指定后默认输出到该文件夹的 match_config.json",
    )
    parser.add_argument("--output", help="自定义输出 JSON 路径")
    parser.add_argument("--overwrite", action="store_true", help="允许覆盖已有输出文件")
    parser.add_argument("--brand-name", default="Jett", help="品牌名，默认 Jett")
    parser.add_argument("--primary-color", default="#d07a3a", help="品牌主色")
    parser.add_argument("--theme", default="dark", help="主题名，默认 dark")
    parser.add_argument("--enable-images", action="store_true", help="配置默认生成图片")
    parser.add_argument("--enable-video", action="store_true", help="配置默认生成视频")
    return parser.parse_args()


def output_path(args: argparse.Namespace) -> Path | None:
    if args.output:
        return Path(args.output).expanduser().resolve()
    if args.match_dir:
        return Path(args.match_dir).expanduser().resolve() / "match_config.json"
    return None


def main() -> None:
    args = parse_args()
    legacy_path = Path(args.legacy_json).expanduser().resolve()
    legacy = read_json(legacy_path)
    config = legacy_json_to_match_config(
        legacy,
        brand={
            "name": args.brand_name,
            "primary_color": args.primary_color,
            "theme": args.theme,
        },
        generate_images=args.enable_images,
        generate_video=args.enable_video,
    )

    rendered = json.dumps(config, ensure_ascii=False, indent=2)
    target = output_path(args)
    if target is None:
        print(rendered)
        return

    if target.exists() and not args.overwrite:
        raise FileExistsError(f"输出文件已存在，如需覆盖请加 --overwrite: {target}")

    ensure_dir(target.parent)
    target.write_text(rendered + "\n", encoding="utf-8")
    print(f"已输出 JETT match_config.json: {target}")


if __name__ == "__main__":
    main()
