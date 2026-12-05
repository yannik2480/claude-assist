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

- Home Assistant OS or Supervised (add-ons are required), on `amd64` or `aarch64`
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

## Configuration

| Option | Default | Description |
|---|---|---|
| Claude Code token | – | Long-lived token from `claude setup-token`. |
| Model | `sonnet` | `sonnet`, `opus` (more thorough, slower) or `haiku` (faster). |
| Timeout | `240` | Seconds Claude may take for one answer (30–600). |
| Extra instructions | – | Added to Claude's system prompt, e.g. house rules or naming conventions. |

## Safety model

Claude can change your whole configuration, so Claude Assist is deliberately
conservative:

- **Admins only.** The agent answers only signed-in Home Assistant
  administrators. Other users, voice satellites and automations get a refusal.
- **Asks before changing things.** Before it creates, edits or deletes
  configuration, or restarts Home Assistant, Claude describes the change and
  waits for your "yes" in the next message. Controlling devices happens
  directly.
- **Home Assistant tools only.** Claude Code's shell, file, web and sub-agent
  tools are disabled. It only gets the ha-mcp tools.
- **Not exposed.** The add-on's API is reachable only on the internal
  Supervisor network and requires a key. ha-mcp listens on localhost only.

The confirmation step is an instruction to the model, not a technical lock.
Keep backups, as you would with any tool that can edit your configuration.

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
| "… nur von Administratoren …" (admins only) | Use Assist while signed in as an administrator. |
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
