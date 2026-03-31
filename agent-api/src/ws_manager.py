"""WebSocket connection manager."""

from __future__ import annotations

import logging

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class WSManager:
    """Tracks connected WebSocket clients and broadcasts messages."""

    def __init__(self) -> None:
        self._clients: list[WebSocket] = []

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.append(ws)
        logger.info("Client connected (%d total)", len(self._clients))

    def disconnect(self, ws: WebSocket) -> None:
        try:
            self._clients.remove(ws)
        except ValueError:
            pass
        logger.info("Client disconnected (%d total)", len(self._clients))

    async def broadcast(self, message: dict) -> None:
        """Send a JSON message to every connected client."""
        dead: list[WebSocket] = []
        for ws in self._clients:
            try:
                await ws.send_json(message)
            except Exception:
                logger.warning("Failed to send to client, marking for removal")
                dead.append(ws)
        for ws in dead:
            self._clients.remove(ws)
