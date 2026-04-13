"""WebSocket connection manager with per-client routing."""

from __future__ import annotations

import logging

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class WSManager:
    """Tracks WebSocket clients by client_id and routes messages."""

    def __init__(self) -> None:
        self._clients: dict[str, WebSocket] = {}

    async def connect(self, client_id: str, ws: WebSocket) -> None:
        await ws.accept()
        self._clients[client_id] = ws
        logger.info("Client %s connected (%d total)", client_id, len(self._clients))

    def disconnect(self, client_id: str) -> None:
        self._clients.pop(client_id, None)
        logger.info("Client %s disconnected (%d total)", client_id, len(self._clients))

    async def send(self, client_id: str, message: dict) -> None:
        """Send a JSON message to a specific client."""
        ws = self._clients.get(client_id)
        if ws is None:
            return
        try:
            await ws.send_json(message)
        except Exception:
            logger.warning("Failed to send to client %s", client_id)
            self._clients.pop(client_id, None)

    async def broadcast(self, message: dict) -> None:
        """Send a JSON message to every connected client."""
        dead: list[str] = []
        for cid, ws in self._clients.items():
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(cid)
        for cid in dead:
            self._clients.pop(cid, None)
