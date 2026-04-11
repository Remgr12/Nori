"""
Server-related utility functions for Nori bot.

This module contains functions for fetching server information,
uptime calculations, and soul point timers.
"""

import time
from datetime import timedelta
from typing import Any, Dict, Tuple

import requests

from lib.config import WYNN_AUTH_HEADER


TIMEOUT_SECONDS = 20


def _request_json(url: str) -> Dict[str, Any]:
    headers = WYNN_AUTH_HEADER if WYNN_AUTH_HEADER else None

    try:
        response = requests.get(url, headers=headers, timeout=TIMEOUT_SECONDS)
    except requests.RequestException:
        return {}
    try:
        payload = response.json()
    except ValueError:
        return {}

    invalid_auth = bool(headers) and response.status_code in {401, 403}
    if isinstance(payload, dict):
        error = str(payload.get("error", "")).lower()
        detail = str(payload.get("detail", "")).lower()
        if "invalidtoken" in error or "invalid token" in detail:
            invalid_auth = True

    if invalid_auth:
        try:
            fallback = requests.get(url, timeout=TIMEOUT_SECONDS)
            payload = fallback.json()
        except (requests.RequestException, ValueError):
            return {}
    return payload if isinstance(payload, dict) else {}


def get_server() -> Dict[str, list]:
    """
    Get current server player distribution.

    Returns:
        Dictionary mapping server names to lists of player IGNs
    """
    payload = _request_json("https://api.wynncraft.com/v3/player")
    server_data = payload.get("players")
    if not isinstance(server_data, dict):
        return {}

    online_data: Dict[str, list] = {}
    for ign, server in server_data.items():
        if not isinstance(server, str) or not server:
            continue
        online_data.setdefault(server, []).append(ign)

    return online_data


def get_uptime() -> Dict[str, Tuple[str, str]]:
    """
    Get server uptime and soul point timer information.

    Returns:
        Dictionary mapping server names to (uptime, soul_timer) tuples
    """
    payload = _request_json("https://nori.fish/api/uptime")
    data = payload.get("servers")
    if not isinstance(data, dict):
        return {}

    world_uptime: Dict[str, Tuple[str, str]] = {}
    now = int(time.time())
    for world, info in data.items():
        if not isinstance(info, dict):
            continue
        up = info.get("initial")
        try:
            up_int = int(up)
        except (TypeError, ValueError):
            continue
        uptime_s = max(now - up_int, 0)
        uptime = str(timedelta(seconds=uptime_s))
        soul_point = 1200 - (uptime_s - 1200) % 1200
        soul_timer = str(timedelta(seconds=soul_point))
        world_uptime[world] = (uptime, soul_timer)
    return world_uptime


def soul_timer() -> str:
    """
    Generate formatted soul point timer display.

    Returns:
        Formatted string showing soul point timers for all servers
    """
    index = 0
    showed_servers = 19
    server_list = get_server()
    server_time = get_uptime()
    if not server_list or not server_time:
        return "Unable to fetch server/soul timer data right now."

    valid_worlds = [world for world in server_list if world in server_time]
    if not valid_worlds:
        return "Unable to match uptime data to active worlds right now."

    timer = "```json\n"
    timer += "+----+--------+----------+------------+\n"
    timer += "| #  | Server | Players  | Soul Point |\n"
    timer += "+----+--------+----------+------------+\n"

    for world_id in sorted(valid_worlds, key=lambda world: server_time[world][1]):
        if index > showed_servers:
            break
        player_count = len(server_list.get(world_id, []))
        _, soul_time = server_time.get(world_id, ("N/A", "N/A"))
        timer += "| {:<2s} | {:<6s} | {:>5d}/50 | {:>10} |\n".format(
            str(index + 1),
            world_id,
            player_count,
            soul_time,
        )
        index += 1

    timer += "+----+--------+----------+------------+\n"
    timer += "```"

    return timer
