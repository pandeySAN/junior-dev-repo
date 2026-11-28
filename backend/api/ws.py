import asyncio
from collections import defaultdict
from typing import Dict, List
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from api.auth import ws_authorized

router = APIRouter()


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
            ev = asyncio.Event()
            ev.set()
            self._pause_events[run_id] = ev
        return self._pause_events[run_id]

    def get_steer_queue(self, run_id: str) -> asyncio.Queue:
        if run_id not in self._steer_queues:
            self._steer_queues[run_id] = asyncio.Queue()
        return self._steer_queues[run_id]

    async def connect(self, run_id: str, ws: WebSocket):
        await ws.accept()
        self._connections[run_id].append(ws)

    def disconnect(self, run_id: str, ws: WebSocket):
        try:
            self._connections[run_id].remove(ws)
        except ValueError:
            pass

    async def broadcast(self, run_id: str, data: dict):
        dead = []
        for ws in self._connections.get(run_id, []):
            try:
                await ws.send_json(data)
            except Exception:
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
        text = (text or "").strip()[:1000]
        if text:
            self.get_steer_queue(run_id).put_nowait(text)

    def cleanup(self, run_id: str):
        """Drop per-run state once a run is finished (prevents a slow memory leak)."""
        for table in (self._gate_events, self._cancel_tokens, self._pause_events, self._steer_queues):
            table.pop(run_id, None)


manager = ConnectionManager()


@router.websocket("/ws/{run_id}")
async def websocket_endpoint(run_id: str, ws: WebSocket):
    if not ws_authorized(ws):
        await ws.close(code=4401)
        return
    await manager.connect(run_id, ws)
    try:
        while True:
            data = await ws.receive_json()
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
    except WebSocketDisconnect:
        manager.disconnect(run_id, ws)
