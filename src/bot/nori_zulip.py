import html
import json
import logging
import os
import random
import re
import shlex
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import quote

import requests
import zulip
from dotenv import load_dotenv

from lib.config import ENGINE, MODE, VERSION
from lib.guild_utils import guild_stats
from lib.player_utils import player_stats
from lib.server_utils import get_server, get_uptime, soul_timer
from lib.tower_utils import hq_stats, tower_stats


LOGGER = logging.getLogger("nori-zulip")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(name)s: %(message)s",
)

START_TIME = time.time()
NORI_WEB_BASE = os.getenv("NORI_WEB_BASE", "https://nori.fish").rstrip("/")
MYTHIC_CACHE_SECONDS = 300
SECONDS_PER_WEEK = 604800

RAID_ALIASES = {
    "all": "raids_total",
    "total": "raids_total",
    "raids_total": "raids_total",
    "tna": "tna",
    "tcc": "tcc",
    "nol": "nol",
    "nog": "nog",
}
RAID_LABELS = {
    "raids_total": "All Raids",
    "tna": "The Nameless Anomaly",
    "tcc": "The Canyon Colossus",
    "nol": "Nexus of Light",
    "nog": "Nest of the Grootslangs",
}

STAT_ALIASES = {
    "chest": "chests",
    "chests": "chests",
    "mob": "mobs",
    "mobs": "mobs",
    "war": "wars",
    "wars": "wars",
    "dungeon": "dungeons",
    "dungeons": "dungeons",
    "playtime": "playtime",
    "pvp": "pvp_kills",
    "pvp_kills": "pvp_kills",
    "quests": "quests",
    "quest": "quests",
    "level": "levels",
    "levels": "levels",
}
STAT_LABELS = {
    "chests": "Chests",
    "mobs": "Kills",
    "wars": "Wars",
    "dungeons": "Dungeons",
    "playtime": "Hours",
    "pvp_kills": "PvP Kills",
    "quests": "Quests",
    "levels": "Levels",
}

PROFESSION_ALIASES = {
    "mining": "mining",
    "fishing": "fishing",
    "woodcutting": "woodcutting",
    "farming": "farming",
    "woodworking": "woodworking",
    "weaponsmithing": "weaponsmithing",
    "tailoring": "tailoring",
    "alchemism": "alchemism",
    "cooking": "cooking",
    "jeweling": "jeweling",
    "scribing": "scribing",
    "armouring": "armouring",
    "total": "professionsGlobal",
    "global": "professionsGlobal",
    "professionsglobal": "professionsGlobal",
}
PROFESSION_LABELS = {
    "mining": "Mining",
    "fishing": "Fishing",
    "woodcutting": "Woodcutting",
    "farming": "Farming",
    "woodworking": "Woodworking",
    "weaponsmithing": "Weaponsmithing",
    "tailoring": "Tailoring",
    "alchemism": "Alchemism",
    "cooking": "Cooking",
    "jeweling": "Jeweling",
    "scribing": "Scribing",
    "armouring": "Armouring",
    "professionsGlobal": "Total Profession",
}

KNOWN_LOOTPOOL_KEYS = {
    "Shiny",
    "Mythic",
    "Fabled",
    "Legendary",
    "Rare",
    "Unique",
    "Misc",
}

# Aliases that should trigger the bot when mentioned in any message
BOT_MENTION_ALIASES = ["@**Nori**", "@**dernal|12**"]
NORI_COMMAND_ROOTS = {
    "help",
    "h",
    "ping",
    "nori",
    "info",
    "status",
    "player",
    "guild",
    "uptime",
    "soul",
    "hq",
    "tower",
    "gxp",
    "lb",
    "item",
    "build",
}


def build_help_text(prefix: str) -> str:
    return f"""Nori Zulip commands:

`{prefix}help`
`{prefix}ping`
`{prefix}nori`
`{prefix}player <username>`
`{prefix}guild <prefix_or_name>`
`{prefix}uptime`
`{prefix}soul`
`{prefix}hq links=<n> ext=<n> [damage=11] [attack=11] [hp=11] [defense=11]`
`{prefix}tower links=<n> [damage=11] [attack=11] [hp=11] [defense=11]`
`{prefix}gxp [level=<n>]`
`{prefix}lb raid <all|tna|tcc|nol|nog> [page=<n>] [size=<n>]`
`{prefix}lb stat <chests|mobs|wars|dungeons|playtime|pvp_kills|quests|levels> [page=<n>] [size=<n>]`
`{prefix}lb profession <profession|professionsGlobal> [page=<n>] [size=<n>]`
`{prefix}build search <keywords>`
`{prefix}item search <name>`
`{prefix}item roll <name> [amp=<0-20>]`
`{prefix}item changelog [item|ingredient] [date=YYYY-MM-DD]`
`{prefix}item check <encoded_item>`
`{prefix}item weigh <encoded_item>`
`{prefix}item scale <mythic_name>`
`{prefix}item evaluate <mythic_name> <stat1> [stat2 ... stat7]`
`{prefix}item pc ...` / `{prefix}item pricecheck ...`
`{prefix}item sales <name> <price_in_stacks>`
`{prefix}item lootpool [region=<name>]`
`{prefix}item history <name>`
"""


def build_item_help_text(prefix: str) -> str:
    return f"""Item subcommands:

`{prefix}item search <name>`
`{prefix}item roll <name> [amp=<0-20>]`
`{prefix}item changelog [item|ingredient] [date=YYYY-MM-DD]`
`{prefix}item check <encoded_item>`
`{prefix}item weigh <encoded_item>`
`{prefix}item scale <mythic_name>`
`{prefix}item evaluate <mythic_name> <stat1> [stat2 ... stat7]`
`{prefix}item pc ...` / `{prefix}item pricecheck ...`
`{prefix}item sales <name> <price_in_stacks>`
`{prefix}item lootpool [region=<name>]`
`{prefix}item history <name>`
"""


def normalize_message_content(content: str) -> str:
    stripped = re.sub(r"<[^>]+>", "", content or "")
    stripped = html.unescape(stripped)
    stripped = re.sub(r"\s+", " ", stripped)
    return stripped.strip()


def strip_leading_mentions(content: str) -> str:
    remaining = content.strip()
    while remaining.startswith("@"):
        mention_match = re.match(r"^@\*\*[^*]+\*\*", remaining)
        if not mention_match:
            mention_match = re.match(r"^@[^\s,:;]+", remaining)
        if not mention_match:
            break
        remaining = remaining[mention_match.end() :].lstrip(" \t,:;.-")
    return remaining.strip()


def parse_kv_args(tokens: Sequence[str]) -> Tuple[Dict[str, str], List[str]]:
    kv: Dict[str, str] = {}
    positional: List[str] = []
    for token in tokens:
        if "=" in token:
            key, value = token.split("=", 1)
            kv[key.strip().lower()] = value.strip()
        else:
            positional.append(token)
    return kv, positional


def parse_int(name: str, value: str) -> int:
    try:
        return int(value)
    except ValueError as error:
        raise ValueError(
            f"Invalid `{name}` value: `{value}` (expected integer)"
        ) from error


def parse_float(name: str, value: str) -> float:
    try:
        return float(value)
    except ValueError as error:
        raise ValueError(
            f"Invalid `{name}` value: `{value}` (expected number)"
        ) from error


def format_compact_number(value: float) -> str:
    sign = "-" if value < 0 else ""
    number = abs(value)
    if number >= 1_000_000_000_000:
        return f"{sign}{number / 1_000_000_000_000:.1f}T"
    if number >= 1_000_000_000:
        return f"{sign}{number / 1_000_000_000:.0f}B"
    if number >= 1_000_000:
        return f"{sign}{number / 1_000_000:.0f}M"
    if number >= 1_000:
        return f"{sign}{number / 1_000:.0f}K"
    if value.is_integer():
        return f"{int(value)}"
    return f"{value:.2f}"


def format_exact_number(value: Any) -> str:
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, float):
        if value.is_integer():
            return f"{int(value):,}"
        return f"{value:,.2f}"
    return str(value)


def round_half_up(value: float) -> int:
    return int(value + 0.5) if value >= 0 else int(value - 0.5)


def prettify_stat(stat_name: str) -> str:
    value = stat_name.replace("_", " ")
    value = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", value)
    value = value.replace("Pvp", "PvP")
    return value.title()


def truncate_text(value: str, width: int) -> str:
    if len(value) <= width:
        return value
    if width <= 3:
        return value[:width]
    return value[: width - 3] + "..."


