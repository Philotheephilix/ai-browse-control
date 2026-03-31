"""Shared browser session lifecycle management."""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from browser_use import BrowserProfile, BrowserSession


def build_browser_session() -> BrowserSession:
    cdp_url = os.environ.get("BROWSER_CDP_URL", "http://localhost:9222")
    return BrowserSession(browser_profile=BrowserProfile(cdp_url=cdp_url))


class BrowserSessionManager:
    def __init__(
        self,
        session_factory: Callable[[], Any] = build_browser_session,
    ) -> None:
        self._session_factory = session_factory
        self._session: Any | None = None

    async def create_session(self) -> Any:
        if self._session is None:
            self._session = self._session_factory()
        return self._session

    async def get_session(self) -> Any:
        if self._session is None:
            raise RuntimeError("Browser session has not been created.")
        return self._session

    async def close_session(self) -> bool:
        if self._session is None:
            return False

        session = self._session
        self._session = None
        await session.close()
        return True

    async def has_session(self) -> bool:
        return self._session is not None
