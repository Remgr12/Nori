import html
import logging
import os
import re
import shlex
import time
from typing import Any, Dict, List, Optional, Tuple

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

HELP_TEXT = """Nori Zulip commands:

`!help`
`!ping`
`!nori`
`!player <username>`
`!guild <prefix_or_name>`
`!uptime`
`!soul`
`!hq links=<n> ext=<n> [damage=11] [attack=11] [hp=11] [defense=11]`
`!tower links=<n> [damage=11] [attack=11] [hp=11] [defense=11]`
"""


def normalize_message_content(content: str) -> str:
    stripped = re.sub(r"<[^>]+>", "", content or "")
    stripped = html.unescape(stripped)
    stripped = re.sub(r"\s+", " ", stripped)
    return stripped.strip()


def parse_kv_args(tokens: List[str]) -> Tuple[Dict[str, str], List[str]]:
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
        raise ValueError(f"Invalid `{name}` value: `{value}` (expected integer)") from error


class NoriZulipBot:
    def __init__(self, client: zulip.Client, prefix: str):
        self.client = client
        self.prefix = prefix
        self.self_email = self._resolve_self_email()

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

    def _reply_base(self, message: Dict[str, Any]) -> Dict[str, Any]:
        if message.get("type") == "stream":
            recipient = message.get("display_recipient")
            stream_name = recipient if isinstance(recipient, str) else str(recipient)
            topic = message.get("topic") or message.get("subject") or "Nori"
            return {"type": "stream", "to": stream_name, "topic": topic}
        return {"type": "private", "to": [message.get("sender_email")]}

    def _send_text(self, message: Dict[str, Any], content: str) -> None:
        payload = self._reply_base(message)
        payload["content"] = content[:9000]
        self.client.send_message(payload)

    def _cmd_help(self, message: Dict[str, Any]) -> None:
        self._send_text(message, HELP_TEXT)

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
        output = f"**{username}** ({status})\nUUID: `{player_uuid}`\n```text\n{display}\n```"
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
        server_map = get_server()
        uptime_map = get_uptime()
        if not server_map or not uptime_map:
            self._send_text(message, "Failed to fetch uptime data.")
            return

        valid_servers = sorted(set(server_map.keys()) & set(uptime_map.keys()))
        lines = ["```", "#  WC     Players   Uptime"]
        for index, world in enumerate(valid_servers[:20], 1):
            player_count = len(server_map.get(world, []))
            uptime_value = uptime_map.get(world, ("N/A", "N/A"))[0]
            lines.append(f"{index:>2} {world:<6} {player_count:>7}/50  {uptime_value}")
        lines.append("```")
        self._send_text(message, "\n".join(lines))

    def _cmd_soul(self, message: Dict[str, Any]) -> None:
        timer = soul_timer()
        self._send_text(message, timer)

    def _cmd_hq(self, message: Dict[str, Any], tokens: List[str]) -> None:
        kv, positional = parse_kv_args(tokens)
        if positional and "links" not in kv:
            kv["links"] = positional[0]
        if len(positional) > 1 and "ext" not in kv:
            kv["ext"] = positional[1]

        if "links" not in kv or "ext" not in kv:
            self._send_text(
                message,
                "Usage: `!hq links=<n> ext=<n> [damage=11] [attack=11] [hp=11] [defense=11]`",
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

    def _cmd_tower(self, message: Dict[str, Any], tokens: List[str]) -> None:
        kv, positional = parse_kv_args(tokens)
        if positional and "links" not in kv:
            kv["links"] = positional[0]
        if "links" not in kv:
            self._send_text(
                message,
                "Usage: `!tower links=<n> [damage=11] [attack=11] [hp=11] [defense=11]`",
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
            self._cmd_help(message)
            return
        if root == "ping":
            self._cmd_ping(message)
            return
        if root in {"nori", "info", "status"}:
            self._cmd_nori(message)
            return
        if root == "player":
            if len(tokens) < 2:
                self._send_text(message, "Usage: `!player <username>`")
                return
            self._cmd_player(message, " ".join(tokens[1:]))
            return
        if root == "guild":
            if len(tokens) < 2:
                self._send_text(message, "Usage: `!guild <prefix_or_name>`")
                return
            self._cmd_guild(message, " ".join(tokens[1:]))
            return
        if root == "uptime":
            self._cmd_uptime(message)
            return
        if root == "soul":
            self._cmd_soul(message)
            return
        if root == "hq":
            try:
                self._cmd_hq(message, tokens[1:])
            except ValueError as error:
                self._send_text(message, str(error))
            return
        if root == "tower":
            try:
                self._cmd_tower(message, tokens[1:])
            except ValueError as error:
                self._send_text(message, str(error))
            return

        self._send_text(message, "Unknown command. Use `!help`.")

    def _extract_command(self, message: Dict[str, Any]) -> Optional[str]:
        content = normalize_message_content(message.get("content", ""))
        if not content:
            return None
        lowered = content.lower()
        if content.startswith(self.prefix):
            return content[len(self.prefix) :].strip()
        if lowered.startswith("nori "):
            return content[len("nori ") :].strip()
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
                    last_event_id = max(last_event_id, int(event.get("id", last_event_id)))
                    if event.get("type") != "message":
                        continue
                    message = event.get("message", {})
                    if self.self_email and message.get("sender_email") == self.self_email:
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
