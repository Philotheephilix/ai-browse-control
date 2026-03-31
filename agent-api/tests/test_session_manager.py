import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.session_manager import BrowserSessionManager


class FakeSession:
    def __init__(self, name: str):
        self.name = name
        self.closed = False

    async def close(self) -> None:
        self.closed = True


def test_manager_reuses_session_until_closed() -> None:
    created_sessions: list[FakeSession] = []

    async def scenario() -> None:
        manager = BrowserSessionManager(
            session_factory=lambda: _build_session(created_sessions),
        )

        first = await manager.create_session()
        second = await manager.create_session()

        assert first is second
        assert len(created_sessions) == 1
        assert await manager.has_session() is True

        await manager.close_session()

        assert first.closed is True
        assert await manager.has_session() is False

        third = await manager.create_session()

        assert third is not first
        assert len(created_sessions) == 2

    asyncio.run(scenario())


def test_get_session_requires_existing_session() -> None:
    async def scenario() -> None:
        manager = BrowserSessionManager(
            session_factory=lambda: FakeSession("unused"),
        )

        try:
            await manager.get_session()
        except RuntimeError as exc:
            assert str(exc) == "Browser session has not been created."
        else:
            raise AssertionError("Expected get_session() to require a session")

    asyncio.run(scenario())


def _build_session(created_sessions: list[FakeSession]) -> FakeSession:
    session = FakeSession(f"session-{len(created_sessions) + 1}")
    created_sessions.append(session)
    return session