class NoriZulipBot:
    def __init__(self, client: zulip.Client, prefix: str):
        self.client = client
        self.prefix = prefix
        self.self_email = self._resolve_self_email()
        self.api_base = os.getenv("NORI_API_BASE", NORI_WEB_BASE).rstrip("/")

        timeout_raw = os.getenv("NORI_ZULIP_HTTP_TIMEOUT", "20")
        try:
            self.http_timeout = max(5.0, float(timeout_raw))
        except ValueError:
            self.http_timeout = 20.0

        size_raw = os.getenv("NORI_ZULIP_PAGE_SIZE", "10")
        try:
            page_size = int(size_raw)
        except ValueError:
            page_size = 10
        self.default_page_size = min(25, max(1, page_size))

        self._mythic_cache: Optional[Tuple[float, Dict[str, Any]]] = None

        self._data_dirs = self._candidate_data_dirs()
        self._data_dir = self._ensure_data_dir()
        self._sales_path = self._data_dir / "sales_data.json"
        self._lootpool_history_path = self._resolve_existing_file(
            "lootpool_history.json"
        )

    def _candidate_data_dirs(self) -> List[Path]:
        candidates: List[Path] = []
        env_path = os.getenv("NORI_DATA_PATH")
        if env_path:
            candidates.append(Path(env_path).expanduser())

        repo_root = Path(__file__).resolve().parents[2]
        candidates.append(repo_root / "data")
        candidates.append(Path(__file__).resolve().parent.parent / "data")
        candidates.append(Path(__file__).resolve().parent / "data")

        unique: List[Path] = []
        seen: set = set()
        for path in candidates:
            key = str(path)
            if key not in seen:
                seen.add(key)
                unique.append(path)
        return unique

    def _ensure_data_dir(self) -> Path:
        for path in self._data_dirs:
            if path.exists() and path.is_dir():
                return path

        target = self._data_dirs[0]
        try:
            target.mkdir(parents=True, exist_ok=True)
            return target
        except OSError:
            fallback = Path("/tmp/nori-zulip-data")
            fallback.mkdir(parents=True, exist_ok=True)
            return fallback

    def _resolve_existing_file(self, filename: str) -> Optional[Path]:
        for directory in self._data_dirs:
            candidate = directory / filename
            if candidate.exists() and candidate.is_file():
                return candidate
        return None

    def _resolve_self_email(self) -> Optional[str]:
        candidates = []
        if hasattr(self.client, "get_profile"):
            candidates.append(lambda: self.client.get_profile())
        if hasattr(self.client, "get_profile_data"):
            candidates.append(lambda: self.client.get_profile_data())
            candidates.append(lambda: self.client.get_profile_data({}))
        for candidate in candidates:
            try:
                result = candidate()
                if isinstance(result, dict):
                    if result.get("email"):
                        return result["email"]
                    user = result.get("user")
                    if isinstance(user, dict) and user.get("email"):
                        return user["email"]
            except TypeError:
                continue
            except Exception:
                continue
        return None

    def _register_queue(self) -> Tuple[str, int]:
        attempts = [
            lambda: self.client.register(event_types=["message"]),
            lambda: self.client.register({"event_types": ["message"]}),
        ]
        for attempt in attempts:
            try:
                result = attempt()
                if result.get("result") == "success":
                    return result["queue_id"], result["last_event_id"]
            except TypeError:
                continue
        raise RuntimeError("Failed to register Zulip event queue.")

    def _get_events(self, queue_id: str, last_event_id: int) -> Dict[str, Any]:
        payload = {
            "queue_id": queue_id,
            "last_event_id": last_event_id,
            "dont_block": False,
        }
        attempts = [
            lambda: self.client.get_events(**payload),
            lambda: self.client.get_events(payload),
        ]
        last_error: Optional[Exception] = None
        for attempt in attempts:
            try:
                return attempt()
            except Exception as error:
                last_error = error
        raise RuntimeError(f"Failed to fetch events: {last_error}")

    def _api_url(self, path: str) -> str:
        return f"{self.api_base}/{path.lstrip('/')}"

    def _api_get_json(self, path: str) -> Any:
        response = requests.get(
            self._api_url(path),
            timeout=self.http_timeout,
            headers={"User-Agent": "nori-zulip/1.0"},
        )
        response.raise_for_status()
        payload = response.json()
        if isinstance(payload, dict) and payload.get("error"):
            raise ValueError(payload["error"])
        return payload

    def _api_get_text(self, path: str) -> str:
        response = requests.get(
            self._api_url(path),
            timeout=self.http_timeout,
            headers={"User-Agent": "nori-zulip/1.0"},
        )
        response.raise_for_status()
        return response.text

    def _api_post_json(self, path: str, payload: Dict[str, Any]) -> Any:
        response = requests.post(
            self._api_url(path),
            json=payload,
            timeout=self.http_timeout,
            headers={"User-Agent": "nori-zulip/1.0"},
        )
        response.raise_for_status()
        return response.json()

    def _get_mythic_data(self) -> Dict[str, Any]:
        now = time.time()
        if self._mythic_cache and now - self._mythic_cache[0] < MYTHIC_CACHE_SECONDS:
            return self._mythic_cache[1]

        payload = self._api_get_json("/api/item/mythic")
        if not isinstance(payload, dict):
            raise ValueError("Unexpected mythic data format.")
        self._mythic_cache = (now, payload)
        return payload

    def _reply_base(self, message: Dict[str, Any]) -> Dict[str, Any]:
        if message.get("type") == "stream":
            recipient = message.get("display_recipient")
            stream_name = recipient if isinstance(recipient, str) else str(recipient)
            topic = message.get("topic") or message.get("subject") or "Nori"
            return {"type": "stream", "to": stream_name, "topic": topic}
        return {"type": "private", "to": [message.get("sender_email")]}

    def _chunk_text(self, content: str, limit: int = 9000) -> Iterable[str]:
        if len(content) <= limit:
            yield content
            return

        remaining = content
        while remaining:
            if len(remaining) <= limit:
                yield remaining
                break
            split_at = remaining.rfind("\n", 0, limit)
            if split_at < int(limit * 0.6):
                split_at = limit
            yield remaining[:split_at]
            remaining = remaining[split_at:].lstrip("\n")

    def _send_text(self, message: Dict[str, Any], content: str) -> None:
        for chunk in self._chunk_text(content):
            payload = self._reply_base(message)
            payload["content"] = chunk
            self.client.send_message(payload)

    def _execute_command(self, message: Dict[str, Any], handler, *args: Any) -> None:
        try:
            handler(message, *args)
        except ValueError as error:
            self._send_text(message, str(error))
        except requests.RequestException as error:
            LOGGER.warning("Nori API request failed: %s", error)
            self._send_text(message, f"Nori API request failed: `{error}`")
        except json.JSONDecodeError as error:
            LOGGER.warning("Failed to parse JSON response: %s", error)
            self._send_text(message, f"Nori API returned invalid JSON: `{error}`")
        except Exception as error:
            LOGGER.exception("Command execution failed: %s", error)
            self._send_text(message, f"Command failed: `{error}`")

    def _cmd_help(self, message: Dict[str, Any]) -> None:
        self._send_text(message, build_help_text(self.prefix))

    def _cmd_ping(self, message: Dict[str, Any]) -> None:
        self._send_text(message, "Pong.")

    def _cmd_nori(self, message: Dict[str, Any]) -> None:
        elapsed = int(time.time() - START_TIME)
        hours, rem = divmod(elapsed, 3600)
        minutes, seconds = divmod(rem, 60)
        info = (
            f"**Nori Zulip Bot**\n"
            f"- Version: `{VERSION}`\n"
            f"- Mode: `{MODE}`\n"
            f"- Engine: `{ENGINE}`\n"
            f"- Uptime: `{hours:02d}:{minutes:02d}:{seconds:02d}`"
        )
        self._send_text(message, info)

    def _cmd_player(self, message: Dict[str, Any], username: str) -> None:
        stats = player_stats(username)
        if not stats:
            self._send_text(message, f"Player not found: `{username}`")
            return
        display, online_status, player_uuid = stats
        status = "online" if online_status else "offline"
        output = (
            f"**{username}** ({status})\nUUID: `{player_uuid}`\n```text\n{display}\n```"
        )
        self._send_text(message, output)

    def _cmd_guild(self, message: Dict[str, Any], name_or_prefix: str) -> None:
        stats = guild_stats(name_or_prefix)
        if not stats:
            self._send_text(message, f"Guild not found: `{name_or_prefix}`")
            return
        display, guild_name, guild_prefix, banner_tier, banner_structure = stats
        output = (
            f"**{guild_name} ({guild_prefix})**\n"
            f"Banner: tier `{banner_tier}` `{banner_structure}`\n"
            f"```text\n{display}\n```"
        )
        self._send_text(message, output)

    def _cmd_uptime(self, message: Dict[str, Any]) -> None:
        try:
            server_map = get_server()
            uptime_map = get_uptime()
        except Exception as error:
            LOGGER.warning("Failed to fetch uptime data: %s", error)
            self._send_text(message, "Failed to fetch uptime data.")
            return

        if not server_map or not uptime_map:
            self._send_text(message, "Failed to fetch uptime data.")
            return

        valid_servers = sorted(set(server_map.keys()) & set(uptime_map.keys()))
        lines = ["```text", "#  WC     Players   Uptime"]
        for index, world in enumerate(valid_servers[:20], 1):
            player_count = len(server_map.get(world, []))
            uptime_value = uptime_map.get(world, ("N/A", "N/A"))[0]
            lines.append(f"{index:>2} {world:<8} {player_count:>7}/50  {uptime_value}")
        lines.append("```")
        self._send_text(message, "\n".join(lines))

    def _cmd_soul(self, message: Dict[str, Any]) -> None:
        timer = soul_timer()
        self._send_text(message, timer)

    def _cmd_hq(self, message: Dict[str, Any], tokens: Sequence[str]) -> None:
        kv, positional = parse_kv_args(tokens)
        if positional and "links" not in kv:
            kv["links"] = positional[0]
        if len(positional) > 1 and "ext" not in kv:
            kv["ext"] = positional[1]

        if "links" not in kv or "ext" not in kv:
            self._send_text(
                message,
                f"Usage: `{self.prefix}hq links=<n> ext=<n> [damage=11] [attack=11] [hp=11] [defense=11]`",
            )
            return

        links = parse_int("links", kv["links"])
        ext = parse_int("ext", kv["ext"])
        damage = parse_int("damage", kv.get("damage", "11"))
        attack = parse_int("attack", kv.get("attack", "11"))
        hp = parse_int("hp", kv.get("hp", "11"))
        defense = parse_int("defense", kv.get("defense", "11"))

        display = hq_stats(links, ext, damage, attack, hp, defense)
        output = (
            f"**HQ Tower Stats**\n"
            f"Links `{links}`, Externals `{ext}`, Upgrades `{damage}/{attack}/{hp}/{defense}`\n"
            f"```text\n{display}\n```"
        )
        self._send_text(message, output)

    def _cmd_tower(self, message: Dict[str, Any], tokens: Sequence[str]) -> None:
        kv, positional = parse_kv_args(tokens)
        if positional and "links" not in kv:
            kv["links"] = positional[0]
        if "links" not in kv:
            self._send_text(
                message,
                f"Usage: `{self.prefix}tower links=<n> [damage=11] [attack=11] [hp=11] [defense=11]`",
            )
            return

        links = parse_int("links", kv["links"])
        damage = parse_int("damage", kv.get("damage", "11"))
        attack = parse_int("attack", kv.get("attack", "11"))
        hp = parse_int("hp", kv.get("hp", "11"))
        defense = parse_int("defense", kv.get("defense", "11"))

        display = tower_stats(links, damage, attack, hp, defense)
        output = (
            f"**Tower Stats**\n"
            f"Links `{links}`, Upgrades `{damage}/{attack}/{hp}/{defense}`\n"
            f"```text\n{display}\n```"
        )
        self._send_text(message, output)

    @staticmethod
    def _guild_xp_requirement(level: int) -> int:
        return round(1.15 ** (level - 1) * (20000 + 20000 / 0.15) - 20000 / 0.15)

    def _cmd_gxp(self, message: Dict[str, Any], tokens: Sequence[str]) -> None:
        kv, positional = parse_kv_args(tokens)
        level_value = kv.get("level")
        if not level_value and positional:
            level_value = positional[0]

        if not level_value:
            milestones = [1, 10, 25, 50, 75, 100, 125, 130]
            lines = ["```text", "Lvl   Required XP"]
            for lvl in milestones:
                req = self._guild_xp_requirement(lvl)
                lines.append(
                    f"{lvl:>3}   {format_exact_number(req):>15} ({format_compact_number(float(req))})"
                )
            lines.append("```")
            output = (
                f"Usage: `{self.prefix}gxp level=<n>`\n"
                f"Example: `{self.prefix}gxp 105`\n"
                f"{chr(10).join(lines)}"
            )
            self._send_text(message, output)
            return

        level = parse_int("level", level_value)
        if level < 1 or level > 500:
            raise ValueError("`level` must be between 1 and 500.")

        requirement = self._guild_xp_requirement(level)
        cumulative = sum(self._guild_xp_requirement(lvl) for lvl in range(1, level + 1))

        nearby_start = max(1, level - 2)
        nearby_end = min(500, level + 2)
        lines = ["```text", "Lvl   Required XP"]
        for lvl in range(nearby_start, nearby_end + 1):
            req = self._guild_xp_requirement(lvl)
            lines.append(
                f"{lvl:>3}   {format_exact_number(req):>15} ({format_compact_number(float(req))})"
            )
        lines.append("```")

        output = (
            f"**Guild XP Requirements**\n"
            f"Level `{level}` requires `{format_exact_number(requirement)}` XP ({format_compact_number(float(requirement))}).\n"
            f"Cumulative level `1` to `{level}` is `{format_exact_number(cumulative)}` XP ({format_compact_number(float(cumulative))}).\n"
            f"{chr(10).join(lines)}"
        )
        self._send_text(message, output)

    def _parse_page_size(
        self, tokens: Sequence[str]
    ) -> Tuple[Dict[str, str], List[str], int, int]:
        kv, positional = parse_kv_args(tokens)
        page = parse_int("page", kv.get("page", "1"))
        size = parse_int("size", kv.get("size", str(self.default_page_size)))
        if page < 1:
            raise ValueError("`page` must be >= 1.")
        if size < 1:
            raise ValueError("`size` must be >= 1.")
        return kv, positional, page, min(25, size)

    @staticmethod
    def _coerce_number(value: Any) -> Any:
        if isinstance(value, (int, float)):
            return value
        if isinstance(value, str):
            if re.fullmatch(r"-?\d+", value):
                return int(value)
            if re.fullmatch(r"-?\d+\.\d+", value):
                return float(value)
        return value

    @staticmethod
    def _find_case_insensitive_key(data: Dict[str, Any], lookup: str) -> Optional[str]:
        target = lookup.lower()
        for key in data.keys():
            if key.lower() == target:
                return key
        return None

    @staticmethod
    def _paginate(
        entries: Sequence[Any], page: int, page_size: int
    ) -> Tuple[List[Any], int, int, int, int]:
        total = len(entries)
        if total == 0:
            return [], 1, 1, 0, 0
        total_pages = (total + page_size - 1) // page_size
        current_page = min(max(1, page), total_pages)
        start = (current_page - 1) * page_size
        end = start + page_size
        return list(entries[start:end]), current_page, total_pages, total, start

    def _format_two_column_leaderboard(
        self, entries: Sequence[Tuple[str, Any]], page: int, page_size: int, label: str
    ) -> Tuple[str, int, int, int]:
        paged, current_page, total_pages, total, start = self._paginate(
            entries, page, page_size
        )
        if not paged:
            return "No leaderboard entries found.", current_page, total_pages, total

        name_width = 24
        value_width = max(len(label), 8)
        lines = [
            "```text",
            f"#  {'Player'.ljust(name_width)}  {label.rjust(value_width)}",
        ]
        lines.append("-" * (4 + name_width + 2 + value_width))
        for offset, (player, value) in enumerate(paged, 1):
            rank = start + offset
            player_display = truncate_text(player, name_width).ljust(name_width)
            value_display = format_exact_number(value).rjust(value_width)
            lines.append(f"{rank:>2} {player_display}  {value_display}")
        lines.append("```")
        return "\n".join(lines), current_page, total_pages, total

    def _format_profession_leaderboard(
        self, entries: Sequence[Tuple[str, int, int]], page: int, page_size: int
    ) -> Tuple[str, int, int, int]:
        paged, current_page, total_pages, total, start = self._paginate(
            entries, page, page_size
        )
        if not paged:
            return "No leaderboard entries found.", current_page, total_pages, total

        name_width = 24
        lines = [
            "```text",
            f"#  {'Player'.ljust(name_width)}  {'Level':>6}  {'XP':>14}",
        ]
        lines.append("-" * (4 + name_width + 2 + 6 + 2 + 14))
        for offset, (player, level, xp) in enumerate(paged, 1):
            rank = start + offset
            player_display = truncate_text(player, name_width).ljust(name_width)
            lines.append(
                f"{rank:>2} {player_display}  {level:>6}  {format_exact_number(xp):>14}"
            )
        lines.append("```")
        return "\n".join(lines), current_page, total_pages, total

    def _cmd_lb(self, message: Dict[str, Any], tokens: Sequence[str]) -> None:
        if not tokens:
            output = (
                f"Usage:\n"
                f"`{self.prefix}lb raid <all|tna|tcc|nol|nog> [page=<n>] [size=<n>]`\n"
                f"`{self.prefix}lb stat <chests|mobs|wars|dungeons|playtime|pvp_kills|quests|levels> [page=<n>] [size=<n>]`\n"
                f"`{self.prefix}lb profession <profession|professionsGlobal> [page=<n>] [size=<n>]`"
            )
            self._send_text(message, output)
            return

        subcommand = tokens[0].lower()
        remainder = tokens[1:]
        if subcommand == "raid":
            self._cmd_lb_raid(message, remainder)
            return
        if subcommand == "stat":
            self._cmd_lb_stat(message, remainder)
            return
        if subcommand == "profession":
            self._cmd_lb_profession(message, remainder)
            return
        raise ValueError(
            "Unknown `lb` subcommand. Use `raid`, `stat`, or `profession`."
        )

    def _cmd_lb_raid(self, message: Dict[str, Any], tokens: Sequence[str]) -> None:
        kv, positional, page, size = self._parse_page_size(tokens)
        if len(positional) > 1 and "page" not in kv:
            page = parse_int("page", positional[1])
        if len(positional) > 2 and "size" not in kv:
            size = min(25, parse_int("size", positional[2]))

        category_token = kv.get("category")
        if not category_token and positional:
            category_token = positional[0]
        if not category_token:
            choices = ", ".join(sorted(RAID_ALIASES.keys()))
            raise ValueError(
                f"Usage: `{self.prefix}lb raid <category> [page=<n>] [size=<n>]`\nCategories: `{choices}`"
            )

        category = RAID_ALIASES.get(category_token.lower())
        if not category:
            choices = ", ".join(sorted(RAID_ALIASES.keys()))
            raise ValueError(
                f"Invalid raid category `{category_token}`. Valid options: `{choices}`"
            )

        raw_rows = self._api_get_json(f"/api/leaderboard/raid/{category}")
        if not isinstance(raw_rows, list):
            raise ValueError("Raid leaderboard data is unavailable right now.")

        rows: List[Tuple[str, Any]] = []
        for entry in raw_rows:
            if isinstance(entry, dict) and entry:
                player, value = next(iter(entry.items()))
                rows.append((str(player), self._coerce_number(value)))

        table, page_now, total_pages, total_entries = (
            self._format_two_column_leaderboard(rows, page, size, "Clears")
        )
        link = f"{NORI_WEB_BASE}/wynn/leaderboard/?type=raids&category={category}&page={page_now}"
        output = (
            f"**Raid Leaderboard: {RAID_LABELS.get(category, category)}**\n"
            f"Page `{page_now}/{total_pages}` ({total_entries} entries)\n"
            f"{link}\n"
            f"{table}"
        )
        self._send_text(message, output)

    def _cmd_lb_stat(self, message: Dict[str, Any], tokens: Sequence[str]) -> None:
        kv, positional, page, size = self._parse_page_size(tokens)
        if len(positional) > 1 and "page" not in kv:
            page = parse_int("page", positional[1])
        if len(positional) > 2 and "size" not in kv:
            size = min(25, parse_int("size", positional[2]))

        category_token = kv.get("category")
        if not category_token and positional:
            category_token = positional[0]
        if not category_token:
            choices = ", ".join(sorted(STAT_ALIASES.keys()))
            raise ValueError(
                f"Usage: `{self.prefix}lb stat <category> [page=<n>] [size=<n>]`\nCategories: `{choices}`"
            )

        category = STAT_ALIASES.get(category_token.lower())
        if not category:
            choices = ", ".join(sorted(STAT_ALIASES.keys()))
            raise ValueError(
                f"Invalid stat category `{category_token}`. Valid options: `{choices}`"
            )

        raw_rows = self._api_get_json(f"/api/leaderboard/stat/{category}")
        if not isinstance(raw_rows, list):
            raise ValueError("Stat leaderboard data is unavailable right now.")

        rows: List[Tuple[str, Any]] = []
        for entry in raw_rows:
            if isinstance(entry, dict) and entry:
                player, value = next(iter(entry.items()))
                rows.append((str(player), self._coerce_number(value)))

        table, page_now, total_pages, total_entries = (
            self._format_two_column_leaderboard(
                rows, page, size, STAT_LABELS.get(category, "Value")
            )
        )
        link = f"{NORI_WEB_BASE}/wynn/leaderboard/?type=stats&category={category}&page={page_now}"
        output = (
            f"**Stat Leaderboard: {STAT_LABELS.get(category, category)}**\n"
            f"Page `{page_now}/{total_pages}` ({total_entries} entries)\n"
            f"{link}\n"
            f"{table}"
        )
        self._send_text(message, output)

    def _cmd_lb_profession(
        self, message: Dict[str, Any], tokens: Sequence[str]
    ) -> None:
        kv, positional, page, size = self._parse_page_size(tokens)
        if len(positional) > 1 and "page" not in kv:
            page = parse_int("page", positional[1])
        if len(positional) > 2 and "size" not in kv:
            size = min(25, parse_int("size", positional[2]))

        category_token = kv.get("category")
        if not category_token and positional:
            category_token = positional[0]
        if not category_token:
            choices = ", ".join(sorted(PROFESSION_ALIASES.keys()))
            raise ValueError(
                f"Usage: `{self.prefix}lb profession <category> [page=<n>] [size=<n>]`\nCategories: `{choices}`"
            )

        category = PROFESSION_ALIASES.get(category_token.lower())
        if not category:
            choices = ", ".join(sorted(PROFESSION_ALIASES.keys()))
            raise ValueError(
                f"Invalid profession category `{category_token}`. Valid options: `{choices}`"
            )

        raw_rows = self._api_get_json(f"/api/leaderboard/profession/{category}")
        if not isinstance(raw_rows, list):
            raise ValueError("Profession leaderboard data is unavailable right now.")

        rows: List[Tuple[str, int, int]] = []
        for entry in raw_rows:
            if isinstance(entry, dict) and entry:
                player, values = next(iter(entry.items()))
                if isinstance(values, dict):
                    level = int(values.get("level", 0))
                    xp = int(values.get("xp", 0))
                    rows.append((str(player), level, xp))

        table, page_now, total_pages, total_entries = (
            self._format_profession_leaderboard(rows, page, size)
        )
        link = f"{NORI_WEB_BASE}/wynn/leaderboard/?type=professions&category={category}&page={page_now}"
        output = (
            f"**Profession Leaderboard: {PROFESSION_LABELS.get(category, category)}**\n"
            f"Page `{page_now}/{total_pages}` ({total_entries} entries)\n"
            f"{link}\n"
            f"{table}"
        )
        self._send_text(message, output)

    def _fetch_item_data(self, item_name: str) -> Tuple[str, Dict[str, Any]]:
        payload = self._api_get_json(f"/api/item/get/{quote(item_name, safe='')}")
        if not isinstance(payload, dict):
            raise ValueError("Unexpected item response.")
        if payload.get("error"):
            raise ValueError(str(payload["error"]))
        if not payload:
            raise ValueError(f"Item not found: `{item_name}`")
        canonical_name = next(iter(payload))
        data = payload[canonical_name]
        if not isinstance(data, dict):
            raise ValueError(f"Item not found: `{item_name}`")
        return canonical_name, data

    @staticmethod
    def _safe_float(value: Any) -> Optional[float]:
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value)
            except ValueError:
                return None
        return None

    def _format_item_identifications(self, identifications: Dict[str, Any]) -> str:
        lines: List[str] = []
        for stat, value in identifications.items():
            if isinstance(value, dict) and "raw" in value:
                raw = value.get("raw")
                low = value.get("min")
                high = value.get("max")
                lines.append(f"{raw} {prettify_stat(stat)} [{low}..{high}]")
            else:
                lines.append(f"{value} {prettify_stat(stat)}")
        return "\n".join(lines)

    def _cmd_item(self, message: Dict[str, Any], tokens: Sequence[str]) -> None:
        if not tokens:
            self._send_text(message, build_item_help_text(self.prefix))
            return

        subcommand = tokens[0].lower()
        args = tokens[1:]

        if subcommand == "search":
            self._cmd_item_search(message, args)
            return
        if subcommand in {"roll", "reroll"}:
            self._cmd_item_roll(message, args)
            return
        if subcommand == "changelog":
            self._cmd_item_changelog(message, args)
            return
        if subcommand == "evaluate":
            self._cmd_item_evaluate(message, args)
            return
        if subcommand in {"pc", "pricecheck"}:
            self._cmd_item_pc_notice(message)
            return
        if subcommand == "weigh":
            self._cmd_item_weigh(message, args)
            return
        if subcommand == "scale":
            self._cmd_item_scale(message, args)
            return
        if subcommand == "check":
            self._cmd_item_check(message, args)
            return
        if subcommand == "sales":
            self._cmd_item_sales(message, args)
            return
        if subcommand == "lootpool":
            self._cmd_item_lootpool(message, args)
            return
        if subcommand == "history":
            self._cmd_item_history(message, args)
            return

        raise ValueError(f"Unknown `item` subcommand: `{subcommand}`")

    def _cmd_item_search(self, message: Dict[str, Any], tokens: Sequence[str]) -> None:
        query = " ".join(tokens).strip()
        if not query:
            raise ValueError(f"Usage: `{self.prefix}item search <name>`")

        item_name, item_data = self._fetch_item_data(query)
        tier = str(
            item_data.get("tier") or item_data.get("rarity") or "Unknown"
        ).title()
        item_type = str(item_data.get("subType") or item_data.get("type") or "Unknown")
        level_req = item_data.get("requirements", {}).get("level")
        icon = item_data.get("icon")

        req_parts: List[str] = []
        requirements = item_data.get("requirements", {})
        for field, label in (
            ("classRequirement", "Class"),
            ("strength", "Str"),
            ("dexterity", "Dex"),
            ("intelligence", "Int"),
            ("defence", "Def"),
            ("agility", "Agi"),
        ):
            value = requirements.get(field)
            if value not in (None, 0, ""):
                req_parts.append(f"{label} {value}")

        base_lines: List[str] = []
        for stat, value in item_data.get("base", {}).items():
            if isinstance(value, dict):
                base_lines.append(
                    f"{prettify_stat(stat)}: {value.get('min')} - {value.get('max')}"
                )
            else:
                base_lines.append(f"{prettify_stat(stat)}: {value}")
        if item_data.get("attackSpeed"):
            base_lines.append(f"Attack Speed: {item_data['attackSpeed']}")

        identifications = item_data.get("identifications", {})
        id_block = (
            self._format_item_identifications(identifications)
            if identifications
            else ""
        )

        output_lines = [f"**{item_name}**", f"Type: `{tier} {item_type}`"]
        if level_req is not None:
            output_lines.append(f"Level: `{level_req}`")
        if req_parts:
            output_lines.append(f"Requirements: `{', '.join(req_parts)}`")
        if icon:
            output_lines.append(f"Icon: {icon}")
        if base_lines:
            output_lines.append(
                f"**Base Stats**\n```text\n{chr(10).join(base_lines)}\n```"
            )
        if id_block:
            output_lines.append(f"**Identifications**\n```text\n{id_block}\n```")
        lore = item_data.get("lore")
        if lore:
            output_lines.append(f"*{lore}*")

        self._send_text(message, "\n".join(output_lines))

    @staticmethod
    def _roll_star(roll_value: float) -> str:
        if 1.0 <= roll_value < 1.25:
            return "*"
        if 1.25 <= roll_value < 1.3:
            return "**"
        if abs(roll_value - 1.3) < 1e-9:
            return "***"
        return ""

    def _reroll_identification(
        self, stat_id: str, raw_value: int, amp_tier: int
    ) -> Tuple[int, float, str]:
        amp_factor = 0.05 * amp_tier
        is_spellcost = "spellcost" in stat_id.lower()

        if raw_value > 0:
            positive_roll = round(random.uniform(0.3, 1.3), 2)
            amp_roll = round(positive_roll + (1.3 - positive_roll) * amp_factor, 2)
            star = self._roll_star(amp_roll)
            max_val = int(raw_value * 1.3) + 1
            if is_spellcost:
                roll = round(random.uniform(0.7, 1.3), 2)
                rolled = round_half_up(raw_value * roll)
                min_val = round(raw_value * 0.7)
                percent = (
                    ((max_val - rolled) / (max_val - min_val) * 100)
                    if min_val != max_val
                    else 100.0
                )
            else:
                rolled = round_half_up(raw_value * amp_roll)
                min_val = round(raw_value * 0.3)
                percent = (
                    ((rolled - min_val) / (max_val - min_val) * 100)
                    if min_val != max_val
                    else 100.0
                )
            return rolled, percent, star

        negative_roll = round(random.uniform(0.7, 1.3), 2)
        amp_roll = round(negative_roll + (1.3 - negative_roll) * amp_factor, 2)
        star = self._roll_star(amp_roll)
        max_val = int(raw_value * 1.3)
        if is_spellcost:
            rolled = round_half_up(raw_value * amp_roll)
            min_val = round(raw_value * 0.3)
            percent = (
                ((rolled - min_val) / (max_val - min_val) * 100)
                if min_val != max_val
                else 100.0
            )
        else:
            rolled = round_half_up(raw_value * negative_roll)
            min_val = round(raw_value * 0.7)
            percent = (
                ((max_val - rolled) / (max_val - min_val) * 100)
                if min_val != max_val
                else 100.0
            )
        return rolled, percent, star

    def _cmd_item_roll(self, message: Dict[str, Any], tokens: Sequence[str]) -> None:
        kv, positional = parse_kv_args(tokens)
        amp_raw = kv.get("amp", kv.get("tier", "0"))
        amp_tier = parse_int("amp", amp_raw)
        if amp_tier < 0 or amp_tier > 20:
            raise ValueError("`amp` must be between 0 and 20.")

        item_name = kv.get("item")
        if not item_name:
            if (
                len(positional) > 1
                and re.fullmatch(r"\d+", positional[-1])
                and "amp" not in kv
                and "tier" not in kv
            ):
                amp_tier = parse_int("amp", positional[-1])
                item_name = " ".join(positional[:-1]).strip()
            else:
                item_name = " ".join(positional).strip()

        if not item_name:
            raise ValueError(f"Usage: `{self.prefix}item roll <name> [amp=<0-20>]`")

        canonical_name, item_data = self._fetch_item_data(item_name)
        identifications = item_data.get("identifications", {})

        rerolled_lines: List[str] = []
        overall = 0.0
        stat_count = 0
        for stat_id, value in identifications.items():
            if not isinstance(value, dict) or "raw" not in value:
                continue
            raw = value.get("raw")
            if not isinstance(raw, (int, float)):
                continue
            if int(raw) == 0:
                continue
            rolled, percent, star = self._reroll_identification(
                stat_id, int(raw), amp_tier
            )
            rerolled_lines.append(
                f"{rolled}{star} {prettify_stat(stat_id)} [{abs(percent):.1f}%]"
            )
            overall += percent
            stat_count += 1

        if not rerolled_lines:
            raise ValueError(
                f"Item `{canonical_name}` has no rerollable identifications."
            )

        average = abs(overall / stat_count) if stat_count else 0.0
        output = (
            f"**Item Roll: {canonical_name}**\n"
            f"Amp tier: `{amp_tier}` | Average roll: `{average:.1f}%`\n"
            f"```text\n{chr(10).join(rerolled_lines)}\n```"
        )
        self._send_text(message, output)

    def _cmd_item_changelog(
        self, message: Dict[str, Any], tokens: Sequence[str]
    ) -> None:
        kv, positional = parse_kv_args(tokens)
        changelog_type = kv.get("type", "").lower()
        date_value = kv.get("date")

        if positional:
            first = positional[0].lower()
            if first in {"item", "ingredient"} and not changelog_type:
                changelog_type = first
                if len(positional) > 1 and not date_value:
                    date_value = positional[1]
            elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", first) and not date_value:
                date_value = first
            elif not changelog_type:
                changelog_type = first

        if not changelog_type:
            changelog_type = "item"
        if changelog_type not in {"item", "ingredient"}:
            raise ValueError("`type` must be `item` or `ingredient`.")

        if not date_value or date_value.lower() == "latest":
            date_payload = self._api_get_json("/api/changelog/all")
            date_list = (
                date_payload.get(changelog_type, [])
                if isinstance(date_payload, dict)
                else []
            )
            if not date_list:
                raise ValueError(f"No {changelog_type} changelog dates available.")
            date_value = sorted(date_list)[-1]

        text = self._api_get_text(
            f"/api/changelog/{changelog_type}/{quote(date_value, safe='')}"
        )
        preview = text.strip()
        if len(preview) > 7000:
            preview = (
                preview[:7000].rstrip()
                + "\n...\n(Truncated. Open the full changelog URL for all entries.)"
            )
        link = f"{self.api_base}/api/changelog/{changelog_type}/{date_value}"

        output = f"**{changelog_type.title()} Changelog ({date_value})**\n{link}\n```text\n{preview}\n```"
        self._send_text(message, output)

    def _analyze_item_string(self, encoded_item: str) -> Optional[Dict[str, Any]]:
        payload = self._api_post_json(
            "/api/item/analysis", {"encoded_item": encoded_item}
        )
        if not isinstance(payload, dict):
            return None
        result = payload.get("Result")
        if isinstance(result, dict):
            return result
        return None

    @staticmethod
    def _extract_analysis_item(
        result: Dict[str, Any],
    ) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
        excluded = {
            "rate",
            "misc",
            "shiny",
            "internalName",
            "icon",
            "item_type",
            "item_tier",
            "weights",
            "scales",
        }
        for key, value in result.items():
            if key not in excluded and isinstance(value, dict):
                return key, value
        return None, None

    @staticmethod
    def _extract_analysis_weights(
        result: Dict[str, Any],
    ) -> Tuple[Dict[str, Any], Dict[str, float]]:
        scales = result.get("scales", {})
        weights = result.get("weights", {})

        if (
            isinstance(weights, dict)
            and "weights" in weights
            and isinstance(weights["weights"], dict)
        ):
            nested_scales = weights.get("scales")
            if not scales and isinstance(nested_scales, dict):
                scales = nested_scales
            weights = weights["weights"]

        numeric_weights: Dict[str, float] = {}
        if isinstance(weights, dict):
            for key, value in weights.items():
                numeric = NoriZulipBot._safe_float(value)
                if numeric is not None:
                    numeric_weights[str(key)] = numeric
        if not isinstance(scales, dict):
            scales = {}
        return scales, numeric_weights

    @staticmethod
    def _overall_rate(rate_map: Dict[str, Any]) -> Optional[float]:
        values = []
        for value in rate_map.values():
            numeric = NoriZulipBot._safe_float(value)
            if numeric is not None:
                values.append(numeric)
        if not values:
            return None
        return sum(values) / len(values)

    def _format_analysis_output(
        self, result: Dict[str, Any], include_weights: bool
    ) -> str:
        item_name, item_stats = self._extract_analysis_item(result)
        if not item_name or not item_stats:
            raise ValueError("Failed to decode item from payload.")

        rate_map = result.get("rate", {})
        if not isinstance(rate_map, dict):
            rate_map = {}

        output = [f"**{item_name}**"]
        item_tier = result.get("item_tier")
        item_type = result.get("item_type")
        if item_tier or item_type:
            output.append(f"Type: `{item_tier or 'Unknown'} {item_type or 'Unknown'}`")
        icon = result.get("icon")
        if icon:
            output.append(f"Icon: {icon}")
        misc = result.get("misc")
        if isinstance(misc, dict) and misc.get("reroll") is not None:
            output.append(f"Rerolls: `{misc.get('reroll')}`")
        if result.get("shiny"):
            output.append(f"Shiny: `{result['shiny']}`")

        overall = self._overall_rate(rate_map)
        if overall is not None:
            output.append(f"Average roll: `{overall:.2f}%`")

        stat_lines: List[str] = []
        for stat, value in item_stats.items():
            if value is None:
                continue
            rate = self._safe_float(rate_map.get(stat))
            if rate is None:
                stat_lines.append(f"{value} {prettify_stat(stat)}")
            else:
                stat_lines.append(f"{value} {prettify_stat(stat)} [{rate:.2f}%]")
        output.append(f"**Identifications**\n```text\n{chr(10).join(stat_lines)}\n```")

        if include_weights:
            scales, weights = self._extract_analysis_weights(result)
            if weights:
                ordered = sorted(
                    weights.items(), key=lambda item: item[1], reverse=True
                )
                weight_lines = [f"{name}: {value:.2f}%" for name, value in ordered]
                output.append(
                    f"**Scale Weights**\n```text\n{chr(10).join(weight_lines)}\n```"
                )
                best_name, best_value = ordered[0]
                output.append(f"Best scale: `{best_name}` at `{best_value:.2f}%`")

                scale_payload = scales.get(best_name)
                if isinstance(scale_payload, dict):
                    scale_lines = [
                        f"{prettify_stat(stat)}: {value}%"
                        for stat, value in scale_payload.items()
                    ]
                    output.append(
                        f"**{best_name} Scale Breakdown**\n```text\n{chr(10).join(scale_lines)}\n```"
                    )
            else:
                output.append("No mythic scale data found for this item.")

        return "\n".join(output)

    def _cmd_item_check(self, message: Dict[str, Any], tokens: Sequence[str]) -> None:
        encoded_item = " ".join(tokens).strip()
        if not encoded_item:
            raise ValueError(f"Usage: `{self.prefix}item check <encoded_item>`")

        result = self._analyze_item_string(encoded_item)
        if not result:
            self._send_text(
                message,
                "Failed to decode item. Make sure the encoded item string is valid.",
            )
            return

        output = self._format_analysis_output(result, include_weights=False)
        self._send_text(message, output)

    def _cmd_item_weigh(self, message: Dict[str, Any], tokens: Sequence[str]) -> None:
        encoded_item = " ".join(tokens).strip()
        if not encoded_item:
            raise ValueError(f"Usage: `{self.prefix}item weigh <encoded_item>`")

        result = self._analyze_item_string(encoded_item)
        if not result:
            self._send_text(
                message,
                "Failed to decode item. Make sure the encoded item string is valid.",
            )
            return

        output = self._format_analysis_output(result, include_weights=True)
        self._send_text(message, output)

    def _cmd_item_scale(self, message: Dict[str, Any], tokens: Sequence[str]) -> None:
        item_query = " ".join(tokens).strip()
        if not item_query:
            raise ValueError(f"Usage: `{self.prefix}item scale <mythic_name>`")

        mythic_payload = self._get_mythic_data()
        weight_map = mythic_payload.get("weights", {})
        if not isinstance(weight_map, dict):
            raise ValueError("Mythic scale data is unavailable.")

        item_name = self._find_case_insensitive_key(weight_map, item_query)
        if not item_name:
            raise ValueError(f"No mythic scale found for `{item_query}`.")

        item_scales = weight_map[item_name]
        if not isinstance(item_scales, dict) or not item_scales:
            raise ValueError(f"No scale data found for `{item_name}`.")

        info_map = mythic_payload.get("info", {})
        item_info = info_map.get(item_name, {}) if isinstance(info_map, dict) else {}
        output = [f"**Mythic Scale: {item_name}**"]
        if isinstance(item_info, dict):
            item_type = item_info.get("item_type")
            item_tier = item_info.get("item_tier")
            if item_type or item_tier:
                output.append(
                    f"Type: `{item_tier or 'Unknown'} {item_type or 'Unknown'}`"
                )
            if item_info.get("icon"):
                output.append(f"Icon: {item_info['icon']}")

        for scale_name, scale_values in item_scales.items():
            if not isinstance(scale_values, dict):
                continue
            lines = [
                f"{prettify_stat(stat)}: {value}%"
                for stat, value in scale_values.items()
            ]
            output.append(
                f"**{scale_name} Scale**\n```text\n{chr(10).join(lines)}\n```"
            )

        self._send_text(message, "\n".join(output))

    def _cmd_item_evaluate(
        self, message: Dict[str, Any], tokens: Sequence[str]
    ) -> None:
        kv, positional = parse_kv_args(tokens)
        item_name = kv.get("item")
        stat_tokens: List[str] = []

        if "stats" in kv:
            stat_tokens.extend(re.split(r"[,\s]+", kv["stats"]))

        if item_name:
            stat_tokens.extend(positional)
        else:
            if not positional:
                raise ValueError(
                    f"Usage: `{self.prefix}item evaluate <mythic_name> <stat1> [stat2 ... stat7]`"
                )
            item_name = positional[0]
            stat_tokens.extend(positional[1:])

        mythic_payload = self._get_mythic_data()
        weight_map = mythic_payload.get("weights", {})
        if not isinstance(weight_map, dict):
            raise ValueError("Mythic scale data is unavailable.")

        canonical_name = self._find_case_insensitive_key(weight_map, item_name)
        if not canonical_name:
            raise ValueError(f"No mythic scale found for `{item_name}`.")

        item_scales = weight_map.get(canonical_name, {})
        if not isinstance(item_scales, dict) or "Main" not in item_scales:
            raise ValueError(f"`{canonical_name}` has no Main scale data.")
        main_scale = item_scales["Main"]
        if not isinstance(main_scale, dict) or not main_scale:
            raise ValueError(f"`{canonical_name}` has no Main scale data.")

        stat_values: List[float] = []
        for token in stat_tokens:
            token = token.strip()
            if token == "":
                continue
            stat_values.append(parse_float("stat", token))

        ordered_scale = list(main_scale.items())
        if not stat_values:
            expected = ", ".join(prettify_stat(stat) for stat, _ in ordered_scale)
            raise ValueError(
                f"Provide stat percentages in this order:\n`{expected}`\n"
                f'Example: `{self.prefix}item evaluate "{canonical_name}" 90 85 70`'
            )

        if len(stat_values) > len(ordered_scale):
            stat_values = stat_values[: len(ordered_scale)]
        if len(stat_values) < len(ordered_scale):
            stat_values.extend([0.0] * (len(ordered_scale) - len(stat_values)))

        weighted_total = 0.0
        rows: List[str] = []
        for index, (stat_name, weight_value) in enumerate(ordered_scale):
            weight = float(weight_value)
            input_value = stat_values[index]
            contribution = input_value * (weight / 100.0)
            weighted_total += contribution
            rows.append(
                f"{input_value:>6.2f} x {weight:>7.2f}% = {contribution:>7.2f}  {prettify_stat(stat_name)}"
            )

        output = [
            f"**Mythic Evaluation: {canonical_name}**",
            f"Main scale weighted score: `{weighted_total:.2f}%`",
        ]
        if any(float(weight) < 0 for _, weight in ordered_scale):
            output.append(
                "Note: negative scale weights invert contribution for that stat."
            )
        output.append(f"```text\n{chr(10).join(rows)}\n```")
        self._send_text(message, "\n".join(output))

    def _cmd_item_pc_notice(self, message: Dict[str, Any]) -> None:
        announcement_url = os.getenv(
            "ANNOUNCEMENT_URL", "https://discord.com/channels/..."
        )
        recruitment_url = os.getenv(
            "RECRUITMENT_URL", "https://discord.com/channels/..."
        )
        output = (
            "**Pricechecker Temporarily Disabled**\n"
            "Pricechecking functions are temporarily disabled until the market crowdsources data and full integration is complete.\n"
            f"Announcement: {announcement_url}\n"
            f"Volunteer recruitment: {recruitment_url}"
        )
        self._send_text(message, output)

    def _load_json_file(self, path: Path, default: Any) -> Any:
        try:
            with open(path, "r", encoding="utf-8") as file:
                return json.load(file)
        except FileNotFoundError:
            return default
        except Exception as error:
            LOGGER.warning("Failed to load JSON file %s: %s", path, error)
            return default

    def _save_json_file(self, path: Path, payload: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_suffix(path.suffix + ".tmp")
        with open(temp_path, "w", encoding="utf-8") as file:
            json.dump(payload, file, indent=2)
        temp_path.replace(path)

    def _cmd_item_sales(self, message: Dict[str, Any], tokens: Sequence[str]) -> None:
        kv, positional = parse_kv_args(tokens)
        item_name = kv.get("item")
        price_raw = kv.get("price")

        if item_name:
            if not price_raw and positional:
                price_raw = positional[0]
        else:
            if len(positional) < 2:
                raise ValueError(
                    f"Usage: `{self.prefix}item sales <name> <price_in_stacks>`"
                )
            item_name = " ".join(positional[:-1]).strip()
            price_raw = positional[-1]

        if not item_name or not price_raw:
            raise ValueError(
                f"Usage: `{self.prefix}item sales <name> <price_in_stacks>`"
            )

        price = parse_float("price", price_raw)
        if price <= 0:
            raise ValueError("`price` must be greater than 0.")

        try:
            canonical_name, _ = self._fetch_item_data(item_name)
        except Exception:
            canonical_name = item_name

        seller = (
            message.get("sender_full_name") or message.get("sender_email") or "unknown"
        )
        sales_data = self._load_json_file(self._sales_path, {})
        if not isinstance(sales_data, dict):
            sales_data = {}
        records = sales_data.setdefault(canonical_name, [])
        if not isinstance(records, list):
            records = []
            sales_data[canonical_name] = records
        records.append(
            {
                "price": float(price),
                "seller": seller,
                "timestamp": int(time.time()),
            }
        )
        self._save_json_file(self._sales_path, sales_data)

        output = (
            f"Sale submitted for **{canonical_name}** at `{price}` stacks.\n"
            f"Recorded seller: `{seller}`"
        )
        self._send_text(message, output)

    @staticmethod
    def _normalize_lookup_key(value: str) -> str:
        return re.sub(r"[^a-z0-9]", "", value.lower())

    def _cmd_item_lootpool(
        self, message: Dict[str, Any], tokens: Sequence[str]
    ) -> None:
        kv, positional = parse_kv_args(tokens)
        region_lookup = kv.get("region")
        if not region_lookup and positional:
            region_lookup = " ".join(positional).strip()

        payload = self._api_get_json("/api/lootpool")
        if not isinstance(payload, dict):
            raise ValueError("Lootpool data is unavailable.")
        loot = payload.get("Loot", {})
        if not isinstance(loot, dict) or not loot:
            raise ValueError("Lootpool data is unavailable.")

        timestamp = payload.get("Timestamp")
        if isinstance(timestamp, (int, float)):
            date_text = datetime.fromtimestamp(int(timestamp), timezone.utc).strftime(
                "%Y-%m-%d"
            )
        else:
            date_text = "Unknown"

        if region_lookup:
            region_key = None
            wanted = self._normalize_lookup_key(region_lookup)
            for region_name in loot.keys():
                if self._normalize_lookup_key(region_name) == wanted:
                    region_key = region_name
                    break
            if not region_key:
                available = ", ".join(sorted(loot.keys()))
                raise ValueError(
                    f"Unknown region `{region_lookup}`. Available regions: `{available}`"
                )

            region_data = loot.get(region_key, {})
            if not isinstance(region_data, dict):
                raise ValueError(f"Lootpool data for `{region_key}` is unavailable.")

            lines = [f"**Lootpool: {region_key}**", f"Week start: `{date_text}`"]
            shiny = region_data.get("Shiny")
            if isinstance(shiny, dict) and shiny.get("Item"):
                tracker = shiny.get("Tracker") or "No tracker"
                lines.append(f"Shiny Mythic: **{shiny['Item']}** ({tracker})")

            detail_lines: List[str] = []
            for rarity in ("Mythic", "Fabled", "Legendary", "Rare", "Unique", "Misc"):
                items = region_data.get(rarity, [])
                if isinstance(items, list) and items:
                    detail_lines.append(f"{rarity}: {', '.join(items)}")

            if detail_lines:
                lines.append(f"```text\n{chr(10).join(detail_lines)}\n```")
            lines.append(f"{NORI_WEB_BASE}/wynn/item/lootpool")
            self._send_text(message, "\n".join(lines))
            return

        summary_lines = ["```text", "Region       Shiny                 M  F  L  R  U"]
        summary_lines.append("-" * 54)
        for region_name, region_data in sorted(loot.items()):
            if not isinstance(region_data, dict):
                continue
            shiny_item = "-"
            shiny = region_data.get("Shiny")
            if isinstance(shiny, dict) and shiny.get("Item"):
                shiny_item = str(shiny["Item"])
            counts = []
            for rarity in ("Mythic", "Fabled", "Legendary", "Rare", "Unique"):
                entries = region_data.get(rarity, [])
                count = len(entries) if isinstance(entries, list) else 0
                counts.append(f"{count:>2}")
            summary_lines.append(
                f"{truncate_text(region_name, 11).ljust(11)}  "
                f"{truncate_text(shiny_item, 20).ljust(20)}  "
                f"{'  '.join(counts)}"
            )
        summary_lines.append("```")

        output = (
            f"**Current Item Lootpool**\n"
            f"Week start: `{date_text}`\n"
            f"{chr(10).join(summary_lines)}\n"
            f"Use `{self.prefix}item lootpool region=<name>` for full regional details.\n"
            f"{NORI_WEB_BASE}/wynn/item/lootpool"
        )
        self._send_text(message, output)

    def _looks_like_lootpool_map(self, payload: Dict[str, Any]) -> bool:
        if not isinstance(payload, dict):
            return False
        for value in payload.values():
            if isinstance(value, dict) and KNOWN_LOOTPOOL_KEYS.intersection(
                value.keys()
            ):
                return True
        return False

    def _iter_lootpool_snapshots(
        self, payload: Any
    ) -> Iterable[Tuple[Any, Dict[str, Any]]]:
        if isinstance(payload, dict):
            if "Loot" in payload and isinstance(payload["Loot"], dict):
                yield payload.get("Timestamp"), payload["Loot"]
                return
            for key, value in payload.items():
                if isinstance(value, dict):
                    if "Loot" in value and isinstance(value["Loot"], dict):
                        yield value.get("Timestamp", key), value["Loot"]
                    elif self._looks_like_lootpool_map(value):
                        yield key, value
        elif isinstance(payload, list):
            for index, value in enumerate(payload):
                if isinstance(value, dict):
                    if "Loot" in value and isinstance(value["Loot"], dict):
                        yield value.get("Timestamp", index), value["Loot"]
                    elif self._looks_like_lootpool_map(value):
                        yield index, value

    @staticmethod
    def _search_lootpool_entries(
        loot_map: Dict[str, Any], item_lookup: str
    ) -> List[Tuple[str, str]]:
        matches: List[Tuple[str, str]] = []
        target = item_lookup.lower()
        for region, region_data in loot_map.items():
            if not isinstance(region_data, dict):
                continue
            shiny = region_data.get("Shiny")
            if isinstance(shiny, dict):
                shiny_item = str(shiny.get("Item", ""))
                if shiny_item.lower() == target:
                    matches.append((str(region), "Shiny"))
            for rarity, entries in region_data.items():
                if rarity == "Shiny":
                    continue
                if isinstance(entries, list):
                    if any(str(entry).lower() == target for entry in entries):
                        matches.append((str(region), str(rarity)))
                elif isinstance(entries, str) and entries.lower() == target:
                    matches.append((str(region), str(rarity)))
        return matches

    def _cmd_item_history(self, message: Dict[str, Any], tokens: Sequence[str]) -> None:
        item_query = " ".join(tokens).strip()
        if not item_query:
            raise ValueError(f"Usage: `{self.prefix}item history <name>`")
        lookup = item_query.lower()

        history_rows: List[Tuple[str, Any, str, str]] = []
        history_available = False
        if self._lootpool_history_path:
            history_payload = self._load_json_file(self._lootpool_history_path, None)
            if history_payload:
                history_available = True
                for week_value, loot_map in self._iter_lootpool_snapshots(
                    history_payload
                ):
                    for region, rarity in self._search_lootpool_entries(
                        loot_map, lookup
                    ):
                        history_rows.append(("history", week_value, region, rarity))

        current_payload = self._api_get_json("/api/lootpool")
        if isinstance(current_payload, dict):
            current_timestamp = current_payload.get("Timestamp")
            current_loot = current_payload.get("Loot", {})
            if isinstance(current_loot, dict):
                for region, rarity in self._search_lootpool_entries(
                    current_loot, lookup
                ):
                    history_rows.append(("current", current_timestamp, region, rarity))

        if not history_rows:
            self._send_text(message, f"No lootpool history found for `{item_query}`.")
            return

        deduped: Dict[Tuple[str, str, str, str], Tuple[str, Any, str, str]] = {}
        for source, week_value, region, rarity in history_rows:
            week_text = self._format_week_value(week_value)
            key = (source, week_text, region, rarity)
            deduped[key] = (source, week_value, region, rarity)

        rows = list(deduped.values())
        rows.sort(key=lambda row: self._sort_week_value(row[1]), reverse=True)

        display_lines = ["```text", "Scope    Week         Region       Tier"]
        display_lines.append("-" * 48)
        for source, week_value, region, rarity in rows[:40]:
            scope = "Current" if source == "current" else "History"
            week_text = self._format_week_value(week_value)
            display_lines.append(
                f"{scope.ljust(7)}  {week_text.ljust(10)}  {truncate_text(region, 11).ljust(11)}  {rarity}"
            )
        display_lines.append("```")

        output = [f"**Lootpool History: {item_query}**", "\n".join(display_lines)]
        if not history_available:
            output.append(
                "Historical archive is not available in this runtime, so only current-week matches are guaranteed."
            )
        self._send_text(message, "\n".join(output))

    @staticmethod
    def _sort_week_value(week_value: Any) -> int:
        if isinstance(week_value, (int, float)):
            return int(week_value)
        if isinstance(week_value, str) and week_value.isdigit():
            return int(week_value)
        try:
            return int(
                datetime.fromisoformat(str(week_value))
                .replace(tzinfo=timezone.utc)
                .timestamp()
            )
        except ValueError:
            return 0

    @staticmethod
    def _format_week_value(week_value: Any) -> str:
        if isinstance(week_value, (int, float)):
            return datetime.fromtimestamp(int(week_value), timezone.utc).strftime(
                "%Y-%m-%d"
            )
        if isinstance(week_value, str) and week_value.isdigit():
            return datetime.fromtimestamp(int(week_value), timezone.utc).strftime(
                "%Y-%m-%d"
            )
        try:
            parsed = datetime.fromisoformat(str(week_value))
            return parsed.strftime("%Y-%m-%d")
        except ValueError:
            return str(week_value)

    def _cmd_build(self, message: Dict[str, Any], tokens: Sequence[str]) -> None:
        """Handle build related commands (currently only search)."""
        if not tokens:
            self._send_text(message, f"Usage: `{self.prefix}build search <keywords>`")
            return

        subcommand = tokens[0].lower()
        if subcommand == "search":
            kv, positional = parse_kv_args(tokens[1:])
            if "keyword" in kv:
                keyword = kv.pop("keyword")
            elif positional:
                keyword = " ".join(positional).strip()
            else:
                self._send_text(
                    message,
                    f"Usage: `{self.prefix}build search <keyword> [class=Archer,Shaman]`",
                )
                return

            class_types_raw = (
                kv.get("class") or kv.get("classes") or kv.get("class_types")
            )
            if class_types_raw:
                class_types = [
                    c.strip() for c in re.split(r"[, ]+", class_types_raw) if c.strip()
                ]
            else:
                class_types = []

            payload: Dict[str, Any] = {"keyword": keyword}
            if class_types:
                payload["class_types"] = class_types

            try:
                search_result = self._api_post_json("/api/build/search", payload)
            except Exception as error:
                raise ValueError(f"Build search failed: {error}")

            if not isinstance(search_result, list) or not search_result:
                self._send_text(message, "No builds found.")
                return

            lines = [f"**Build Search Results ({len(search_result)})**"]
            for entry in search_result[:50]:
                name = entry.get("name", "Unknown")
                cls = entry.get("class", "?")
                tags = entry.get("tag", "")
                link = entry.get("link")
                snippet = f"[{cls}] " if cls else ""
                if tags:
                    snippet += f"({tags}) "
                line = f"- **{name}** {snippet}".rstrip()
                if link:
                    line += f": {link}"
                lines.append(line)
            self._send_text(message, "\n".join(lines))
            return
            try:
                import asyncio

                search_result = asyncio.run(async_build_file_search(list(keywords)))
            except Exception as error:
                raise ValueError(f"Build search failed: {error}")
            builds = (
                search_result.get("Result", [])
                if isinstance(search_result, dict)
                else []
            )
            if not builds:
                self._send_text(message, "No builds found.")
                return
            lines = [f"**Build Search Results ({len(builds)})**"]
            for entry in builds[:50]:
                for name, data in entry.items():
                    tags = data.get("tag", "")
                    classes = data.get("class", data.get("classes", ""))
                    link = data.get("link") or data.get("url") or data.get("source")
                    snippet = ""
                    if classes:
                        snippet += f"[{classes}] "
                    if tags:
                        snippet += f"({tags}) "
                    line = f"- **{name}** {snippet}".rstrip()
                    if link:
                        line += f": {link}"
                    lines.append(line)
            self._send_text(message, "\n".join(lines))
            return

        raise ValueError(f"Unknown `build` subcommand: `{subcommand}`")

    def _dispatch(self, message: Dict[str, Any], command_text: str) -> None:
        try:
            tokens = shlex.split(command_text)
        except ValueError:
            self._send_text(message, "Invalid command syntax.")
            return

        if not tokens:
            return
        root = tokens[0].lower()

        if root in {"help", "h"}:
            self._execute_command(message, self._cmd_help)
            return
        if root == "ping":
            self._execute_command(message, self._cmd_ping)
            return
        if root in {"nori", "info", "status"}:
            self._execute_command(message, self._cmd_nori)
            return
        if root == "player":
            if len(tokens) < 2:
                self._send_text(message, f"Usage: `{self.prefix}player <username>`")
                return
            self._execute_command(message, self._cmd_player, " ".join(tokens[1:]))
            return
        if root == "guild":
            if len(tokens) < 2:
                self._send_text(
                    message, f"Usage: `{self.prefix}guild <prefix_or_name>`"
                )
                return
            self._execute_command(message, self._cmd_guild, " ".join(tokens[1:]))
            return
        if root == "uptime":
            self._execute_command(message, self._cmd_uptime)
            return
        if root == "soul":
            self._execute_command(message, self._cmd_soul)
            return
        if root == "hq":
            self._execute_command(message, self._cmd_hq, tokens[1:])
            return
        if root == "tower":
            self._execute_command(message, self._cmd_tower, tokens[1:])
            return
        if root == "gxp":
            self._execute_command(message, self._cmd_gxp, tokens[1:])
            return
        if root == "lb":
            self._execute_command(message, self._cmd_lb, tokens[1:])
            return
        if root == "build":
            self._execute_command(message, self._cmd_build, tokens[1:])
            return
        if root == "item":
            self._execute_command(message, self._cmd_item, tokens[1:])
            return

        self._send_text(message, f"Unknown command. Use `{self.prefix}help`.")

    def _extract_command(self, message: Dict[str, Any]) -> Optional[str]:
        content = normalize_message_content(message.get("content", ""))
        if not content:
            return None
        lowered = content.lower()
        if content.startswith(self.prefix):
            return content[len(self.prefix) :].strip()
        if lowered.startswith("nori "):
            return content[len("nori ") :].strip()
        flags = message.get("flags", [])
        mentioned = bool(message.get("mentioned")) or (
            isinstance(flags, list) and "mentioned" in flags
        )
        if not mentioned and not any(
            alias.lower() in lowered for alias in BOT_MENTION_ALIASES
        ):
            return None
        candidate = strip_leading_mentions(content)
        if candidate == content:
            mention_match = re.search(r"@\*\*[^*]+\*\*|@[^\s,:;]+", content)
            if mention_match:
                candidate = strip_leading_mentions(content[mention_match.start() :])
        if not candidate:
            return None
        if candidate.startswith(self.prefix):
            parsed = candidate[len(self.prefix) :].strip()
            return parsed or None
        lowered_candidate = candidate.lower()
        if lowered_candidate.startswith("nori "):
            parsed = candidate[len("nori ") :].strip()
            return parsed or None
        first_token = candidate.split(maxsplit=1)[0].lower()
        if first_token in NORI_COMMAND_ROOTS:
            return candidate

        # Fallback: manually scan for alias mentions anywhere in the message
        for alias in BOT_MENTION_ALIASES:
            if alias.lower() in lowered:
                # Remove everything up to and including the alias
                alias_index = lowered.find(alias.lower())
                after_alias = content[alias_index + len(alias) :].lstrip(" \t,:;.-")
                if after_alias:
                    return after_alias
        return None

    def run(self) -> None:
        queue_id, last_event_id = self._register_queue()
        LOGGER.info("Nori Zulip bot started (prefix=%s)", self.prefix)
        while True:
            try:
                events = self._get_events(queue_id, last_event_id)
                if events.get("result") != "success":
                    time.sleep(1)
                    continue
                for event in events.get("events", []):
                    last_event_id = max(
                        last_event_id, int(event.get("id", last_event_id))
                    )
                    if event.get("type") != "message":
                        continue
                    message = event.get("message", {})
                    if (
                        self.self_email
                        and message.get("sender_email") == self.self_email
                    ):
                        continue
                    command_text = self._extract_command(message)
                    if not command_text:
                        continue
                    self._dispatch(message, command_text)
            except KeyboardInterrupt:
                LOGGER.info("Received interrupt, exiting.")
                break
            except Exception as error:
                LOGGER.exception("Unhandled error in event loop: %s", error)
                time.sleep(2)


def main() -> None:
    project_env = Path(__file__).resolve().parents[2] / ".env"
    if project_env.exists():
        load_dotenv(project_env)
    else:
        load_dotenv(os.path.expanduser("~/.env"))

    email = os.getenv("ZULIP_EMAIL")
    api_key = os.getenv("ZULIP_API_KEY")
    site = os.getenv("ZULIP_SITE")
    prefix = os.getenv("NORI_ZULIP_COMMAND_PREFIX", "!")

    if not email or not api_key or not site:
        raise SystemExit(
            "Missing Zulip credentials. Set ZULIP_EMAIL, ZULIP_API_KEY, and ZULIP_SITE."
        )

    client = zulip.Client(email=email, api_key=api_key, site=site)
    bot = NoriZulipBot(client=client, prefix=prefix)
    bot.run()


if __name__ == "__main__":
    main()
