#!/usr/bin/env python3
"""Claude Assist bridge.

Runs Claude Code headless (``claude -p``) with the Home Assistant MCP server
and exposes it over a small authenticated HTTP API that the Claude Assist
integration in Home Assistant calls for every Assist message.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import secrets
import shlex
import signal
import socket
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from aiohttp import ClientSession, ClientTimeout, web

from gate import (
    DEFAULT_APPROVAL_ACTIONS,
    DEFAULT_CONFIRM_TOOLS,
    is_affirmative,
    pending_path,
    take_pending,
)
from policy import (
    LEVELS,
    allowed_tools,
    describe_level,
    hidden_tools,
    normalize_level,
)

VERSION = "0.2.1"
PORT = 8099
SERVICE = "claude_assist"

DATA = Path(os.environ.get("CLAUDE_ASSIST_DATA", "/data"))
OPTIONS_FILE = DATA / "options.json"
KEY_FILE = DATA / "api_key"
SESSIONS_FILE = DATA / "sessions.json"
MCP_FILE = DATA / "mcp.json"
WORKSPACE = DATA / "workspace"
HOME = DATA / "home"
POLICY_DIR = DATA / "policies"
HOOK_SETTINGS_FILE = DATA / "hook_settings.json"
PENDING_DIR = DATA / "pending"
HOOK_SCRIPT = Path(__file__).with_name("policy_hook.py")

CLAUDE_CMD = shlex.split(os.environ.get("CLAUDE_BIN", "claude"))
HA_MCP_CMD = shlex.split(os.environ.get("HA_MCP_BIN", "ha-mcp-web"))
HA_MCP_PORT = int(os.environ.get("HA_MCP_PORT", "8086"))
HA_MCP_READY_TIMEOUT = 120
SUPERVISOR_URL = "http://supervisor"

SESSION_MAX_AGE = 7 * 24 * 3600
MAX_TEXT_LEN = 8000
MAX_PARALLEL_RUNS = 2

# Built-in Claude Code tools Claude Assist never needs: no shell, no files,
# no web. Only the Home Assistant MCP tools remain.
DISALLOWED_TOOLS = [
    "Bash",
    "BashOutput",
    "KillShell",
    "Read",
    "Write",
    "Edit",
    "MultiEdit",
    "NotebookEdit",
    "Glob",
    "Grep",
    "LS",
    "WebFetch",
    "WebSearch",
    "Task",
    "Agent",
]

_LOGGER = logging.getLogger("claude_assist")


AUTH_MESSAGE = (
    "Claude Code ist nicht angemeldet. Erzeuge mit 'claude setup-token' einen neuen "
    "Token und trage ihn in der Konfiguration des Add-ons 'Claude Assist' ein. "
    "Achte darauf, den ganzen Token zu kopieren."
)


class ClaudeError(Exception):
    """A user-facing error from running Claude Code."""


# --------------------------------------------------------------------------
# State
# --------------------------------------------------------------------------


def load_options() -> dict[str, Any]:
    try:
        return json.loads(OPTIONS_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def load_or_create_key() -> str:
    if KEY_FILE.exists():
        key = KEY_FILE.read_text(encoding="utf-8").strip()
        if key:
            return key
    key = secrets.token_urlsafe(32)
    KEY_FILE.write_text(key, encoding="utf-8")
    KEY_FILE.chmod(0o600)
    return key


_SERVER_NAME = re.compile(r"^[a-z0-9_-]{1,40}$")


def extra_mcp_servers(options: dict[str, Any]) -> list[dict[str, str]]:
    """Valid additional MCP servers from the add-on options.

    Each entry: name, url, optional token (sent as "Authorization: Bearer"),
    min_level (lowest permission level that may use it, default "admin").
    """
    servers: list[dict[str, str]] = []
    seen: set[str] = {"home-assistant"}
    for raw in options.get("extra_mcp_servers") or []:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "").strip().lower()
        url = str(raw.get("url") or "").strip()
        if not _SERVER_NAME.match(name) or name in seen or not url.startswith(("http://", "https://")):
            _LOGGER.warning("Zusätzlicher MCP-Server '%s' ist ungültig und wird ignoriert", name)
            continue
        seen.add(name)
        min_level = str(raw.get("min_level") or "admin")
        servers.append(
            {
                "name": name,
                "url": url,
                "token": normalize_token(raw.get("token")),
                "min_level": min_level if min_level in LEVELS and min_level != "none" else "admin",
            }
        )
    return servers


def servers_for_level(servers: list[dict[str, str]], level: str) -> list[str]:
    """Names of the additional MCP servers this permission level may use."""
    if level not in LEVELS or level == "none":
        return []
    rank = LEVELS.index(level)
    return [s["name"] for s in servers if rank >= LEVELS.index(s["min_level"])]


def write_mcp_config(url: str, extra: list[dict[str, str]] | None = None) -> None:
    servers: dict[str, Any] = {"home-assistant": {"type": "http", "url": url}}
    for server in extra or []:
        entry: dict[str, Any] = {"type": "http", "url": server["url"]}
        if server["token"]:
            entry["headers"] = {"Authorization": f"Bearer {server['token']}"}
        servers[server["name"]] = entry
    config = {"mcpServers": servers}
    MCP_FILE.write_text(json.dumps(config, indent=2), encoding="utf-8")
    MCP_FILE.chmod(0o600)


def gate_settings(options: dict[str, Any]) -> dict[str, Any]:
    """Confirmation and phone-approval settings from the add-on options."""
    scope = str(options.get("approval_scope") or "satellite")
    return {
        "confirm_enabled": bool(options.get("confirm_changes", True)),
        "confirm_tools": [str(p) for p in options.get("confirm_tools") or []] or DEFAULT_CONFIRM_TOOLS,
        "approval_notify": [str(n).strip() for n in options.get("approval_notify") or [] if str(n).strip()],
        "approval_scope": scope if scope in ("satellite", "always", "never") else "satellite",
        "approval_actions": [str(p) for p in options.get("approval_actions") or []] or DEFAULT_APPROVAL_ACTIONS,
        "approval_timeout": int(options.get("approval_timeout") or 60),
    }


def write_hook_settings(hook_timeout: int = 15) -> None:
    """Claude Code settings with the PreToolUse hook that enforces permissions."""
    command = shlex.join([sys.executable, str(HOOK_SCRIPT)])
    settings = {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "mcp__.*",
                    "hooks": [{"type": "command", "command": command, "timeout": hook_timeout}],
                }
            ]
        }
    }
    HOOK_SETTINGS_FILE.write_text(json.dumps(settings, indent=2), encoding="utf-8")


def normalize_token(raw: str | None) -> str:
    """Remove every space and line break: a token copied from a terminal is
    often wrapped across several lines."""
    return "".join((raw or "").split())


class HaMcpServer:
    """Keeps one ha-mcp server running over HTTP on localhost.

    Starting ha-mcp takes about half a minute on small machines; running it
    once instead of per message keeps answers fast.
    """

    def __init__(self) -> None:
        self.path = "/" + secrets.token_urlsafe(18)
        self.url = f"http://127.0.0.1:{HA_MCP_PORT}{self.path}"
        self._proc: asyncio.subprocess.Process | None = None
        self._task: asyncio.Task | None = None
        self._stopping = False

    def start(self) -> None:
        self._task = asyncio.get_running_loop().create_task(self._supervise())

    async def _supervise(self) -> None:
        while not self._stopping:
            env = os.environ.copy()
            env.update(
                HOMEASSISTANT_URL="http://supervisor/core",
                HOMEASSISTANT_TOKEN=os.environ.get("SUPERVISOR_TOKEN", ""),
                MCP_HOST="127.0.0.1",
                MCP_PORT=str(HA_MCP_PORT),
                MCP_SECRET_PATH=self.path,
                HA_MCP_DISABLE_SETTINGS_UI="1",
                HA_MCP_DISABLE_UPDATE_CHECK="1",
                LOG_LEVEL="WARNING",
            )
            try:
                self._proc = await asyncio.create_subprocess_exec(*HA_MCP_CMD, env=env)
            except OSError as err:
                _LOGGER.error("ha-mcp konnte nicht gestartet werden: %s", err)
                await asyncio.sleep(30)
                continue
            _LOGGER.info("ha-mcp gestartet (Port %s)", HA_MCP_PORT)
            code = await self._proc.wait()
            if self._stopping:
                return
            _LOGGER.warning("ha-mcp wurde beendet (exit %s), starte in 5 s neu", code)
            await asyncio.sleep(5)

    async def wait_ready(self, timeout: float = HA_MCP_READY_TIMEOUT) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                _, writer = await asyncio.open_connection("127.0.0.1", HA_MCP_PORT)
            except OSError:
                await asyncio.sleep(1)
                continue
            writer.close()
            return True
        return False

    async def stop(self) -> None:
        self._stopping = True
        if self._proc and self._proc.returncode is None:
            self._proc.terminate()
            try:
                await asyncio.wait_for(self._proc.wait(), 10)
            except asyncio.TimeoutError:
                self._proc.kill()


class SessionStore:
    """Maps Home Assistant conversation ids to Claude Code session ids."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._data: dict[str, dict[str, Any]] = {}
        try:
            self._data = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            self._data = {}
        self._prune()

    def _prune(self) -> None:
        cutoff = time.time() - SESSION_MAX_AGE
        self._data = {
            k: v for k, v in self._data.items() if v.get("updated", 0) >= cutoff
        }

    def get(self, conversation_id: str) -> str | None:
        entry = self._data.get(conversation_id)
        return entry["session_id"] if entry else None

    def set(self, conversation_id: str, session_id: str) -> None:
        self._data[conversation_id] = {"session_id": session_id, "updated": time.time()}
        self._prune()
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data), encoding="utf-8")
        tmp.replace(self._path)

    def drop(self, conversation_id: str) -> None:
        if self._data.pop(conversation_id, None) is not None:
            self._path.write_text(json.dumps(self._data), encoding="utf-8")


