"""
Player-related utility functions for Nori bot.

This module contains functions for fetching, processing, and displaying
player statistics and information.
"""

from datetime import datetime
from typing import Any, Dict, Optional, Tuple

from lib.wynn_api import Player


RAID_SHORT_NAMES = {
    "Nest of the Grootslangs": "NOG",
    "The Nameless Anomaly": "TNA",
    "The Canyon Colossus": "TCC",
    "Orphion's Nexus of Light": "NOL",
}


def _to_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _format_wynn_datetime(value: Any) -> str:
    if not value:
        return "Unknown"
    text = str(value)
    for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    return text


def player_stats(ign: str) -> Optional[Tuple[str, bool, str]]:
    """
    Fetch and format player statistics.

    Args:
        ign: Player in-game name

    Returns:
        Tuple containing (display_string, online_status, player_uuid)
        Returns None if player not found
    """
    player = Player()
    player_data = player.get_player_main(ign)
    if not isinstance(player_data, dict) or player_data.get("error"):
        return None

    player_uuid = str(player_data.get("uuid", "")).strip()
    if not player_uuid:
        return None
    online_status = bool(player_data.get("online", False))

    rank_map = {
        "vip": "VIP",
        "vipplus": "VIP+",
        "hero": "Hero",
        "champion": "Champion",
    }
    rank_value = str(player_data.get("rank", "Player"))
    if rank_value == "Player":
        support_rank = str(player_data.get("supportRank") or "").lower()
        game_rank = rank_map.get(support_rank, "None")
    else:
        game_rank = str(player_data.get("shortenedRank") or rank_value)

    first_joined = _format_wynn_datetime(player_data.get("firstJoin"))
    last_joined = _format_wynn_datetime(player_data.get("lastJoin"))

    global_data = player_data.get("globalData") if isinstance(player_data.get("globalData"), dict) else {}
    raids = global_data.get("raids") if isinstance(global_data.get("raids"), dict) else {}
    raids_list = raids.get("list") if isinstance(raids.get("list"), dict) else {}
    raid_total = _to_int(raids.get("total"))
    dungeons = global_data.get("dungeons") if isinstance(global_data.get("dungeons"), dict) else {}
    dungeon_total = _to_int(dungeons.get("total"))

    guild_data = player_data.get("guild") if isinstance(player_data.get("guild"), dict) else None

    display = ""
    if online_status:
        online_server = str(player_data.get("server") or "Unknown")
        display += f"[{game_rank}] {ign} is on {online_server}\n"
    else:
        display += f"[{game_rank}] {ign} is offline\n"

    if guild_data:
        guild_prefix = str(guild_data.get("prefix") or "N/A")
        guild_name = str(guild_data.get("name") or "Unknown")
        guild_rank = str(guild_data.get("rank") or "Member")
        display += f"Guild: [{guild_prefix}] {guild_name} | {guild_rank}\n"
    else:
        display += "Guild: N/A\n"

    display += f"First Joined: {first_joined}\n"
    display += f"Last Seen: {last_joined}\n"
    display += f"Mobs Killed: {_to_int(global_data.get('mobsKilled') or global_data.get('killedMobs'))}\n"
    display += f"Chests Opened: {_to_int(global_data.get('chestsFound'))}\n"
    display += f"Playtime: {_to_int(player_data.get('playtime'))} hours\n"
    display += f"War Count: {_to_int(global_data.get('wars'))}\n"

    pvp = global_data.get("pvp") if isinstance(global_data.get("pvp"), dict) else {}
    pvp_kills = _to_int(pvp.get("kills"))
    pvp_deaths = _to_int(pvp.get("deaths"))
    kd_ratio = round(pvp_kills / pvp_deaths, 2) if pvp_kills > 0 and pvp_deaths > 0 else 0
    display += f"PvP: {pvp_kills} K / {pvp_deaths} D [{kd_ratio}]\n"
    display += f"Quests Total: {_to_int(global_data.get('completedQuests'))}\n"
    display += f"Total Level: {_to_int(global_data.get('totalLevel'))}\n"

    raid_rows = []
    for raid_name, count in raids_list.items():
        short_name = RAID_SHORT_NAMES.get(raid_name, raid_name[:12])
        raid_rows.append((short_name, _to_int(count)))
    raid_rows.sort(key=lambda row: row[0])

    max_name_width = max([len("Content"), len("Dungeons"), len("All Raids")] + [len(name) for name, _ in raid_rows])
    max_value_width = max(
        [len("Clears"), len(str(dungeon_total)), len(str(raid_total))]
        + [len(str(value)) for _, value in raid_rows]
    )
    border_width_1 = max_name_width + 2
    border_width_2 = max_value_width + 2

    display += "╔" + "═" * border_width_1 + "╦" + "═" * border_width_2 + "╗\n"
    display += f"║ {'Content'.center(max_name_width)} ║ {'Clears'.center(max_value_width)} ║\n"
    display += "╠" + "═" * border_width_1 + "╬" + "═" * border_width_2 + "╣\n"

    for raid_name, count in raid_rows:
        display += f"║ {raid_name.ljust(max_name_width)} ║ {str(count).rjust(max_value_width)} ║\n"
    display += f"║ {'Dungeons'.ljust(max_name_width)} ║ {str(dungeon_total).rjust(max_value_width)} ║\n"
    display += f"║ {'All Raids'.ljust(max_name_width)} ║ {str(raid_total).rjust(max_value_width)} ║\n"
    display += "╚" + "═" * border_width_1 + "╩" + "═" * border_width_2 + "╝\n"

    return display, online_status, player_uuid


async def fetch_player_data(ign: str) -> Dict[str, Any]:
    """
    Fetch comprehensive player data for leaderboard purposes.

    Args:
        ign: Player in-game name

    Returns:
        Dictionary containing player statistics
    """
    player = Player()
    raid_stats = player.raid_global(ign)
    dungeon_stats = player.dungeon_global(ign)
    chest_stats = player.chest_global(ign)
    mob_stats = player.mobs_global(ign)
    war_stats = player.war_global(ign)

    player_info = {
        "raids_total": _to_int(raid_stats.get("total")),
        "tna": _to_int(raid_stats.get("The Nameless Anomaly")),
        "tcc": _to_int(raid_stats.get("The Canyon Colossus")),
        "nol": _to_int(raid_stats.get("Orphion's Nexus of Light")),
        "nog": _to_int(raid_stats.get("Nest of the Grootslangs")),
        "dungeons": _to_int(dungeon_stats),
        "chests": _to_int(chest_stats),
        "mobs": _to_int(mob_stats),
        "wars": _to_int(war_stats),
    }
    return player_info
