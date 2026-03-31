#!/usr/bin/env python3
"""Expose Chrome's loopback-only CDP endpoint to the Docker network."""

from __future__ import annotations

import argparse
import asyncio
import json
from typing import Dict, Tuple


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--listen-host", default="0.0.0.0")
    parser.add_argument("--listen-port", type=int, default=9222)
    parser.add_argument("--target-host", default="127.0.0.1")
    parser.add_argument("--target-port", type=int, default=9223)
    return parser.parse_args()


def parse_http_headers(header_bytes: bytes) -> Tuple[str, str, str, Dict[str, str], bytes]:
    head, _, rest = header_bytes.partition(b"\r\n")
    method, path, version = head.decode("latin1").split(" ", 2)
    headers: Dict[str, str] = {}
    for line in rest.split(b"\r\n"):
        if not line:
            continue
        name, value = line.decode("latin1").split(":", 1)
        headers[name.strip().lower()] = value.strip()
    return method, path, version, headers, head


def build_request(method: str, path: str, version: str, headers: Dict[str, str], host: str) -> bytes:
    rewritten = dict(headers)
    rewritten["host"] = host
    lines = [f"{method} {path} {version}"]
    for name, value in rewritten.items():
        header_name = "-".join(part.capitalize() for part in name.split("-"))
        lines.append(f"{header_name}: {value}")
    return ("\r\n".join(lines) + "\r\n\r\n").encode("latin1")


def build_response(version: str, status: str, headers: Dict[str, str], body: bytes) -> bytes:
    rewritten = dict(headers)
    rewritten["content-length"] = str(len(body))
    rewritten.pop("transfer-encoding", None)
    lines = [f"{version} {status}"]
    for name, value in rewritten.items():
        header_name = "-".join(part.capitalize() for part in name.split("-"))
        lines.append(f"{header_name}: {value}")
    return ("\r\n".join(lines) + "\r\n\r\n").encode("latin1") + body


async def copy_stream(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while chunk := await reader.read(65536):
            writer.write(chunk)
            await writer.drain()
    finally:
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass


async def read_response(reader: asyncio.StreamReader) -> Tuple[str, str, Dict[str, str], bytes]:
    response_head = await reader.readuntil(b"\r\n\r\n")
    status_line, _, remainder = response_head.partition(b"\r\n")
    version, status_code, reason = status_line.decode("latin1").split(" ", 2)
    headers: Dict[str, str] = {}
    for line in remainder.split(b"\r\n"):
        if not line:
            continue
        name, value = line.decode("latin1").split(":", 1)
        headers[name.strip().lower()] = value.strip()

    length = int(headers.get("content-length", "0"))
    body = await reader.readexactly(length) if length else b""
    return version, f"{status_code} {reason}", headers, body


async def handle_client(
    client_reader: asyncio.StreamReader,
    client_writer: asyncio.StreamWriter,
    target_host: str,
    target_port: int,
) -> None:
    try:
        request_head = await client_reader.readuntil(b"\r\n\r\n")
        method, path, version, headers, _ = parse_http_headers(request_head)
        request_host = headers.get("host", "localhost:9222")

        upstream_reader, upstream_writer = await asyncio.open_connection(target_host, target_port)
        upstream_writer.write(build_request(method, path, version, headers, f"localhost:{target_port}"))

        content_length = int(headers.get("content-length", "0"))
        if content_length:
            upstream_writer.write(await client_reader.readexactly(content_length))
        await upstream_writer.drain()

        if path == "/json/version":
            upstream_version, upstream_status, upstream_headers, upstream_body = await read_response(upstream_reader)
            payload = json.loads(upstream_body.decode("utf-8"))
            ws_url = payload["webSocketDebuggerUrl"]
            ws_url = ws_url.replace(f"127.0.0.1:{target_port}", request_host)
            ws_url = ws_url.replace(f"localhost:{target_port}", request_host)
            payload["webSocketDebuggerUrl"] = ws_url
            body = (json.dumps(payload, indent=3) + "\n").encode("utf-8")
            client_writer.write(build_response(upstream_version, upstream_status, upstream_headers, body))
            await client_writer.drain()
            upstream_writer.close()
            await upstream_writer.wait_closed()
            client_writer.close()
            await client_writer.wait_closed()
            return

        await asyncio.gather(
            copy_stream(client_reader, upstream_writer),
            copy_stream(upstream_reader, client_writer),
        )
    except (asyncio.IncompleteReadError, ConnectionError, OSError, json.JSONDecodeError):
        try:
            client_writer.close()
            await client_writer.wait_closed()
        except Exception:
            pass


async def main() -> None:
    args = parse_args()
    server = await asyncio.start_server(
        lambda r, w: handle_client(r, w, args.target_host, args.target_port),
        args.listen_host,
        args.listen_port,
    )
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
