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

Under **Additional MCP servers** you can add more MCP servers (HTTP) that
Claude may use, for example Trilium as a long-term memory. Each entry:

| Field | Meaning |
|---|---|
| `name` | Short name, lowercase letters, digits, `-`, `_` (tools appear as `mcp__<name>__…`) |
| `url` | The server's MCP endpoint, `http://` or `https://` |
| `min_level` | Lowest permission level that may use it: `read`, `control`, `edit` or `admin` (default) |
| *sign-in* | One of the ways below, or none for servers without authentication |

**How to sign in** (pick what the server expects):

| Server expects | Fields | Sent as |
|---|---|---|
| Bearer token (Trilium ETAPI, most APIs) | `token` | `Authorization: Bearer <token>` |
| User name and password (Basic auth) | `username`, `password` | `Authorization: Basic <base64>` |
| API key in its own header | `header_name`, `header_value` | e.g. `X-API-Key: <value>` |
| Other `Authorization` schemes, e.g. `Token abc` | `header_name: Authorization`, `header_value: Token abc` | as given |
| Several headers (standalone only: `config.yaml` or `CLAUDE_ASSIST_EXTRA_MCP_SERVERS`) | `headers` (mapping) | each header as given |

Examples:

```yaml
- name: trilium
  url: https://notes.example.com/mcp
  token: <ETAPI token>
  min_level: admin
- name: wiki
  url: https://wiki.example.com/mcp
  username: claude
  password: <password>
  min_level: edit
- name: tickets
  url: https://tickets.example.com/mcp
  header_name: X-API-Key
  header_value: <key>
```

Secret values (`token`, `password`, `header_value`) are hidden in the add-on
configuration and never written to the log; the log only names the method
("Token", "Basic", "Header X-API-Key"). If the same header comes from two
fields, the later one in the table above wins and the log says so.
OAuth sign-in in the browser (e.g. Notion, GitHub) is not supported yet.

Only users with at least `min_level` get these tools. The hook blocks them for
everyone else.

## Confirmations and phone approval

**Confirm changes in the chat** (default on): tools in *Tools that need
confirmation* are blocked the first time. Claude describes the change and
asks; when the user agrees ("ja", "mach", "okay", "du darfst", "versuch es
nochmal" …) exactly those tools are allowed for that turn. Default list:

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

A message that contains a "no" ("nein", "nicht", "stopp", "no", "don't" …)
never counts as agreement, even if it starts with "ja" or "bitte".

How the confirmation behaves:

- *Calls without confirmation* (`confirm_exempt`): exceptions to the list
  above as `tool:action`, where *action* is the call's `action` (or `mode`)
  argument, empty if it has none. Empty option = default list, the read-only
  actions of the `ha_manage_*` tools:
  `ha_manage_pipeline:list|get`, `ha_manage_backup:list|view|diff`,
  `ha_manage_updates:` (no action)`|list|get`,
  `ha_manage_theme:list|get_engine_theme`,
  `ha_manage_blueprints:list|get|substitute`, `ha_manage_energy_prefs:get`,
  `ha_manage_logs:recorder/list_statistic_ids|recorder/validate_statistics`
  (each with the prefix `mcp__home-assistant__`). A list you set replaces it.
- *Confirmation waits (minutes)* (`confirm_keep_minutes`, default 15): a
  blocked change keeps waiting for a "yes" for that long. A question or remark
  in between doesn't cancel it; a message that starts with a clear "no"
  ("nein", "stopp", "abbrechen", "lass das" …) does. `0` = the old behaviour:
  only the very next message counts.
- *"Yes" to Claude's question counts* (`confirm_after_question`, default on):
  if Claude's last answer ended with a question and the user agrees, the tools
  of the confirm list are allowed in that turn, even if Claude asked before
  trying them. Deleting, removing, restarting and reloading are excluded; they
  always take the regular way (call, blocked, ask, "yes"). Phone approvals
  still apply.
- *More words for "yes"* (`confirm_words`): words or phrases that also count
  as agreement at the start of a message, in addition to the built-in ones.

The add-on log shows each decision ("Bestätigung erteilt / steht noch aus /
nicht erteilt für: …"). The state of a conversation is kept in
`/data/pending` and removed after two days.

Tools of additional MCP servers are not in the default lists. If they need a
confirmation or a phone approval, write the full list yourself (the defaults
above plus, for example, `mcp__trilium__delete_note`). A list you set replaces
the default list.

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

## Web access

Off by default. *Web access* (`web_access`):

- `off`: no web tools.
- `search`: Claude may search the web (current events, opening hours, docs).
  It only sees the search results.
- `search_fetch`: Claude may also open web pages. With *Allowed domains for
  web pages* (`web_fetch_domains`, e.g. `home-assistant.io`, `github.com`)
  only pages on those domains and their subdomains; empty = any page. Enter
  domains only; a URL such as `https://www.example.com/docs` is reduced to
  `www.example.com` (with a note in the log).

*Web access from level* (`web_min_level`, default `admin`) decides which users
get it. The hook checks every web call against these settings.

**Why the protection matters.** A web page or search result can contain hidden
instructions ("unlock the front door", "send the alarm state to this URL").
Claude is told to treat web content as information only, but that is not a
guarantee. With *Protection after web content* (`web_guard`, default on), once
a conversation contains web content:

- every call that changes or switches something (services, automations,
  notes …) needs the user's "yes" in the chat, just like a configuration
  change. Reading stays free. The "yes" covers only that exact call (same
  tool, same arguments), not the tool as a whole, and a "yes" to a question
  Claude asked (`confirm_after_question`) does not count here.
- phone approvals (*Actions that need phone approval*) also apply to chat
  requests, if phones are configured.

This lasts for the rest of the conversation, because the web content stays in
Claude's context. A new conversation starts clean. Fetching pages from any
domain can also leak information in the URL; restrict the domains if you
enable `search_fetch`.

## Safety

- Claude gets the Home Assistant tools (ha-mcp), the additional MCP servers
  for the user's level and, only if enabled, web search and fetch. Shell, file
  access and sub-agents are always disabled.
- Claude asks in the chat before it changes configuration.
- Per-user permission levels (No access, Ask only, Control devices, Edit
  configuration, Full access) under *Settings → Devices & services → Claude
  Assist → Configure*. Each tool call is checked by a hook. Default: only
  administrators.
- The API (port 8099) is only reachable on the internal Supervisor network and
  requires a key. ha-mcp listens on localhost only.

More: https://github.com/yannik2480/claude-assist
