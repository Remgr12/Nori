"""
Guild-related utility functions for Nori bot.

This module contains functions for fetching, processing, and displaying
guild statistics and information.
"""

from datetime import datetime
from typing import Any, Dict, Optional, Tuple

from lib.utils import format_xp
from lib.wynn_api import Guild


RANK_ORDER = ["owner", "chief", "strategist", "captain", "recruiter", "recruit"]
RANK_SYMBOLS = {
    "owner": "*****",
    "chief": "****",
    "strategist": "***",
    "captain": "**",
    "recruiter": "*",
    "recruit": "",
}


def _to_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _format_created(value: Any) -> str:
    if not value:
        return "Unknown"
    text = str(value)
    for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return str(datetime.strptime(text, fmt).date())
        except ValueError:
            continue
    return text


def guild_stats(user_input: str) -> Optional[Tuple[str, str, str, str, str]]:
    """
    Fetch and format guild statistics.

    Args:
        user_input: Guild prefix or name

    Returns:
        Tuple containing (display_string, guild_name, guild_prefix, banner_tier, banner_structure)
        Returns None if guild not found
    """
    guild = Guild()
    guild_data = guild.get_guild_data(user_input)
    if not guild_data:
        return None

    guild_name = str(guild_data.get("name") or "Unknown")
    guild_prefix = str(guild_data.get("prefix") or "N/A")
    created_date = _format_created(guild_data.get("created"))
    members = guild_data.get("members") if isinstance(guild_data.get("members"), dict) else {}
    total_members = _to_int(members.get("total"))

    online_players: Dict[str, Dict[str, str]] = {}
    for rank in RANK_ORDER:
        rank_members = members.get(rank) if isinstance(members.get(rank), dict) else {}
        for player, member_data in rank_members.items():
            if not isinstance(member_data, dict):
                continue
            if member_data.get("online") is True:
                server = str(member_data.get("server") or "N/A")
                online_players[player] = {
                    "Server": server,
                    "Rank": RANK_SYMBOLS.get(rank, ""),
                }

    owner_block = members.get("owner") if isinstance(members.get("owner"), dict) else {}
    owner_name = next(iter(owner_block.keys()), "Unknown")

    display = ""
    display += f"{guild_name} [{guild_prefix}]\n"
    display += f"Owner: {owner_name}\n"
    display += f"Created on {created_date}\n"
    display += f"Level: {_to_int(guild_data.get('level'))} [{_to_int(guild_data.get('xpPercent'))}%]\n"
    display += f"War count: {_to_int(guild_data.get('wars'))}\n"
    display += f"Territory count: {_to_int(guild_data.get('territories'))}\n"
    display += f"Members: {total_members}\n"
    display += f"Online Players: {len(online_players)}/{total_members}\n"

    if online_players:
        max_name_length = max(len(name) for name in online_players.keys())
        max_server_length = max(len(data["Server"]) for data in online_players.values())

        display += "╔" + "═" * (max_server_length + 2) + "╦" + "═" * (max_name_length + 2) + "╦═══════╗\n"
        display += "║ " + "WC".center(max_server_length) + " ║ " + "Player".center(max_name_length) + " ║ Rank  ║\n"
        display += "╠" + "═" * (max_server_length + 2) + "╬" + "═" * (max_name_length + 2) + "╬═══════╣\n"
        for player_name, player_data in online_players.items():
            display += (
                f"║ {player_data['Server'].center(max_server_length)} ║ "
                f"{player_name.center(max_name_length)} ║ {player_data['Rank']:5} ║\n"
            )
        display += "╚" + "═" * (max_server_length + 2) + "╩" + "═" * (max_name_length + 2) + "╩═══════╝\n"

    banner = guild_data.get("banner") if isinstance(guild_data.get("banner"), dict) else {}
    banner_tier = str(banner.get("tier", "0 tier"))
    banner_structure = str(banner.get("structure", "No structure"))
    return display, guild_name, guild_prefix, banner_tier, banner_structure


def xp_list(user_input: str) -> str:
    """
    Generate formatted XP contribution list for a guild.

    Args:
        user_input: Guild prefix or name

    Returns:
        Formatted string displaying top contributors
    """
    guild = Guild()
    guild_contribution = guild.get_guild_member_contribution(user_input)
    if not guild_contribution:
        return "No contribution data available."

    sorted_contribution = sorted(guild_contribution.items(), key=lambda x: x[1], reverse=True)
    xp_ranking = dict(sorted_contribution)

    show_top = 15
    place = 1

    max_name_length = max(17, max(len(name) for name in xp_ranking.keys()))
    max_xp_length = 5
    max_exact_xp_length = 8

    for xp_value in xp_ranking.values():
        formatted_xp = format_xp(xp_value)
        max_xp_length = max(max_xp_length, len(formatted_xp))
        max_exact_xp_length = max(max_exact_xp_length, len(str(xp_value)))

    display = "```json\n"
    display += (
        "╔════╦"
        + "═" * (max_name_length + 2)
        + "╦"
        + "═" * (max_xp_length + 2)
        + "╦"
        + "═" * (max_exact_xp_length + 2)
        + "╗\n"
    )
    display += (
        "║  # ║ Player"
        + " " * (max_name_length - 5)
        + "║  XP"
        + " " * (max_xp_length - 2)
        + "║ Exact XP"
        + " " * (max_exact_xp_length - 7)
        + "║\n"
    )

    for member in xp_ranking:
        if place <= show_top:
            xp_value = xp_ranking[member]
            formatted_xp = format_xp(xp_value)
            display += "╟ {0:2} ║ {1:{2}} ║ {3:>{4}} ║ {5:>{6}} ║\n".format(
                place,
                member,
                max_name_length,
                formatted_xp,
                max_xp_length,
                xp_value,
                max_exact_xp_length,
            )
            place += 1

    display += (
        "╚════╩"
        + "═" * (max_name_length + 2)
        + "╩"
        + "═" * (max_xp_length + 2)
        + "╩"
        + "═" * (max_exact_xp_length + 2)
        + "╝\n"
    )
    display += "```"
    return display
