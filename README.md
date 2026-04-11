# Nori

[![Status](https://img.shields.io/badge/status-active-success)](https://nori.fish)
[![Bot](https://img.shields.io/badge/discord%20bot-verified-5865F2?logo=discord&logoColor=white)](https://discord.com/application-directory/873677970928193568)
[![License](https://img.shields.io/badge/license-proprietary-orange)](https://nori.fish/license)

> A comprehensive suite of tools and services for Wynncraft, featuring Discord/Kook bot integration, modern web interfaces, and public APIs.

Nori started as a simple Discord bot and evolved into a full-featured ecosystem of tools for the Wynncraft MMORPG community. Built with passion and driven by community feedback, Nori provides everything from real-time game statistics to advanced item analysis and leaderboard tracking.

## Quick Start

- [Add Bot to Discord](https://discord.com/api/oauth2/authorize?client_id=873677970928193568&permissions=277028662336&scope=bot)
- [Run Zulip Bot Runtime](src/bot/nori_zulip.py)
- [Visit Web Interface](https://nori.fish)
- [View API Documentation](https://nori.fish/docs/)
- [Join Community Discord](https://discord.gg/eDssA6Jbwd)

### Zulip runtime setup

Use `src/bot/nori_zulip.py` on this branch to run Nori on Zulip.

1. Install dependencies: `pip install -r src/bot/requirements-zulip.txt`
2. Set `ZULIP_EMAIL`, `ZULIP_API_KEY`, `ZULIP_SITE` in `.env` at the project root (fallback: `~/.env`)
3. Start the bot: `python src/bot/nori_zulip.py`

You can run commands with the configured prefix (default `!`) or by mentioning the bot at the start of the message (for example `@**Nori** help`).

Supported commands:

- `!help`
- `!ping`
- `!nori`
- `!player <username>`
- `!guild <prefix_or_name>`
- `!uptime`
- `!soul`
- `!hq links=<n> ext=<n> [damage=11] [attack=11] [hp=11] [defense=11]`
- `!tower links=<n> [damage=11] [attack=11] [hp=11] [defense=11]`
- `!gxp [level=<n>]`
- `!lb raid <all|tna|tcc|nol|nog> [page=<n>] [size=<n>]`
- `!lb stat <chests|mobs|wars|dungeons|playtime|pvp_kills|quests|levels> [page=<n>] [size=<n>]`
- `!lb profession <profession|professionsGlobal> [page=<n>] [size=<n>]`
- `!item search <name>`
- `!item roll <name> [amp=<0-20>]`
- `!item changelog [item|ingredient] [date=YYYY-MM-DD]`
- `!item check <encoded_item>`
- `!item weigh <encoded_item>`
- `!item scale <mythic_name>`
- `!item evaluate <mythic_name> <stat1> [stat2 ... stat7]`
- `!item pc ...` / `!item pricecheck ...`
- `!item sales <name> <price_in_stacks>`
- `!item lootpool [region=<name>]`
- `!item history <name>`

## Features

### Player & Guild Statistics
- Real-time player statistics and tracking
- Comprehensive guild information and rankings
- Historical data and progress tracking
- [Player Stats](https://nori.fish/wynn/player) | [Guild Stats](https://nori.fish/wynn/guild)

### Leaderboards
- **Guild Leaderboards** - Track top guilds across various categories
- **Raid Statistics** - Individual and guild raid performance
- **Player Rankings** - Stats, chests, and profession leaderboards
- **Profession Rankings** - Global profession leaderboards
- [View All Leaderboards](https://nori.fish/wynn/leaderboard)

### Item Systems
- **Item Analysis** - Decode and analyze Wynncraft items
- **Price Estimation** - ML-powered price checking for mythic items
- **Item Weights** - Calculate item value and quality
- **Lootpool Tracking** - Weekly lootrun camp reward pools
- **Item Changelog** - Track item changes over time
- **Mythic Items** - Browse and search mythic item database
- **Item Simulation** - Simulate item rerolls and modifications
- [Item Tools](https://nori.fish/wynn/item)

### Build Systems
- **Class Build Search** - Find optimal builds for your class
- **Recipe Search** - Search crafting recipes and ingredients
- **Build Showcase** - Share and discover community builds
- [Build Tools](https://nori.fish/wynn/build)

### Utilities
- **Server Uptime** - Real-time server status and uptime tracking
- **Soul Point Timer** - Track soul point regeneration
- **Guild Tower Stats** - Calculate and analyze guild tower statistics
- **Online Players** - View current online player activity
- **Aspects** - Browse and search aspect information
- [All Utilities](https://nori.fish/wynn)

## Architecture

Nori is built with a modular architecture consisting of three main components:

- **Bot** (`src/bot/`) - Discord/Kook bot implementation with command handlers
- **Web** (`src/web/`) - Frontend web application with interactive interfaces
- **Database** (`src/db/`) - Backend services, APIs, and data management

See [src/README.md](src/README.md) for detailed information about each component.

## Documentation

- [API Documentation](https://nori.fish/docs/api.md) - Complete API reference
- [Command Guide](https://nori.fish/docs/commands.md) - Bot command documentation
- [Tower Guide](https://nori.fish/docs/tower.md) - Guild tower mechanics

## Links

- **Web Interface**: [nori.fish](https://nori.fish)
- **Discord Bot**: [Add to Server](https://discord.com/application-directory/873677970928193568)
- **Kook Bot** (China): [Bot Market](https://www.botmarket.cn/bot/28)
- **Community Discord**: [Join Server](https://discord.gg/eDssA6Jbwd)
- **GitHub**: [RawFish69](https://github.com/RawFish69)

## Source Code Notice

The core services (Discord bot implementation, API backend) are currently closed-source. Public documentation and API access are available for community developers. Development utilities and testing tools are available in the repository.

## Contact

- **Discord**: rawfish69
- **GitHub**: [@RawFish69](https://github.com/RawFish69)

## License

See [Website License](https://nori.fish/license) for terms and conditions.

---

*Made for the Wynncraft community*
