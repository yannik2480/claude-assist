<p align="center"><img src="images/icon.png" width="128" alt="Claude Assist icon"></p>

# Claude Assist


**Claude Code as a conversation agent for Home Assistant Assist, running on your Claude subscription. No API key needed.**

Claude Assist puts Claude in the Assist dialog you already use, so it is
available everywhere: the chat bubble in every dashboard, the Home Assistant
companion apps, and Android's assistant shortcut. You talk to it in plain
language, and it can **control devices and also build and edit your
configuration**: automations, scripts, scenes, helpers and dashboards.

> "Create an automation that turns off all lights at 22:00 on weekdays."
> "Build me a dashboard for the living room."
> "Why didn't my hallway motion automation run last night?"

[![Add add-on repository](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fyannik2480%2Fclaude-assist)
[![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=yannik2480&repository=claude-assist&category=integration)

---

## Why

Home Assistant's built-in LLM conversation agents need a pay-per-use API key,
and through Assist they can only control devices, not change your setup.
Claude Assist runs the official **Claude Code** CLI instead, signed in with
your own Claude Pro/Max subscription, and gives it the
[ha-mcp](https://github.com/homeassistant-ai/ha-mcp) tool set, so it can read
and change your Home Assistant configuration the way you would in the UI.

## How it works

```
Assist dialog ──► Claude Assist integration ──► Claude Assist add-on
(any dashboard,    (conversation agent)          ├─ Claude Code (headless, your subscription)
 companion app)                                  └─ ha-mcp ──► Home Assistant API
```

- **Add-on (`claude_assist/`)** runs `claude -p` for each message, with the
  Home Assistant MCP server kept running in the background. Each Assist
  conversation maps to one Claude Code session, so follow-up messages keep
  their context.
- **Integration (`custom_components/claude_assist/`)** registers a
  conversation agent and forwards Assist messages to the add-on over the
  internal Supervisor network. The add-on announces itself, so the
  integration is discovered automatically.

## Requirements

- Home Assistant OS or Supervised for the add-on, or any Home Assistant plus Docker for the
  [standalone container](#standalone-with-docker-without-the-supervisor); `amd64` or `aarch64`
- Home Assistant 2026.6 or newer
- A Claude Pro or Max subscription and a computer with
  [Claude Code](https://code.claude.com/docs/en/overview) installed, to create a token once
- HACS / the Marketplace, to install the integration

## Installation

1. **Add-on:** click the first badge above, or go to *Settings → Add-ons →
   Add-on store → ⋮ → Repositories* and add
   `https://github.com/yannik2480/claude-assist`. Install **Claude Assist**.
   The image is built on your machine, which takes a few minutes.
2. **Integration:** click the second badge, or add
   `yannik2480/claude-assist` as a custom repository of type *Integration* in
   HACS. Download **Claude Assist**.
3. **Token:** on your computer, run
   ```bash
   claude setup-token
   ```
   Sign in, then paste the `sk-ant-oat01-…` token into the add-on's
   **Configuration → Claude Code token**. Line breaks from copying are ignored.
4. Start the add-on and **restart Home Assistant**.
5. *Settings → Devices & services*: confirm the discovered **Claude Assist**.
6. *Settings → Voice assistants → Add assistant*: pick **Claude Assist** as the
   conversation agent. Optionally turn on *Prefer handling commands locally*,
   so simple commands like "turn on the kitchen light" stay instant and only
   the rest goes to Claude. Star it to make it your preferred assistant.

Open Assist (the chat bubble at the top right, or press `a`) and start talking.

## Standalone with Docker (without the Supervisor)

Running Home Assistant as a plain container (no add-ons)? Run Claude Assist as
a second container next to it: same image, same features. Without a
`SUPERVISOR_TOKEN` it switches to standalone mode.

| | Add-on | Standalone |
|---|---|---|
| Settings | Add-on configuration | `CLAUDE_ASSIST_<OPTION>` variables in the compose file and/or `data/config.yaml`, secrets in `.env` |
| Home Assistant access | Supervisor | `HA_URL` + long-lived access token of an administrator |
| Integration setup | discovered automatically | added manually (host, port 8099, key from the log) |
| Claude token | `claude setup-token` on a computer | `claude setup-token` on a computer, or `docker compose run --rm -it claude-assist claude setup-token` on the Docker host |
| Check the setup | add-on log | `docker compose run --rm claude-assist check` |
| Updates | add-on update | `docker compose pull && docker compose up -d` |

The image is built by GitHub Actions for amd64 and arm64
(`ghcr.io/<owner>/claude-assist`). Step-by-step guide, option reference and
troubleshooting: **[standalone/README.md](standalone/README.md)**.

## Configuration

| Option | Default | Description |
|---|---|---|
| Claude Code token | – | Long-lived token from `claude setup-token`. |
| Model | `sonnet` | `sonnet`, `opus` (more thorough, slower) or `haiku` (faster). |
| Timeout | `240` | Seconds Claude may take for one answer (30–600). |
| Extra instructions | – | Added to Claude's system prompt, e.g. house rules or naming conventions. |
| Additional MCP servers | – | More MCP servers over HTTP (e.g. Trilium): `name`, `url`, `min_level` and the sign-in the server expects: `token` (Bearer), `username` + `password` (Basic) or `header_name` + `header_value` (e.g. `X-API-Key`). Details in [DOCS.md](claude_assist/DOCS.md#additional-mcp-servers). |
| Confirm changes in the chat | on | Technical two-step confirmation for configuration changes. |
| Tools that need confirmation | – | Empty = default list. Tool names, `*` as wildcard. |
| Calls without confirmation | – | Exceptions as `tool:action`. Empty = read-only actions (`list`, `get` …) of the `ha_manage_*` tools. |
| Confirmation waits (minutes) | `15` | How long a blocked change waits for "yes"; questions in between don't cancel it, a clear "no" does. `0` = next message only. |
| "Yes" to Claude's question counts | on | A "yes" to Claude's question allows the change even if Claude asked before trying it (not for deleting or restarting). |
| More words for "yes" | – | Extra words or phrases that count as agreement. |
| Phone approval via | – | `notify.mobile_app_…` services. Empty = off. |
| Phone approval for | `satellite` | `satellite`, `always` or `never`. |
| Actions that need phone approval | – | Empty = default list. `lock.*`, `alarm_control_panel.alarm_disarm` or tool names. |
| Approval timeout | `60` | Seconds to wait for "Allow" (15–300). |
| Web access | `off` | `off`, `search` (web search) or `search_fetch` (search and open pages). See [DOCS.md](claude_assist/DOCS.md#web-access). |
| Web access from level | `admin` | Lowest permission level with web access. |
| Allowed domains for web pages | – | Only with `search_fetch`: domains Claude may open. Empty = any. |
| Protection after web content | on | After web content, every change or switch needs a "yes" for that exact call; phone approvals apply to chat too. |

## Who may use it: permission levels

Open **Settings → Devices & services → Claude Assist → Configure** and pick a
level for each user:

| Level | What Claude may do for this user |
|---|---|
| **No access** | Nothing. Assist answers with a refusal. |
| **Ask only** | Read states, history, areas, calendars. Switch nothing, change nothing. |
| **Control devices** | Switch and adjust devices: lights, switches, covers, climate, fans, media players, locks, vacuums, scenes, scripts, numbers/selects, timers, to-do lists. Only by exact entity ID, no area-wide commands. No configuration changes. |
| **Edit configuration** | Everything above, plus create and change automations, scripts, scenes, helpers, dashboards, areas, labels and entity settings. Not allowed: restart, add-ons, backups, updates, adding/removing integrations, deleting devices or entities, files. |
| **Full access** | Everything Claude Assist can do. |

Defaults: administrators get **Full access**, everyone else **No access**.
Two more settings on the same page:

- **Requests without a user** (voice satellites, automations): default **No access**.
- **Satellite: …**: one level per voice satellite; "default" falls back to *Requests without a user*.
- **"Control devices": only entities exposed to Assist** (default on). Then
  these users can only control entities you exposed under *Settings → Voice
  assistants → Expose*.

The levels are **enforced technically**, not only by telling Claude: Claude
Code only gets the tools of the level, and a `PreToolUse` hook checks every
single tool call (service, target entities, domain, exposure) before it runs.

## Safety model

Claude can change your whole configuration, so Claude Assist is deliberately
conservative:

- **Per-user levels.** Only the users you allow can use it, and only with
  the level you chose (see above). By default only administrators can use it.
- **Asks before changing things.** Before it creates, edits or deletes
  configuration, or restarts Home Assistant, Claude describes the change and
  waits for your "yes" in the chat. Read-only calls run without asking. Controlling devices happens
  directly. With *Confirm changes in the chat* on (default), the `PreToolUse` hook enforces this.
- **Phone approval**: sensitive actions can require an "Allow" tap
  in the companion app, by default for voice satellites only.
- **Only the tools it needs.** Claude Code's shell, file and sub-agent tools
  are always disabled. Claude gets the ha-mcp tools, the additional MCP servers
  you configured for the user's level and, only if you turn it on, web search
  (and fetching pages). After web content, every action that changes something
  needs your "yes" (*Protection after web content*).
- **Not exposed.** The add-on's API is reachable only on the internal
  Supervisor network and requires a key. ha-mcp listens on localhost only.

The confirmation step is a technical lock in the `PreToolUse` hook (option
*Confirm changes in the chat*). Keep backups, as you would with any tool that can edit your configuration.

## Good to know

- Answers usually take **5–15 seconds**; larger changes take longer. The first
  message after the add-on starts takes about 40 seconds more while ha-mcp starts.
- Usage counts toward your Claude subscription's limits.
- Claude Code and ha-mcp are pinned in the image. New versions ship as add-on
  updates.
- Assist shows plain text, so Claude is told to keep answers short and avoid
  tables and code blocks.

## Troubleshooting

| Message in Assist | Fix |
|---|---|
| "Claude Code ist nicht angemeldet …" (not logged in) | Create a new token with `claude setup-token`, paste it into the add-on configuration, restart the add-on. |
| "… nicht erreichbar" (not reachable) | Start the add-on and check its log. |
| "Du hast keinen Zugriff auf Claude Assist …" (no access) | An administrator can give this user a level under *Claude Assist → Configure*. |
| Timeout | Raise the timeout in the add-on configuration or split the request. |

The add-on log shows every run with its duration and any error from Claude Code.

## Status

Early release (0.1.x), tested on Home Assistant 2026.12. User-facing messages
are currently German; Claude itself answers in whatever language you use.
Issues and pull requests are welcome.

## Disclaimer

Claude Assist is a community project. It is not affiliated with or endorsed by
Anthropic or the Home Assistant project. It runs the official Claude Code CLI
with your own subscription; your use is subject to Anthropic's terms.

## License

MIT, see [LICENSE](LICENSE).
