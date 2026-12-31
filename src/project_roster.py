from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.utils import clean_text


TEAM_KEYS = ("A", "B", "C", "D", "E", "F")


def load_project_roster(
    match_dir: Path, config: dict[str, Any]
) -> tuple[list[dict[str, str]], list[str]]:
    project_path = match_dir / "project.json"
    if not project_path.exists():
        return [], []

    try:
        with project_path.open("r", encoding="utf-8") as file:
            project = json.load(file)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [], [f"project.json 名单读取失败，已继续使用 events.csv：{exc}"]

    if not isinstance(project, dict):
        return [], ["project.json 不是对象，已继续使用 events.csv。"]
    return normalize_project_roster(project, config), []


def normalize_project_roster(
    project: dict[str, Any], config: dict[str, Any]
) -> list[dict[str, str]]:
    snapshot = project.get("roster_snapshot")
    if not isinstance(snapshot, dict):
        return []

    team_names = _project_team_names(project, config)
    normalized: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for key in TEAM_KEYS:
        entries = snapshot.get(key)
        if not isinstance(entries, list):
            continue
        team_name = team_names.get(key) or f"Team {key}"
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            player_name = clean_text(entry.get("name"))
            if not player_name:
                continue
            identity = (team_name, player_name)
            if identity in seen:
                continue
            seen.add(identity)
            normalized.append(
                {
                    "team": team_name,
                    "name": player_name,
                    "number": clean_text(entry.get("number")),
                    "display_name": clean_text(
                        entry.get("displayName") or entry.get("display_name")
                    ),
                    "position": clean_text(entry.get("position")),
                }
            )
    return normalized


def _project_team_names(
    project: dict[str, Any], config: dict[str, Any]
) -> dict[str, str]:
    explicit = project.get("team_names")
    explicit = explicit if isinstance(explicit, dict) else {}
    metadata = project.get("match_metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    game = config.get("game")
    game = game if isinstance(game, dict) else {}
    system_type = clean_text(metadata.get("systemType")).lower()

    team_a_fallback = (
        metadata.get("personalName") if system_type == "personal" else None
    )
    candidates = {
        "A": (
            explicit.get("A"),
            game.get("team_a_name"),
            metadata.get("teamAName"),
            team_a_fallback,
            "Team A",
        ),
        "B": (
            explicit.get("B"),
            game.get("team_b_name"),
            metadata.get("teamBName"),
            "Team B",
        ),
        "C": (
            explicit.get("C"),
            metadata.get("teamCName"),
            "Team C",
        ),
        "D": (
            explicit.get("D"),
            metadata.get("teamDName"),
            "Team D",
        ),
    }
    for key in ("E", "F"):
        candidates[key] = (explicit.get(key), metadata.get(f"team{key}Name"), f"Team {key}")
    return {
        key: next(
            (cleaned for value in values if (cleaned := clean_text(value))),
            f"Team {key}",
        )
        for key, values in candidates.items()
    }