# --------------------------------------------------------------------------
# Claude Code
# --------------------------------------------------------------------------


def build_system_prompt(
    language: str,
    user_name: str | None,
    extra: str,
    level: str = "admin",
    exposed_only: bool = False,
    extra_servers: list[str] | None = None,
    confirm_enabled: bool = False,
) -> str:
    lines = [
        "Du bist Claude Assist, der Assistent dieses Home-Assistant-Systems.",
        "Der Nutzer schreibt oder spricht mit dir über das Assist-Fenster von Home Assistant.",
        "Für alles rund um Home Assistant nutzt du die Werkzeuge des MCP-Servers "
        "'home-assistant' (Zustände lesen, Geräte steuern, Automationen, Skripte, "
        "Szenen, Helfer und Dashboards lesen und bearbeiten, Logs prüfen).",
        "",
        "Regeln:",
        f"- Antworte in der Sprache des Nutzers (Sprache der Anfrage: {language}). "
        "Antworte kurz und klar, wie in einem Chat.",
        "- Das Assist-Fenster zeigt einfachen Text. Verwende keine Tabellen, keine "
        "Überschriften und keine Codeblöcke. Kurze Listen mit '-' sind in Ordnung.",
        "- " + describe_level(level, exposed_only),
        "- Bittet der Nutzer um etwas, das seine Berechtigung nicht erlaubt, sag ihm "
        "freundlich, dass er das nicht darf und dass ein Administrator die Berechtigung "
        "in der Integration Claude Assist ändern kann. Versuche nicht, die Grenze zu umgehen.",
        "- Geräte schalten oder einstellen darfst du, soweit erlaubt, direkt, wenn der "
        "Nutzer darum bittet.",
        (
            "- Änderungen an der Konfiguration und an bestehenden Notizen brauchen eine "
            "Bestätigung, die das System technisch prüft. Rufe das Werkzeug mit den fertigen "
            "Angaben auf. Wird es mit 'Bestätigung erforderlich' blockiert, beschreibe kurz, "
            "was du tun willst, und frage. Stimmt der Nutzer in seiner nächsten Nachricht zu, "
            "rufe genau dieses Werkzeug noch einmal auf. Manche Aktionen brauchen zusätzlich "
            "eine Freigabe auf dem Handy des Besitzers; wird sie abgelehnt oder kommt sie "
            "nicht, sag das dem Nutzer."
            if confirm_enabled
            else "- Bevor du Konfiguration änderst, anlegst oder löschst (Automationen, Skripte, "
            "Szenen, Helfer, Dashboards, Entitäten, Geräte, Bereiche, Integrationen, "
            "Add-ons, Backups) oder Home Assistant neu startest: beschreibe kurz und "
            "verständlich, was du tun willst, und frage mit einer Frage am Ende um "
            "Bestätigung. Führe die Änderung erst aus, wenn der Nutzer in seiner nächsten "
            "Nachricht zustimmt."
        ),
        "- Bevor du Automationen, Skripte, Szenen, Helfer oder Dashboards erstellst "
        "oder änderst, lies die Best Practices mit ha_get_skill_guide.",
        "- Sage nach einer Änderung in einem Satz, was du gemacht hast.",
        "- Wenn etwas fehlschlägt, erkläre es in einfachen Worten.",
    ]
    if extra_servers:
        lines.append(
            "- Zusätzlich hast du die Werkzeuge dieser MCP-Server: "
            + ", ".join(f"'{n}'" for n in extra_servers)
            + ". Nutze sie, wenn die Anfrage dazu passt."
        )
    if user_name:
        lines.append(f"- Der Nutzer heißt {user_name}.")
    if extra.strip():
        lines += ["", "Zusätzliche Anweisungen des Besitzers:", extra.strip()]
    return "\n".join(lines)


