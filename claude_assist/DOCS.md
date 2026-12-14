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

## Additional MCP servers

Under **Additional MCP servers** you can add more MCP servers that Claude may
use, for example Trilium:

```yaml
- name: trilium
  url: https://notes.example.com/mcp
  token: <ETAPI token>   # sent as "Authorization: Bearer <token>"
  min_level: admin       # read | control | edit | admin (default admin)
```

Only users with at least `min_level` get these tools. The hook blocks them for
everyone else.

## Confirmations and phone approval

**Confirm changes in the chat** (default on): tools in *Tools that need
confirmation* are blocked the first time. Claude describes the change and
asks; only if the user's next message agrees ("ja", "mach", "okay" …) are
exactly those tools allowed for that turn. Default list:

- `mcp__home-assistant__ha_config_set_*`
- `mcp__home-assistant__ha_config_remove_*`
- `mcp__home-assistant__ha_config_delete_*`
- `mcp__home-assistant__ha_set_entity`
- `mcp__home-assistant__ha_set_device`
- `mcp__home-assistant__ha_set_area_or_floor`
- `mcp__home-assistant__ha_set_zone`
- `mcp__home-assistant__ha_set_integration`
- `mcp__home-assistant__ha_remove_entity`
- `mcp__home-assistant__ha_remove_device`
- `mcp__home-assistant__ha_remove_area_or_floor`
- `mcp__home-assistant__ha_remove_zone`
- `mcp__home-assistant__ha_remove_helpers_integrations`
- `mcp__home-assistant__ha_manage_*`
- `mcp__home-assistant__ha_restart`
- `mcp__home-assistant__ha_reload_core`
- `mcp__home-assistant__ha_delete_file`
- `mcp__trilium__set_note_content`
- `mcp__trilium__edit_note_content`
- `mcp__trilium__delete_note`
- `mcp__trilium__delete_attribute`

**Phone approval**: set *Phone approval via* to one or more notify services
(`notify.mobile_app_…`). Actions in *Actions that need phone approval* then
send a notification with "Erlauben / Ablehnen" and wait (*Approval timeout*).
No answer = refused. *Phone approval for*: `satellite` (default, only requests
from voice satellites), `always` or `never`. Default list:

- `lock.*`
- `alarm_control_panel.*`
- `mcp__home-assistant__ha_config_remove_*`
- `mcp__home-assistant__ha_config_delete_*`
- `mcp__home-assistant__ha_remove_*`
- `mcp__home-assistant__ha_restart`
- `mcp__trilium__delete_note`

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
