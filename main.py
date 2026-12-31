from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path

from src.delivery_exporter import export_delivery_package
from src.image_generator import generate_images
from src.load_events import load_events
from src.minutes_override import (
    apply_player_minutes_from_config,
    apply_player_minutes_override,
)
from src.preflight import format_preflight_report, run_preflight
from src.project_roster import load_project_roster
from src.report_exporter import export_phase1_reports
from src.stat_validations import validate_mapped_player_minutes
from src.stats_engine import compute_stats
from src.utils import read_json
from src.localization import language, translate
from src.video_generator import generate_highlights


APP_ROOT = Path(__file__).resolve().parent


def _is_inside(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _validate_match_location(match_dir: Path) -> None:
    if (
        _is_inside(match_dir, APP_ROOT)
        and os.environ.get("JETT_ALLOW_INSTALL_DIR_DATA") != "1"
    ):
        raise ValueError(
            "比赛数据不能放在软件安装目录内。"
            "请把比赛项目移到“文稿/JETT比赛数据”或其他独立文件夹。"
        )


def run_match(
    match_dir: Path,
    force_images: bool = False,
    force_video: bool = False,
    force_covers: bool = False,
) -> dict[str, Path | None]:
    match_dir = match_dir.expanduser().resolve()
    _validate_match_location(match_dir)
    events_path = match_dir / "events.csv"
    config_path = match_dir / "match_config.json"

    if not match_dir.exists():
        raise FileNotFoundError(f"比赛文件夹不存在: {match_dir}")
    if not events_path.exists():
        raise FileNotFoundError(f"缺少 events.csv: {events_path}")
    if not config_path.exists():
        raise FileNotFoundError(f"缺少 match_config.json: {config_path}")

    from src.data_audit import recover
    recover(match_dir)
    config = read_json(config_path)
    lang = language(config)
    events = load_events(events_path)
    from src.data_audit import audit_frame, commit, recover
    recover(match_dir)
    original = events.copy()
    events, audit = audit_frame(events, config)
    blockers = [p for p in audit['issues'] if p['impact'] in ({'statistics','timing'} if config.get('audit',{}).get('allow_basic_only') else {'statistics','timing','advanced'})]
    if blockers:
        raise ValueError('数据审查发现待复核问题：\n' + '\n'.join(p['message'] for p in blockers[:30]))
    if audit['changes']:
        from src.localization import localize_frame
        export = events.drop(columns=['source_row_index'], errors='ignore')
        commit(match_dir, {'events.csv':'\ufeff'+localize_frame(export,lang).to_csv(index=False), 'events.json':localize_frame(export,lang).to_json(orient='records',force_ascii=False)}, audit['changes'])
    roster_players, roster_warnings = load_project_roster(match_dir, config)
    for warning in roster_warnings:
        print(f"名单提醒：{warning}")
    config_output = config.get("output", {}) or {}
    should_generate_images = force_images or bool(config_output.get("generate_images", False))
    should_generate_video = force_video or bool(config_output.get("generate_video", False))
    should_generate_covers = force_covers and not should_generate_images
    preflight = run_preflight(
        match_dir, events, config, check_video=should_generate_video
    )
    preflight_text = format_preflight_report(preflight)
    if preflight_text:
        print(preflight_text)
        print("")
    if not preflight.ok:
        raise ValueError("出数据前检查未通过，请先修正上面的问题。")

    basic_only = bool(config.get('audit', {}).get('allow_basic_only')) and any(p['impact']=='advanced' for p in audit['issues'])
    if basic_only:
        import copy
        counting=copy.deepcopy(config);counting['match_mode']='run'
        result=compute_stats(events,counting,roster_players=roster_players)
        for field in ['上场时间','上场秒','正负值','效率值','EFF','MVP Score','MVP资格','综合评分','本场标签']:
            if field in result.player_stats:result.player_stats[field]=None
        result.overview.loc[result.overview['项目'].isin(['MVP','效率王']),'结果']=None
        result.warnings.append({'source_row_index':0,'level':'warning','message':'仅生成基础数据：高级指标未通过审查。'})
    else:
        result = compute_stats(events, config, roster_players=roster_players)
    result = apply_player_minutes_from_config(result, config)
    minutes_override_path = match_dir / "player_minutes.csv"
    if minutes_override_path.exists():
        result = apply_player_minutes_override(result, minutes_override_path)

    validation_errors = validate_mapped_player_minutes(result, config)
    if validation_errors:
        raise ValueError("\n".join(validation_errors))

    stats_dir = export_phase1_reports(match_dir, result, lang)
    images_dir = None
    videos_dir = None

    if should_generate_images:
        images_dir = generate_images(match_dir, result, config, include_covers=should_generate_video or force_covers)
    elif should_generate_covers or should_generate_video:
        images_dir = generate_images(match_dir, result, config, only_covers=True)

    if should_generate_video:
        videos_dir = generate_highlights(match_dir, result, config)

    delivery_dir = export_delivery_package(match_dir, result, lang)
    if os.environ.get("JETT_PRESERVE_CHARTS") == "1" and should_generate_images:
        from src.chart_gallery import preserve_images
        preserve_images(match_dir)
    _cleanup_intermediate_output_dirs(match_dir, delivery_dir)

    return {
        "stats_dir": None,
        "images_dir": None,
        "videos_dir": None,
        "delivery_dir": delivery_dir,
    }


def _cleanup_intermediate_output_dirs(match_dir: Path, delivery_dir: Path | None = None) -> None:
    output_dir = match_dir / "output"
    if not output_dir.exists():
        return
    delivery_dir = delivery_dir or output_dir / "交付文件"
    for path in output_dir.iterdir():
        if path == delivery_dir:
            continue
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="JETT events.csv 后处理器 - 第一阶段数据统计导出"
    )
    parser.add_argument(
        "--match",
        required=True,
        help="比赛文件夹路径，文件夹内必须包含 events.csv 和 match_config.json",
    )
    parser.add_argument(
        "--images",
        action="store_true",
        help="同时生成数据海报、球员卡和集锦封面 PNG。",
    )
    parser.add_argument(
        "--covers",
        action="store_true",
        help="只重新生成集锦封面 PNG，不重新剪辑视频。",
    )
    parser.add_argument(
        "--video",
        action="store_true",
        help="根据 events.csv 的进球事件和 videos/ 内素材生成集锦 MP4。",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    outputs = run_match(
        Path(args.match),
        force_images=args.images,
        force_video=args.video,
        force_covers=args.covers,
    )
    print(translate("交付文件已整理到: ", language(read_json(Path(args.match) / "match_config.json"))) + str(outputs["delivery_dir"]))


if __name__ == "__main__":
    main()
