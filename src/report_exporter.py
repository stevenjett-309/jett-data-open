from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from src.stats_engine import StatsResult
from src.utils import ensure_dir, safe_filename
from src.localization import localize_frame, translate, LANGUAGES


PERCENT_COLUMNS = {"投篮命中率", "三分命中率", "罚球命中率"}
COUNT_COLUMNS = {
    "得分",
    "篮板",
    "前板",
    "后板",
    "助攻",
    "抢断",
    "被抢断",
    "盖帽",
    "被盖帽",
    "失误",
    "犯规",
    "2分命中",
    "2分出手",
    "3分命中",
    "3分出手",
    "罚球命中",
    "罚球出手",
    "投篮命中",
    "投篮出手",
    "正负值",
    "效率值",
    "EFF",
}


def export_phase1_reports(match_dir: Path, result: StatsResult, lang: str = "zh") -> Path:
    output_dir = ensure_dir(match_dir / "output")
    stats_dir = ensure_dir(output_dir / "stats")

    localize_frame(result.player_stats, lang).to_csv(stats_dir / "player_stats.csv", index=False, encoding="utf-8-sig")
    localize_frame(result.team_stats, lang).to_csv(stats_dir / "team_stats.csv", index=False, encoding="utf-8-sig")
    localize_frame(_warnings_df(result), lang).to_csv(stats_dir / "stats_warnings.csv", index=False, encoding="utf-8-sig")

    _write_workbook(
        stats_dir / "全场总数据表.xlsx",
        {
            "比赛概览": result.overview,
            "球队数据汇总": result.team_stats,
            "所有球员数据": result.player_stats,
            "原始事件明细": result.raw_events,
            "统计警告": _warnings_df(result),
        },
        lang,
    )
    _write_workbook(
        stats_dir / "球员个人数据汇总.xlsx",
        {
            "所有球员数据": result.player_stats,
        },
        lang,
    )

    for team in result.team_stats["球队名"].tolist():
        team_players = result.player_stats[result.player_stats["球队名"] == team].copy()
        team_total = result.team_stats[result.team_stats["球队名"] == team].copy()
        team_events = _team_feature_events(result.raw_events, team)
        _write_workbook(
            stats_dir / f"{safe_filename(team)}_球队数据表.xlsx",
            {
                "本队球员数据": team_players,
                "球队总计数据": team_total,
                "本队精彩事件列表": team_events,
            },
            lang,
        )

    return stats_dir


def _warnings_df(result: StatsResult) -> pd.DataFrame:
    if not result.warnings:
        return pd.DataFrame(columns=["source_row_index", "level", "message"])
    return pd.DataFrame(result.warnings, columns=["source_row_index", "level", "message"])


def _team_feature_events(raw_events: pd.DataFrame, team: str) -> pd.DataFrame:
    if raw_events.empty:
        return raw_events.copy()

    def is_feature(row: pd.Series) -> bool:
        event = row["Event"]
        info = row["Info"]
        if event in {"2分球出手", "3分球出手"}:
            return info == "进球"
        return event in {"助攻", "抢断", "盖帽"}

    mask = (raw_events["Team"] == team) & raw_events.apply(is_feature, axis=1)
    return raw_events.loc[mask].copy()


def _write_workbook(path: Path, sheets: dict[str, pd.DataFrame], lang: str = "zh") -> None:
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for sheet_name, df in sheets.items():
            safe_sheet_name = translate(sheet_name, lang)[:31]
            df = localize_frame(df, lang)
            df.to_excel(writer, index=False, sheet_name=safe_sheet_name)
            worksheet = writer.sheets[safe_sheet_name]
            _style_sheet(worksheet, df)


def _style_sheet(worksheet, df: pd.DataFrame) -> None:
    header_fill = PatternFill("solid", fgColor="1F2937")
    header_font = Font(color="FFFFFF", bold=True)
    thin_orange = PatternFill("solid", fgColor="FFF3E6")

    worksheet.freeze_panes = "A2"
    worksheet.auto_filter.ref = worksheet.dimensions

    for cell in worksheet[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for row in worksheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(horizontal="center", vertical="center")
            if worksheet.cell(row=1, column=cell.column).value in {translate(name, lang) for name in PERCENT_COLUMNS for lang in LANGUAGES}:
                cell.number_format = "0.0%"
            elif worksheet.cell(row=1, column=cell.column).value in {translate("综合评分", lang) for lang in LANGUAGES}:
                cell.number_format = "0.00"
            elif worksheet.cell(row=1, column=cell.column).value in {translate(name, lang) for name in COUNT_COLUMNS for lang in LANGUAGES}:
                cell.number_format = "0"

    if worksheet.max_row >= 2:
        for cell in worksheet[2]:
            if worksheet.title in {translate(name, lang) for name in ("比赛概览", "两队数据对比", "所有球员数据", "本队球员数据") for lang in LANGUAGES}:
                cell.fill = thin_orange

    for idx, column_name in enumerate(df.columns, start=1):
        values = [str(column_name)] + ["" if pd.isna(v) else str(v) for v in df[column_name].tolist()]
        max_len = max((len(value) for value in values), default=8)
        width = min(max(max_len + 4, 10), 32)
        worksheet.column_dimensions[get_column_letter(idx)].width = width

    for row in range(1, worksheet.max_row + 1):
        worksheet.row_dimensions[row].height = 22