def _parse_result(stdout: str) -> dict[str, Any] | None:
    """Return the JSON result object printed by ``claude -p --output-format json``."""
    text = stdout.strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except ValueError:
        data = None
        for line in reversed(text.splitlines()):
            line = line.strip()
            if line.startswith("{"):
                try:
                    data = json.loads(line)
                    break
                except ValueError:
                    continue
    if isinstance(data, list):  # stream of messages: take the result one
        data = next((m for m in reversed(data) if m.get("type") == "result"), None)
    return data if isinstance(data, dict) else None


_AUTH_PATTERN = re.compile(
    r"invalid api key|oauth|not logged in|/login|authenticat|401|unauthorized",
    re.IGNORECASE,
)
_NO_SESSION_PATTERN = re.compile(r"no conversation found|session.*not found", re.IGNORECASE)


class ClaudeRunner:
    def __init__(self, options: dict[str, Any], ha_mcp: "HaMcpServer | None" = None) -> None:
        self._options = options
        self._extra_servers = extra_mcp_servers(options)
        self.gate = gate_settings(options)
        self._ha_mcp = ha_mcp
        self._semaphore = asyncio.Semaphore(MAX_PARALLEL_RUNS)

    @property
    def timeout(self) -> int:
        return int(self._options.get("timeout") or 240)

    def _env(self) -> dict[str, str]:
        env = os.environ.copy()
        env["HOME"] = str(HOME)
        token = normalize_token(self._options.get("claude_code_oauth_token"))
        if token:
            env["CLAUDE_CODE_OAUTH_TOKEN"] = token
        # Never let a stray API key switch billing away from the subscription.
        env.pop("ANTHROPIC_API_KEY", None)
        return env

    def extra_server_names(self, level: str) -> list[str]:
        return servers_for_level(self._extra_servers, level)

    def _args(self, system_prompt: str, session_id: str | None, level: str) -> list[str]:
        permitted = self.extra_server_names(level)
        blocked = [f"mcp__{s['name']}" for s in self._extra_servers if s["name"] not in permitted]
        args = [
            *CLAUDE_CMD,
            "-p",
            "--output-format",
            "json",
            "--mcp-config",
            str(MCP_FILE),
            "--strict-mcp-config",
            "--settings",
            str(HOOK_SETTINGS_FILE),
            "--allowedTools",
            ",".join(
                (allowed_tools(level) or ["mcp__home-assistant__ha_get_skill_guide"])
                + [f"mcp__{name}" for name in permitted]
            ),
            "--disallowedTools",
            ",".join(DISALLOWED_TOOLS + hidden_tools(level) + blocked),
            "--append-system-prompt",
            system_prompt,
        ]
        model = (self._options.get("model") or "").strip()
        if model:
            args += ["--model", model]
        if session_id:
            args += ["--resume", session_id]
        return args

    async def _exec(self, args: list[str], text: str, policy_file: Path) -> tuple[int, str, str]:
        env = self._env()
        env["CLAUDE_ASSIST_POLICY"] = str(policy_file)
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(WORKSPACE),
            env=env,
            start_new_session=True,
        )
        try:
            out, err = await asyncio.wait_for(
                proc.communicate(text.encode("utf-8")), timeout=self.timeout
            )
        except asyncio.TimeoutError:
            try:
                if hasattr(os, "killpg"):
                    os.killpg(proc.pid, signal.SIGKILL)
                else:
                    proc.kill()
            except ProcessLookupError:
                pass
            await proc.wait()
            raise ClaudeError(
                f"Claude hat nicht innerhalb von {self.timeout} Sekunden geantwortet. "
                "Versuche es noch einmal oder erhöhe das Zeitlimit in der Add-on-Konfiguration."
            ) from None
        return proc.returncode or 0, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")

    async def run(
        self,
        text: str,
        session_id: str | None,
        system_prompt: str,
        level: str = "admin",
        exposed: list[str] | None = None,
        conversation_id: str = "",
        satellite: str | None = None,
    ) -> tuple[str, str | None]:
        """Run one turn. Returns (answer, new_session_id)."""
        POLICY_DIR.mkdir(parents=True, exist_ok=True)
        policy_file = POLICY_DIR / f"{uuid.uuid4().hex}.json"
        gate = self.gate
        pending_file = pending_path(PENDING_DIR, conversation_id or uuid.uuid4().hex)
        # Tools Claude asked about in the previous turn are allowed now, if (and
        # only if) the user agrees in this message. Anything else cancels them.
        waiting = take_pending(pending_file)
        allowed = waiting if waiting and is_affirmative(text) else []
        if waiting:
            _LOGGER.info(
                "Bestätigung %s für: %s", "erteilt" if allowed else "nicht erteilt", ", ".join(waiting)
            )
        notify = gate["approval_notify"]
        approval_required = bool(notify) and (
            gate["approval_scope"] == "always"
            or (gate["approval_scope"] == "satellite" and satellite is not None)
        )
        policy_file.write_text(
            json.dumps(
                {
                    "level": level,
                    "exposed_entities": exposed,
                    "extra_servers": self.extra_server_names(level),
                    "confirm": {
                        "enabled": gate["confirm_enabled"],
                        "patterns": gate["confirm_tools"],
                        "allowed": allowed,
                        "pending_file": str(pending_file),
                    },
                    "approval": {
                        "required": approval_required,
                        "patterns": gate["approval_actions"],
                        "notify": notify,
                        "timeout": gate["approval_timeout"],
                        "source": f"Sprachsatellit '{satellite}'" if satellite else "Claude Assist",
                    },
                }
            ),
            encoding="utf-8",
        )
        try:
            return await self._run(text, session_id, system_prompt, level, policy_file)
        finally:
            policy_file.unlink(missing_ok=True)

    async def _run(
        self, text: str, session_id: str | None, system_prompt: str, level: str, policy_file: Path
    ) -> tuple[str, str | None]:
        async with self._semaphore:
            if self._ha_mcp is not None and not await self._ha_mcp.wait_ready():
                raise ClaudeError(
                    "Die Home-Assistant-Werkzeuge von Claude starten nicht. Details stehen im Log des Add-ons."
                )
            started = time.monotonic()
            code, out, err = await self._exec(
                self._args(system_prompt, session_id, level), text, policy_file
            )
            result = _parse_result(out)

            if session_id and (result is None or result.get("is_error")) and _NO_SESSION_PATTERN.search(
                out + err
            ):
                _LOGGER.info("Claude-Sitzung %s nicht mehr vorhanden, starte neu", session_id)
                code, out, err = await self._exec(
                    self._args(system_prompt, None, level), text, policy_file
                )
                result = _parse_result(out)

            _LOGGER.info(
                "Claude-Lauf beendet in %.1f s (exit %s, Berechtigung %s)",
                time.monotonic() - started,
                code,
                level,
            )

        if result is None:
            combined = (out + "\n" + err).strip()
            _LOGGER.error("Unerwartete Ausgabe von Claude Code (exit %s): %s", code, combined[-2000:])
            if _AUTH_PATTERN.search(combined):
                raise ClaudeError(
                    AUTH_MESSAGE
                )
            raise ClaudeError("Claude Code ist mit einem Fehler beendet worden. Details stehen im Log des Add-ons.")

        answer = str(result.get("result") or "").strip()
        new_session = result.get("session_id")
        if result.get("is_error"):
            _LOGGER.error("Claude meldet einen Fehler: %s", json.dumps(result)[-2000:])
            if _AUTH_PATTERN.search(answer):
                raise ClaudeError(
                    AUTH_MESSAGE
                )
            if result.get("subtype") == "error_max_turns":
                answer = answer or "Die Aufgabe war zu umfangreich und wurde abgebrochen. Teile sie bitte in kleinere Schritte."
            elif not answer:
                raise ClaudeError("Claude konnte die Anfrage nicht abschließen. Details stehen im Log des Add-ons.")
        if not answer:
            answer = "Erledigt."
        return answer, new_session


