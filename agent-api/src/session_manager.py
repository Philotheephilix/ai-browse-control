"""Per-client browser session lifecycle management."""

from __future__ import annotations

import logging
import os
from typing import Any

from browser_use import BrowserProfile, BrowserSession

logger = logging.getLogger(__name__)


def _build_session() -> BrowserSession:
    cdp_url = os.environ.get("BROWSER_CDP_URL", "http://localhost:9222")
    return BrowserSession(browser_profile=BrowserProfile(cdp_url=cdp_url))


class BrowserSessionManager:
    """Manages one BrowserSession per client_id."""

    def __init__(self) -> None:
        self._sessions: dict[str, BrowserSession] = {}

    async def create_session(self, client_id: str) -> BrowserSession:
        if client_id in self._sessions:
            return self._sessions[client_id]
        session = _build_session()
        self._sessions[client_id] = session
        logger.info("Created session for client %s", client_id)
        return session

    async def get_session(self, client_id: str) -> BrowserSession:
        session = self._sessions.get(client_id)
        if session is None:
            raise RuntimeError(f"No session for client {client_id}")
        return session

    async def close_session(self, client_id: str) -> bool:
        session = self._sessions.pop(client_id, None)
        if session is None:
            return False
        await session.close()
        logger.info("Closed session for client %s", client_id)
        return True

    async def has_session(self, client_id: str) -> bool:
        return client_id in self._sessions

    async def close_all(self) -> None:
        for cid in list(self._sessions):
            await self.close_session(cid)
