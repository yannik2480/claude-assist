# Claude Assist as a standalone container

Run Claude Assist next to a Home Assistant **container** (no Supervisor, no
add-ons). It is the same image and code as the add-on: without a
`SUPERVISOR_TOKEN` it starts in standalone mode, reads its settings from
environment variables (compose file, `.env`) and/or `data/config.yaml`, and talks to Home Assistant over its normal API.

```
Assist dialog ──► Claude Assist integration ──HTTP :8099──► claude-assist container
(in Home Assistant)                                          ├─ Claude Code (your subscription)
                                                             └─ ha-mcp ──HA_URL + HA_TOKEN──► Home Assistant
```

## What you need

- Docker with the Compose plugin, `amd64` or `arm64`
- Home Assistant 2026.6 or newer, running as a container
- A Claude Pro or Max subscription
- An administrator account in Home Assistant (for the access token)

## The image

GitHub Actions builds the image for `amd64` and `arm64` and publishes it as
`ghcr.io/<owner>/claude-assist` with these tags:

| Tag | Points to |
|---|---|
| `latest` | the newest build of `main` |
| `<version>` (e.g. `0.3.0`) | the first build of that add-on version; it never changes afterwards |
| `sha-<commit>` | one exact build |

Pin a version tag in `docker-compose.yml` if you want updates only when you
change it; `latest` follows `main`.

> **For the repository owner:** GitHub creates a new container package as
> **private**. After the first workflow run, open GitHub → your profile →
> *Packages* → `claude-assist` → *Package settings* → *Change visibility* →
> *Public*, once. Until then `docker compose pull` fails for everyone else with
> "unauthorized".

## Setup in 6 steps

**1. Get the files.** Copy this folder (`docker-compose.yml`,
`docker-compose.bridge.yml`, `.env.example`) to the Docker host, e.g.
`~/claude-assist/`.

**2. Pick the network variant.**

| Your Home Assistant container runs … | Use | `HA_URL` | Host for the integration |
|---|---|---|---|
| with `network_mode: host` (most common) | `docker-compose.yml` | `http://host.docker.internal:8123` | `127.0.0.1` |
| on a Docker network (bridge) | `docker-compose.bridge.yml` (or copy its `claude-assist` service into your own compose file) | `http://homeassistant:8123` (the HA service name) | `claude-assist` |

Not sure? `docker inspect homeassistant --format '{{.HostConfig.NetworkMode}}'`
prints `host` for the first case.

**3. Create `.env`.**
```bash
cp .env.example .env
```

**4. Fill in the two tokens** in `.env`:

- `CLAUDE_CODE_OAUTH_TOKEN`: a long-lived (1 year) token for your Claude
  subscription. `claude setup-token` *is* the sign-in: it needs no earlier
  login, no running service and no token in `.env`. Choose one way:

  **a) In the container, on the Docker host** (no second computer needed)
  ```bash
  docker compose run --rm -it claude-assist claude setup-token
  ```
  This starts a one-off container that only runs `claude setup-token` (the
  service is not started, nothing is stored). It prints a sign-in link because
  the container has no browser:
  1. Open the link in a browser on any device (phone, laptop).
  2. Sign in with the Claude account that has the Pro/Max subscription and
     allow access.
  3. Copy the code shown in the browser and paste it into the terminal.
  4. The terminal prints the token `sk-ant-oat01-…`. Copy it completely
     (it may wrap across lines; line breaks are removed automatically).

  **b) With Claude Code on another computer** (Windows, macOS, Linux)
  1. Install Claude Code, see
     [code.claude.com/docs](https://code.claude.com/docs/en/overview).
  2. In a terminal run `claude setup-token`. A browser window opens; sign in
     and allow access (if no browser opens, use the printed link as in a).
  3. Copy the printed `sk-ant-oat01-…` token.

  Either way, put it into `.env` as `CLAUDE_CODE_OAUTH_TOKEN=sk-ant-oat01-…`.
  The token is only shown once; if it gets lost, just create a new one.
- `HA_TOKEN`: in Home Assistant open your profile (bottom left) → *Security*
  → *Long-lived access tokens* → *Create token*. Use an **administrator**
  account.

**5. Check and start.**
```bash
docker compose run --rm claude-assist check   # tests settings, HA access and the Claude login
docker compose up -d
docker compose logs claude-assist             # shows host, port and key
```
The defaults work. To change settings, use the `environment:` block of the
compose file or `data/config.yaml` (see [Settings](#settings)). If no option is
set as a variable, the first start writes `data/config.yaml` with every option
explained.

**6. Add the integration in Home Assistant.** Install *Claude Assist* from
the Marketplace (HACS), restart Home Assistant, then *Settings → Devices &
services → Add integration → Claude Assist* and enter the **host**, port
**8099** and the **key** from the log. Finally pick Claude Assist as the
conversation agent under *Settings → Voice assistants*.

## Settings

### `.env` (secrets and environment)

| Variable | Required | Meaning |
|---|---|---|
| `CLAUDE_CODE_OAUTH_TOKEN` | yes | Claude subscription token from `claude setup-token` |
| `HA_TOKEN` | yes | Long-lived access token of a Home Assistant administrator |
| `HA_URL` | – | Home Assistant address, set in the compose file (default `http://homeassistant:8123`) |
| `CLAUDE_ASSIST_HOST` | – | Host shown in the log for the integration (compose file sets it) |
| `CLAUDE_ASSIST_API_KEY` | – | Fixed key for the integration; empty = generated once into `data/api_key` |
| `CLAUDE_ASSIST_<OPTION>` | – | Any option below, see [Options as variables](#options-as-variables) |
| any other, e.g. `TRILIUM_TOKEN` | – | Used in `config.yaml` or the compose file as `${TRILIUM_TOKEN}` |

### Options

The same options as the add-on. Every option is optional. Set it either as a
variable (`environment:` in the compose file, or `.env`) or in
`data/config.yaml`; a variable wins over the file. With only variables, no
`config.yaml` is needed and none is written.

| Option (`config.yaml`) | Variable | Default | Meaning |
|---|---|---|---|
| `model` | `CLAUDE_ASSIST_MODEL` | `sonnet` | `sonnet`, `opus` (more thorough, slower) or `haiku` (fastest) |
| `timeout` | `CLAUDE_ASSIST_TIMEOUT` | `240` | Seconds per answer, 30–600 |
| `extra_instructions` | `CLAUDE_ASSIST_EXTRA_INSTRUCTIONS` | `""` | Added to Claude's system prompt (house rules, naming) |
| `extra_mcp_servers` | `CLAUDE_ASSIST_EXTRA_MCP_SERVERS` | `[]` | More MCP servers: `name`, `url`, `min_level` (`read`/`control`/`edit`/`admin`, default `admin`) and the sign-in, see [below](#signing-in-to-additional-mcp-servers) |
| `confirm_changes` | `CLAUDE_ASSIST_CONFIRM_CHANGES` | `true` | Configuration changes run only after the user agrees in the chat |
| `confirm_tools` | `CLAUDE_ASSIST_CONFIRM_TOOLS` | `[]` | Tools that need that confirmation; empty = default list, `*` as wildcard |
| `confirm_exempt` | `CLAUDE_ASSIST_CONFIRM_EXEMPT` | `[]` | Calls that never need it, as `tool:action`; empty = read-only actions of the `ha_manage_*` tools |
| `confirm_keep_minutes` | `CLAUDE_ASSIST_CONFIRM_KEEP_MINUTES` | `15` | Minutes a blocked change waits for "yes"; a clear "no" cancels it, `0` = next message only |
| `confirm_after_question` | `CLAUDE_ASSIST_CONFIRM_AFTER_QUESTION` | `true` | A "yes" to Claude's question allows the change even if Claude asked before trying it (not for deleting or restarting) |
| `confirm_words` | `CLAUDE_ASSIST_CONFIRM_WORDS` | `[]` | Extra words or phrases that count as "yes" |
| `approval_notify` | `CLAUDE_ASSIST_APPROVAL_NOTIFY` | `[]` | Notify services for phone approval, e.g. `notify.mobile_app_my_phone`; empty = off |
| `approval_scope` | `CLAUDE_ASSIST_APPROVAL_SCOPE` | `satellite` | Phone approval for `satellite` requests only, `always` or `never` |
| `approval_actions` | `CLAUDE_ASSIST_APPROVAL_ACTIONS` | `[]` | Actions that need phone approval; empty = locks, alarm, deleting, restart |
| `approval_timeout` | `CLAUDE_ASSIST_APPROVAL_TIMEOUT` | `60` | Seconds to wait for *Allow*, 15–300 |
| `web_access` | `CLAUDE_ASSIST_WEB_ACCESS` | `off` | `off`, `search` or `search_fetch` (search and open pages), see the [docs](../claude_assist/DOCS.md#web-access) |
| `web_min_level` | `CLAUDE_ASSIST_WEB_MIN_LEVEL` | `admin` | Lowest permission level with web access |
| `web_fetch_domains` | `CLAUDE_ASSIST_WEB_FETCH_DOMAINS` | `[]` | Only with `search_fetch`: domains Claude may open; empty = any |
| `web_guard` | `CLAUDE_ASSIST_WEB_GUARD` | `true` | After web content, every change or switch needs a "yes" for that exact call; phone approvals apply to chat too |

#### Options as variables

The compose files list every variable, commented out. How values are written:

- **Yes/no**: `"true"` / `"false"` (also `1`/`0`, `ja`/`nein`, `on`/`off`). Quote them in the compose file.
- **Numbers**: as usual; out-of-range values are clamped and reported.
- **Lists**: comma-separated, e.g. `notify.mobile_app_a, notify.mobile_app_b`, or as JSON `["a", "b"]`.
- **Longer text and `extra_mcp_servers`**: a YAML block with `|`. `extra_mcp_servers` takes the same YAML (or JSON) as in `config.yaml`.
- An empty variable counts as not set.

```yaml
    environment:
      CLAUDE_ASSIST_MODEL: sonnet
      CLAUDE_ASSIST_APPROVAL_NOTIFY: notify.mobile_app_my_phone
      CLAUDE_ASSIST_EXTRA_INSTRUCTIONS: |
        Answer briefly. The house has two floors.
      CLAUDE_ASSIST_EXTRA_MCP_SERVERS: |
        - name: trilium
          url: https://notes.example.com/mcp
          token: ${TRILIUM_TOKEN}      # TRILIUM_TOKEN=… in .env
          min_level: admin
```

The start message and `check` say where the settings came from and report
unknown `CLAUDE_ASSIST_…` variables, with a suggestion for typos.

#### `data/config.yaml`

The file written on the first start (also in [`config.example.yaml`](config.example.yaml))
explains each option. Example with Trilium as a memory and phone approval:

```yaml
model: sonnet
extra_mcp_servers:
  - name: trilium
    url: https://notes.example.com/mcp
    token: ${TRILIUM_TOKEN}      # TRILIUM_TOKEN=… in .env
    min_level: admin
approval_notify: [notify.mobile_app_my_phone]
```

### Signing in to additional MCP servers

Each entry in `extra_mcp_servers` uses whatever the server expects; secrets go
into `.env` and are referenced as `${NAME}`:

| Server expects | In `config.yaml` | Sent as |
|---|---|---|
| Bearer token | `token: ${MY_TOKEN}` | `Authorization: Bearer …` |
| User name and password | `username: claude` + `password: ${MY_PASSWORD}` | `Authorization: Basic …` |
| API key in its own header | `header_name: X-API-Key` + `header_value: ${MY_KEY}` | `X-API-Key: …` |
| Several headers or another scheme | `headers:` with `Name: value` lines | as given |
| Nothing | – | – |

```yaml
extra_mcp_servers:
  - name: wiki
    url: https://wiki.example.com/mcp
    username: claude
    password: ${WIKI_PASSWORD}
    min_level: edit
  - name: tickets
    url: https://tickets.example.com/mcp
    headers:
      Authorization: Token ${TICKETS_TOKEN}
      X-Tenant: haus9
```

The log and `check` show the method per server ("Token", "Basic", "Header
X-API-Key"), never the secret. If two fields set the same header, the later one
in the table wins and the log says so. OAuth sign-in in the browser (Notion,
GitHub …) is not supported yet.

After a change: `docker compose restart claude-assist`. Typos are reported at
start and by `check`, with a suggestion ("did you mean …").

Who may use Claude Assist (permission levels per user and per voice satellite)
is set in the **integration** in Home Assistant, exactly as with the add-on.

## Everyday commands

| Task | Command |
|---|---|
| Check settings and connections | `docker compose run --rm claude-assist check` |
| Show host, port and key again | `docker compose logs claude-assist \| grep "Integration einrichten"` |
| Update | `docker compose pull && docker compose up -d` |
| New Claude token (after a year) | `docker compose run --rm -it claude-assist claude setup-token` (or `claude setup-token` on another computer), put it in `.env`, `docker compose up -d` |

## Troubleshooting

| Message (log or `check`) | Fix |
|---|---|
| `HA_TOKEN fehlt` | Create the long-lived token (step 4) and put it in `.env` |
| `lehnt HA_TOKEN ab` | Token wrong or deleted; create a new one with an administrator account |
| `Home Assistant unter … nicht erreichbar` | `HA_URL` does not match the network variant (step 2) |
| `Claude-Token fehlt` / `Claude-Anmeldung fehlgeschlagen` | Create a new token with `claude setup-token` and copy it completely |
| `Einstellungen aus /data/options.json (vom Add-on übernommen)` | `data/` was copied from the add-on. It works; to change settings create `data/config.yaml` (then `options.json` is ignored) |
| `Unbekannte Option '…'` | Typo in `config.yaml`; the message suggests the right name |
| `Unbekannte Variable CLAUDE_ASSIST_…` | Typo in a variable name; the message suggests the right one |
| `… ist kein Ja/Nein-Wert` / `… ist kein gültiges YAML/JSON` | Value of a variable; quote yes/no values, write `extra_mcp_servers` as a YAML block with `\|` |
| `Umgebungsvariable … ist nicht gesetzt` | `config.yaml` (or a `CLAUDE_ASSIST_…` value) uses `${NAME}` but `.env` has no `NAME=` |
| MCP server tools missing or `401` from an extra server | Check the sign-in fields and the secret in `.env`; `check` shows which method is used |
| `config.yaml ist kein gültiges YAML` | Usually indentation or tabs; indent with spaces |
| Integration: cannot connect | Host/port from the log; with `network_mode: host` the port must be published on `127.0.0.1:8099`. Changed host, port or key: integration menu → *Reconfigure* |
| `docker compose pull`: unauthorized | The image package is still private on GitHub (see [The image](#the-image)): the owner makes it public once, or you `docker login ghcr.io` |

## Security

- `HA_TOKEN` gives full administrator access to Home Assistant, the same
  access the add-on gets from the Supervisor. Keep `.env` private. Claude only
  uses it through the permission levels, confirmations and phone approvals,
  which the hook checks for every single tool call.
- Port 8099 needs no internet access. Publish it on `127.0.0.1` only, or not
  at all on a shared Docker network. Requests also need the key.
- `data/` holds the integration key and conversation sessions; back it up
  with your Home Assistant configuration.
