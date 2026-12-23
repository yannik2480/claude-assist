"""Client for the Claude Assist add-on."""

from __future__ import annotations

from typing import Any

import aiohttp

from .const import REQUEST_TIMEOUT


class ClaudeAssistError(Exception):
    """Error talking to the add-on, with a user-facing message."""


class CannotConnect(ClaudeAssistError):
    """The add-on is not reachable."""


class InvalidAuth(ClaudeAssistError):
    """The API key was rejected."""


class ClaudeAssistClient:
    """Small HTTP client for the add-on."""

    def __init__(
        self, session: aiohttp.ClientSession, host: str, port: int, api_key: str
    ) -> None:
        self._session = session
        self._base = f"http://{host}:{port}"
        self._headers = {"Authorization": f"Bearer {api_key}"}

    async def health(self) -> dict[str, Any]:
        """Check that the add-on is reachable and the key is valid."""
        try:
            async with self._session.get(
                f"{self._base}/health",
                headers=self._headers,
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                if resp.status == 401:
                    raise InvalidAuth("Der Schlüssel wurde abgelehnt.")
                resp.raise_for_status()
                return await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise CannotConnect(str(err)) from err

    async def converse(self, payload: dict[str, Any]) -> str:
        """Send one message and return Claude's answer."""
        try:
            async with self._session.post(
                f"{self._base}/conversation",
                json=payload,
                headers=self._headers,
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
            ) as resp:
                if resp.status == 401:
                    raise InvalidAuth(
                        "Claude Assist hat den Schlüssel abgelehnt. "
                        "Trage ihn in der Integration unter „Neu konfigurieren“ neu ein."
                    )
                try:
                    data = await resp.json()
                except (aiohttp.ContentTypeError, ValueError):
                    data = {}
                if resp.status != 200:
                    raise ClaudeAssistError(
                        data.get("error")
                        or f"Claude Assist hat mit Fehler {resp.status} geantwortet."
                    )
                return str(data.get("response") or "")
        except TimeoutError as err:
            raise ClaudeAssistError(
                "Claude Assist hat zu lange für eine Antwort gebraucht."
            ) from err
        except aiohttp.ClientError as err:
            raise CannotConnect(
                "Das Add-on 'Claude Assist' ist nicht erreichbar. Läuft es?"
            ) from err
