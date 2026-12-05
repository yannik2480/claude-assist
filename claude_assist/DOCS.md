# Claude Assist

Runs Claude Code in the background so the **Claude Assist** integration can
offer it as a conversation agent in the Assist dialog.

## Setup

1. On a computer with Claude Code, run `claude setup-token` and paste the
   token into **Claude Code token** (line breaks are ignored).
2. Start the add-on.
3. Restart Home Assistant and confirm the discovered **Claude Assist**
   integration (install it from HACS first).
4. *Settings → Voice assistants*: add an assistant with the conversation agent
   **Claude Assist**.

## Safety

- Claude only gets the Home Assistant tools (ha-mcp). Shell, file access and
  web are disabled.
- Claude asks in the chat before it changes configuration.
- Per-user permission levels (No access, Ask only, Control devices, Edit
  configuration, Full access) under *Settings → Devices & services → Claude
  Assist → Configure*. Each tool call is checked by a hook. Default: only
  administrators.
- The API (port 8099) is only reachable on the internal Supervisor network and
  requires a key. ha-mcp listens on localhost only.

More: https://github.com/yannik2480/claude-assist