# --------------------------------------------------------------------------
# HTTP API
# --------------------------------------------------------------------------


@web.middleware
async def auth_middleware(request: web.Request, handler):
    expected = request.app["api_key"]
    header = request.headers.get("Authorization", "")
    supplied = header[7:] if header.startswith("Bearer ") else ""
    if not secrets.compare_digest(supplied, expected):
        return web.json_response({"error": "unauthorized"}, status=401)
    return await handler(request)


async def handle_health(request: web.Request) -> web.Response:
    return web.json_response(
        {
            "status": "ok",
            "version": VERSION,
            "claude_version": request.app["claude_version"],
            "token_configured": bool(
                normalize_token(request.app["options"].get("claude_code_oauth_token"))
            ),
        }
    )


async def handle_conversation(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except ValueError:
        return web.json_response({"error": "invalid json"}, status=400)

    text = str(body.get("text") or "").strip()
    conversation_id = str(body.get("conversation_id") or "").strip()
    if not text or not conversation_id:
        return web.json_response({"error": "text and conversation_id required"}, status=400)
    if len(text) > MAX_TEXT_LEN:
        return web.json_response({"error": "text too long"}, status=413)

    language = str(body.get("language") or "de")
    satellite = str(body.get("satellite") or "").strip() or None
    user_name = body.get("user_name") or None
    # Integrations before 0.2 send no permission and only allow administrators.
    permission = body.get("permission")
    if not isinstance(permission, dict):
        permission = {"level": "admin"}
    level = normalize_level(permission.get("level"))
    if level == "none":
        return web.json_response({"error": "Kein Zugriff auf Claude Assist."}, status=403)
    exposed = permission.get("exposed_entities")
    if exposed is not None:
        if not isinstance(exposed, list):
            return web.json_response({"error": "invalid exposed_entities"}, status=400)
        exposed = [str(e) for e in exposed]
    extra = "\n".join(
        part
        for part in (
            request.app["options"].get("extra_instructions") or "",
            body.get("extra_system_prompt") or "",
        )
        if part
    )

    sessions: SessionStore = request.app["sessions"]
    locks: dict[str, asyncio.Lock] = request.app["locks"]
    lock = locks.setdefault(conversation_id, asyncio.Lock())

    async with lock:
        runner: ClaudeRunner = request.app["runner"]
        try:
            answer, new_session = await runner.run(
                text,
                sessions.get(conversation_id),
                build_system_prompt(
                    language,
                    user_name,
                    extra,
                    level,
                    exposed is not None,
                    runner.extra_server_names(level),
                    runner.gate["confirm_enabled"],
                ),
                level,
                exposed,
                conversation_id,
                satellite,
            )
        except ClaudeError as err:
            return web.json_response({"error": str(err)}, status=502)
        if new_session:
            sessions.set(conversation_id, new_session)

    return web.json_response({"response": answer, "conversation_id": conversation_id})


async def announce_discovery(app: web.Application) -> None:
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        _LOGGER.info("Kein SUPERVISOR_TOKEN: automatische Erkennung übersprungen")
        return
    payload = {
        "service": SERVICE,
        "config": {"host": socket.gethostname(), "port": PORT, "api_key": app["api_key"]},
    }
    try:
        async with ClientSession(timeout=ClientTimeout(total=15)) as session:
            async with session.post(
                f"{SUPERVISOR_URL}/discovery",
                json=payload,
                headers={"Authorization": f"Bearer {token}"},
            ) as resp:
                if resp.status == 200:
                    _LOGGER.info("Bei Home Assistant zur automatischen Erkennung angemeldet")
                else:
                    _LOGGER.warning(
                        "Automatische Erkennung fehlgeschlagen (%s): %s",
                        resp.status,
                        (await resp.text())[:300],
                    )
    except Exception as err:  # noqa: BLE001 - discovery is best effort
        _LOGGER.warning("Automatische Erkennung fehlgeschlagen: %s", err)


async def claude_version() -> str:
    try:
        proc = await asyncio.create_subprocess_exec(
            *CLAUDE_CMD, "--version", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
        )
        out, _ = await asyncio.wait_for(proc.communicate(), 30)
        return out.decode().strip()
    except Exception:  # noqa: BLE001
        return "unbekannt"


async def on_startup(app: web.Application) -> None:
    app["claude_version"] = await claude_version()
    _LOGGER.info("Claude Assist %s gestartet, Claude Code %s", VERSION, app["claude_version"])
    token = normalize_token(app["options"].get("claude_code_oauth_token"))
    if not token:
        _LOGGER.warning(
            "Kein Claude-Code-Token eingetragen. Führe 'claude setup-token' aus und trage "
            "den Token in der Konfiguration dieses Add-ons ein."
        )
    elif not token.startswith("sk-ant-"):
        _LOGGER.warning(
            "Der eingetragene Token sieht nicht wie ein Token aus 'claude setup-token' aus "
            "(er sollte mit 'sk-ant-' beginnen)."
        )
    else:
        _LOGGER.info("Claude-Code-Token eingetragen (%s Zeichen)", len(token))
    _LOGGER.info(
        "Manuelle Einrichtung der Integration: Host %s, Port %s, Schlüssel %s",
        socket.gethostname(),
        PORT,
        app["api_key"],
    )
    app["ha_mcp"].start()
    asyncio.get_running_loop().create_task(announce_discovery(app))


async def on_cleanup(app: web.Application) -> None:
    await app["ha_mcp"].stop()


def create_app() -> web.Application:
    for path in (WORKSPACE, HOME):
        path.mkdir(parents=True, exist_ok=True)
    options = load_options()
    gate = gate_settings(options)
    write_hook_settings(gate["approval_timeout"] + 30)
    _LOGGER.info(
        "Bestätigung im Chat: %s; Freigabe per Handy: %s",
        "an" if gate["confirm_enabled"] else "aus",
        (
            f"{gate['approval_scope']} an {', '.join(gate['approval_notify'])}"
            if gate["approval_notify"] and gate["approval_scope"] != "never"
            else "aus"
        ),
    )
    for stale in POLICY_DIR.glob("*.json") if POLICY_DIR.exists() else ():
        stale.unlink(missing_ok=True)
    ha_mcp = HaMcpServer()
    extra = extra_mcp_servers(options)
    write_mcp_config(ha_mcp.url, extra)
    for server in extra:
        _LOGGER.info(
            "Zusätzlicher MCP-Server '%s' (%s) ab Berechtigung '%s'%s",
            server["name"],
            server["url"],
            server["min_level"],
            ", mit Token" if server["token"] else "",
        )

    app = web.Application(middlewares=[auth_middleware], client_max_size=1024 * 1024)
    app["options"] = options
    app["api_key"] = load_or_create_key()
    app["sessions"] = SessionStore(SESSIONS_FILE)
    app["locks"] = {}
    app["ha_mcp"] = ha_mcp
    app["runner"] = ClaudeRunner(options, ha_mcp)
    app["claude_version"] = "unbekannt"
    app.router.add_get("/health", handle_health)
    app.router.add_post("/conversation", handle_conversation)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S"
    )
    web.run_app(create_app(), host="0.0.0.0", port=PORT, print=None)


if __name__ == "__main__":
    main()
