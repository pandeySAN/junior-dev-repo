
import asyncio
import logging
from collections import defaultdict
from typing import Dict, List

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from api.auth import ws_authorized

router = APIRouter()
log = logging.getLogger("jda.websocket")


class ConnectionManager:
    def __init__(self):
        self._connections: Dict[str, List[WebSocket]] = defaultdict(list)
        self._gate_events: Dict[str, asyncio.Event] = {}
        self._cancel_tokens: Dict[str, asyncio.Event] = {}
        self._pause_events: Dict[str, asyncio.Event] = {}
        self._steer_queues: Dict[str, asyncio.Queue] = {}

    def get_gate_event(self, run_id: str) -> asyncio.Event:
        if run_id not in self._gate_events:
            self._gate_events[run_id] = asyncio.Event()
        return self._gate_events[run_id]

    def get_cancel_token(self, run_id: str) -> asyncio.Event:
        if run_id not in self._cancel_tokens:
            self._cancel_tokens[run_id] = asyncio.Event()
        return self._cancel_tokens[run_id]

    def get_pause_event(self, run_id: str) -> asyncio.Event:
        if run_id not in self._pause_events:
            event = asyncio.Event()
            event.set()
            self._pause_events[run_id] = event
        return self._pause_events[run_id]

    def get_steer_queue(self, run_id: str) -> asyncio.Queue:
        if run_id not in self._steer_queues:
            self._steer_queues[run_id] = asyncio.Queue()
        return self._steer_queues[run_id]

    async def connect(self, run_id: str, ws: WebSocket):
        await ws.accept()

        connections = self._connections[run_id]
        if ws not in connections:
            connections.append(ws)

        log.debug("WebSocket connected for run %s", run_id)

    def disconnect(self, run_id: str, ws: WebSocket):
        connections = self._connections.get(run_id)

        if not connections:
            return

        try:
            connections.remove(ws)
        except ValueError:
            pass

        if not connections:
            self._connections.pop(run_id, None)

        log.debug("WebSocket disconnected for run %s", run_id)

    async def broadcast(self, run_id: str, data: dict):
        # Iterate over a snapshot because connections may disappear
        # while messages are being sent.
        connections = tuple(self._connections.get(run_id, ()))
        dead = []

        for ws in connections:
            try:
                await ws.send_json(data)
            except (WebSocketDisconnect, RuntimeError, OSError):
                dead.append(ws)
            except Exception:
                log.exception(
                    "Unexpected WebSocket broadcast error for run %s",
                    run_id,
                )
                dead.append(ws)

        for ws in dead:
            self.disconnect(run_id, ws)

    def cancel_run(self, run_id: str):
        self.get_cancel_token(run_id).set()
        self.get_pause_event(run_id).set()

    def approve(self, run_id: str):
        self.get_gate_event(run_id).set()

    def pause(self, run_id: str):
        self.get_pause_event(run_id).clear()

    def resume(self, run_id: str):
        self.get_pause_event(run_id).set()

    def steer(self, run_id: str, text: str):
        if not isinstance(text, str):
            return

        text = text.strip()[:1000]

        if text:
            self.get_steer_queue(run_id).put_nowait(text)

    def cleanup(self, run_id: str):
        """Remove per-run control state after execution finishes."""
        self._gate_events.pop(run_id, None)
        self._cancel_tokens.pop(run_id, None)
        self._pause_events.pop(run_id, None)
        self._steer_queues.pop(run_id, None)


manager = ConnectionManager()


@router.websocket("/ws/{run_id}")
async def websocket_endpoint(run_id: str, ws: WebSocket):
    # Authenticate before accepting the connection.
    try:
        if not ws_authorized(ws):
            await ws.close(code=4401, reason="Unauthorized")
            return
    except Exception:
        log.exception("WebSocket authentication failed for run %s", run_id)
        await ws.close(code=1011, reason="Authentication error")
        return

    try:
        await manager.connect(run_id, ws)

        while True:
            try:
                data = await ws.receive_json()
            except ValueError:
                await ws.close(code=1003, reason="Invalid JSON message")
                break

            if not isinstance(data, dict):
                continue

            msg_type = data.get("type")

            if msg_type == "approve":
                manager.approve(run_id)

            elif msg_type == "steer":
                manager.steer(run_id, data.get("text", ""))

            elif msg_type == "pause":
                manager.pause(run_id)

            elif msg_type == "resume":
                manager.resume(run_id)

            elif msg_type == "cancel":
                manager.cancel_run(run_id)

            else:
                log.debug(
                    "Ignoring unknown WebSocket message type for run %s",
                    run_id,
                )

    except WebSocketDisconnect:
        log.debug("Client closed WebSocket for run %s", run_id)

    except asyncio.CancelledError:
        raise

    except Exception:
        log.exception("WebSocket handler failed for run %s", run_id)

        try:
            await ws.close(code=1011, reason="WebSocket handler error")
        except Exception:
            pass

    finally:
        manager.disconnect(run_id, ws)
