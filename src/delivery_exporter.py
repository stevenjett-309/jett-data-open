from __future__ import annotations

import shutil
from pathlib import Path

from src.stats_engine import StatsResult
from src.utils import ensure_dir, safe_filename
from src.localization import localize_frame, translate
from src.event_schema import EVENT_COLUMNS


def export_delivery_package(match_dir: Path, result: StatsResult, lang: str = "zh") -> Path:
    """Create a clean, team-first delivery folder with only final assets."""
    output_dir = ensure_dir(match_dir / "output")
    delivery_dir = output_dir / translate("交付文件", lang)
    if delivery_dir.exists():
        shutil.rmtree(delivery_dir)
    ensure_dir(delivery_dir)

    stats_dir = output_dir / "stats"
    images_dir = output_dir / "images"
    videos_dir = output_dir / "videos"
    run_mode = result.match_mode == "run"
    report_png_source = (
        images_dir / "run_report" / "球局总数据表.png"
        if run_mode
        else images_dir / "match_report" / "双方球队数据表.png"
    )
    report_png_name = "球局总数据表.png" if run_mode else "双方数据表.png"
    report_xlsx_name = "球局总数据表.xlsx" if run_mode else "双方数据表.xlsx"

    for team in result.team_stats["球队名"].tolist():
        team_name = str(team)
        safe_team = safe_filename(team_name)
        team_dir = ensure_dir(delivery_dir / safe_team)

        copied_team_video = _copy_if_exists(
            videos_dir / "team_highlights" / safe_team / f"{safe_team}_全队集锦.mp4",
            team_dir / "全队集锦.mp4",
        )
        if not copied_team_video:
            _copy_if_exists(videos_dir / "全场精彩集锦.mp4", team_dir / "全队集锦.mp4")
        _copy_if_exists(report_png_source, team_dir / report_png_name)
        _copy_if_exists(
            stats_dir / "全场总数据表.xlsx",
            team_dir / report_xlsx_name,
        )
        _copy_if_exists(
            images_dir / "team_reports" / f"{safe_team}_球队数据图.png",
            team_dir / "单队数据表.png",
        )
        _copy_if_exists(
            stats_dir / f"{safe_team}_球队数据表.xlsx",
            team_dir / "单队数据表.xlsx",
        )

        player_cards_dir = team_dir / "球员数据卡"
        player_highlights_dir = team_dir / "球员集锦"
        players = result.player_stats[result.player_stats["球队名"] == team_name]
        for _, player_row in players.iterrows():
            player_name = str(player_row["球员名"])
            safe_player = safe_filename(player_name)
            copied_card = _copy_if_exists(
                images_dir
                / "player_cards"
                / safe_team
                / f"{safe_player}_个人数据卡.png",
                ensure_dir(player_cards_dir) / f"{safe_player}_个人数据卡.png",
            )
            copied_video = _copy_if_exists(
                videos_dir
                / "player_highlights"
                / safe_team
                / safe_player
                / f"{safe_player}_个人集锦.mp4",
                ensure_dir(player_highlights_dir) / f"{safe_player}_个人集锦.mp4",
            )
            if not copied_card and not any(player_cards_dir.iterdir()):
                _remove_empty_dir(player_cards_dir)
            if not copied_video and not any(player_highlights_dir.iterdir()):
                _remove_empty_dir(player_highlights_dir)

        events = result.raw_events[result.raw_events["Team"] == team_name]
        localized_events = localize_frame(events[[column for column in EVENT_COLUMNS if column in events.columns]], lang)
        localized_events.to_csv(team_dir / (translate("比赛事件", lang) + ".csv"), index=False, encoding="utf-8-sig")
        localized_events.to_json(team_dir / (translate("比赛事件", lang) + ".json"), orient="records", force_ascii=False, indent=2)

    if lang != "zh":
        labels = ["球员数据卡", "球员集锦", "全队集锦", "个人集锦", "个人数据卡", "单队数据表", "双方数据表", "球局总数据表"]
        for path in sorted(delivery_dir.rglob("*"), key=lambda path: len(path.parts), reverse=True):
            name = path.name
            for label in labels:
                if name == label or name.startswith(label + ".") or name.endswith("_" + label + path.suffix):
                    renamed = name.replace(label, translate(label, lang))
                    if renamed != name:
                        path.rename(path.with_name(renamed))
                    break

    return delivery_dir


def _copy_if_exists(source: Path, target: Path) -> bool:
    if not source.exists():
        return False
    ensure_dir(target.parent)
    shutil.copy2(source, target)
    return True


def _remove_empty_dir(path: Path) -> None:
    if path.exists() and path.is_dir() and not any(path.iterdir()):
        path.rmdir()
