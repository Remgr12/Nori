"""
Wynncraft API wrapper classes.
Provides interfaces for fetching player, guild, and item data.
"""

from typing import Any, Dict, Optional
from urllib.parse import quote

import requests

from lib.config import WYNN_AUTH_HEADER


TIMEOUT_SECONDS = 20


def _invalid_token_payload(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    error = str(payload.get("error", "")).lower()
    detail = str(payload.get("detail", "")).lower()
    return "invalidtoken" in error or "invalid token" in detail


def _request_json(method: str, url: str, data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    headers = WYNN_AUTH_HEADER if WYNN_AUTH_HEADER else None

    def _send(req_headers: Optional[Dict[str, str]]) -> requests.Response:
        if method.upper() == "POST":
            return requests.post(url, json=data, headers=req_headers, timeout=TIMEOUT_SECONDS)
        return requests.get(url, headers=req_headers, timeout=TIMEOUT_SECONDS)

    try:
        response = _send(headers)
    except requests.RequestException as error:
        return {"error": "RequestException", "detail": str(error)}

    try:
        payload: Dict[str, Any] = response.json()
    except ValueError:
        payload = {"error": "InvalidResponse", "detail": f"Non-JSON response ({response.status_code})"}

    retry_without_auth = bool(headers) and (
        response.status_code in {401, 403} or _invalid_token_payload(payload)
    )
    if not retry_without_auth:
        return payload

    try:
        fallback_response = _send(None)
    except requests.RequestException as error:
        return {"error": "RequestException", "detail": str(error)}
    try:
        fallback_payload: Dict[str, Any] = fallback_response.json()
    except ValueError:
        fallback_payload = {
            "error": "InvalidResponse",
            "detail": f"Non-JSON response ({fallback_response.status_code})",
        }
    return fallback_payload


def _is_valid_player_payload(payload: Any) -> bool:
    return isinstance(payload, dict) and "error" not in payload and bool(payload.get("uuid"))


def _is_valid_guild_payload(payload: Any) -> bool:
    return (
        isinstance(payload, dict)
        and "error" not in payload
        and bool(payload.get("uuid"))
        and isinstance(payload.get("members"), dict)
    )


class Player:
    """Wrapper for Wynncraft Player API"""

    def get_player_main(self, ign):
        """Get basic player data."""
        safe_ign = quote(str(ign).strip())
        api_url = f"https://api.wynncraft.com/v3/player/{safe_ign}"
        return _request_json("GET", api_url)

    def get_player_full(self, ign):
        """Get full player data."""
        safe_ign = quote(str(ign).strip())
        api_url = f"https://api.wynncraft.com/v3/player/{safe_ign}?fullResult"
        return _request_json("GET", api_url)

    def player_uuid(self, ign):
        """Get player UUID."""
        return str(self.get_player_main(ign).get("uuid", ""))

    def online_status(self, ign):
        """Check if player is online."""
        return bool(self.get_player_main(ign).get("online", False))

    def online_server(self, ign):
        """Get player's current server."""
        return self.get_player_main(ign).get("server")

    def war_global(self, ign):
        """Get player's global war stats."""
        global_data = self.get_player_main(ign).get("globalData") or {}
        return int(global_data.get("wars") or 0)

    def mobs_global(self, ign):
        """Get player's global mob kills."""
        global_data = self.get_player_main(ign).get("globalData") or {}
        return int(global_data.get("mobsKilled") or global_data.get("killedMobs") or 0)

    def chest_global(self, ign):
        """Get player's global chests found."""
        global_data = self.get_player_main(ign).get("globalData") or {}
        return int(global_data.get("chestsFound") or 0)

    def raid_global(self, ign):
        """Get player's global raid stats."""
        global_data = self.get_player_main(ign).get("globalData") or {}
        raids = global_data.get("raids") or {}
        raid_list = raids.get("list") or {}
        raid_data = {"total": int(raids.get("total") or 0)}
        if isinstance(raid_list, dict):
            for raid_name, count in raid_list.items():
                raid_data[raid_name] = int(count or 0)
        return raid_data

    def dungeon_global(self, ign):
        """Get player's global dungeon completions."""
        global_data = self.get_player_main(ign).get("globalData") or {}
        dungeons = global_data.get("dungeons") or {}
        return int(dungeons.get("total") or 0)


class Guild:
    """Wrapper for Wynncraft Guild API"""

    def get_prefix_guild(self, prefix):
        """Get guild data by prefix."""
        safe_prefix = quote(str(prefix).strip())
        return _request_json("GET", f"https://api.wynncraft.com/v3/guild/prefix/{safe_prefix}")

    def get_name_guild(self, name):
        """Get guild data by name."""
        safe_name = quote(str(name).strip())
        return _request_json("GET", f"https://api.wynncraft.com/v3/guild/{safe_name}")

    def get_guild_members(self, user_input):
        """Get all guild members."""
        guild_data = self.get_guild_data(user_input)
        if not guild_data:
            return []
        all_players = []
        guild_members = guild_data.get("members") or {}
        ranks = ["owner", "chief", "strategist", "captain", "recruiter", "recruit"]
        for rank in ranks:
            rank_members = guild_members.get(rank) or {}
            for player in rank_members:
                all_players.append(player)
        return all_players

    def get_guild_member_contribution(self, user_input):
        """Get member contributions."""
        guild_data = self.get_guild_data(user_input)
        if not guild_data:
            return {}
        members_contribution = {}
        guild_members = guild_data.get("members") or {}
        ranks = ["owner", "chief", "strategist", "captain", "recruiter", "recruit"]
        for rank in ranks:
            rank_members = guild_members.get(rank) or {}
            for player, rank_data in rank_members.items():
                members_contribution[player] = int((rank_data or {}).get("contributed") or 0)
        return members_contribution

    def guild_list(self):
        """Get list of all guilds."""
        return _request_json("GET", "https://api.wynncraft.com/v3/guild/list/guild")

    def get_guild_data(self, user_input):
        """Get guild data by prefix or name."""
        prefix_data = self.get_prefix_guild(user_input)
        if _is_valid_guild_payload(prefix_data):
            return prefix_data

        name_data = self.get_name_guild(user_input)
        if _is_valid_guild_payload(name_data):
            return name_data
        return None

    def check_guild(self, user_input):
        """Check if guild exists."""
        return "GUILD_FOUND" if self.get_guild_data(user_input) else "NOT_FOUND"


class Items:
    """v3 item wrapping - Synchronous"""

    def fetch(self, url):
        """Fetch data from URL."""
        return _request_json("GET", url)

    def post(self, url, data=None):
        """POST data to URL."""
        if isinstance(data, dict):
            payload = data
        else:
            payload = {}
        return _request_json("POST", url, payload)

    def get_all_items(self):
        """Get all items from database."""
        api_url = "https://api.wynncraft.com/v3/item/database?fullResult"
        return self.fetch(api_url)

    def get_beta_items(self):
        """Get beta items from database."""
        api_url = "https://beta-api.wynncraft.com/v3/item/database?fullResult"
        return self.fetch(api_url)

    def get_metadata(self):
        """Get item metadata."""
        url = "https://api.wynncraft.com/v3/item/metadata"
        return self.fetch(url)

    def item_query(self, data=None):
        """Query items with search parameters."""
        api_url = "https://api.wynncraft.com/v3/item/search?fullResult"
        return self.post(api_url, data)
