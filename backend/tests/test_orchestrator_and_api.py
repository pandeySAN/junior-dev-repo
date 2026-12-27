import asyncio

import httpx
import pytest

import agent.orchestrator as orch
from agent.state import AgentState
from config import settings


def make(events):
    async def emit(e):
        events.append(e)
    state = AgentState(run_id="r", repo_url="https://github.com/a/b", issue_number=1)
    gate = asyncio.Event()
    gate.set()
    return state, emit, gate, asyncio.Event()


def stub(name, result=True, ran=None):
    class Node:
        def __init__(self, state, emit):
            self.state = state
        async def run(self):
            if ran is not None:
                ran.append(name)
            self.state.current_node = name.lower()
            return result
    Node.__name__ = name
    return Node


async def test_failing_tests_never_reach_publish(monkeypatch):
    ran = []
    for n, r in [("Analyze", True), ("Localize", True), ("Plan", True), ("Code", True),
                 ("Verify", False), ("Debug", True), ("Review", True), ("Publish", True)]:
        monkeypatch.setattr(orch, f"{n}Node", stub(n, r, ran))
    monkeypatch.setattr(settings, "max_iterations", 3)
    events = []
    state, emit, gate, cancel = make(events)
    await orch.AgentOrchestrator(state, emit, gate, cancel).run()
    assert "Publish" not in ran and "Review" not in ran
    assert ran.count("Verify") == 3 and ran.count("Debug") == 2
    assert state.failed and state.needs_human
    assert events[-1]["kind"] == "bad" and "without opening a PR" in events[-1]["text"]


async def test_happy_path_publishes(monkeypatch):
    ran = []
    for n in ["Analyze", "Localize", "Plan", "Code", "Verify", "Debug", "Review", "Publish"]:
        monkeypatch.setattr(orch, f"{n}Node", stub(n, True, ran))
    state, emit, gate, cancel = make([])
    await orch.AgentOrchestrator(state, emit, gate, cancel).run()
    assert ran[-2:] == ["Review", "Publish"] and not state.failed


async def test_token_budget_stops_the_run(monkeypatch):
    ran = []
    class Spender(stub("Analyze", True, ran)):
        async def run(self):
            self.state.total_tokens += 10**6
            return True
    monkeypatch.setattr(orch, "AnalyzeNode", Spender)
    for n in ["Localize", "Plan"]:
        monkeypatch.setattr(orch, f"{n}Node", stub(n, True, ran))
    state, emit, gate, cancel = make([])
    await orch.AgentOrchestrator(state, emit, gate, cancel).run()
    assert ran == [] and state.needs_human and "token budget" in state.failure_reason


async def test_unapproved_plan_times_out(monkeypatch):
    for n in ["Analyze", "Localize", "Plan"]:
        monkeypatch.setattr(orch, f"{n}Node", stub(n, True, []))
    monkeypatch.setattr(settings, "gate_timeout_seconds", 0.05)
    state, emit, _, cancel = make([])
    await orch.AgentOrchestrator(state, emit, asyncio.Event(), cancel).run()
    assert state.needs_human and "not approved" in state.failure_reason


@pytest.fixture
async def client():
    from main import app
    from db.database import init_db
    await init_db()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_api_rejects_hostile_input(client):
    token = (await client.get("/api/csrf-token")).json()["csrf_token"]
    client.headers["X-CSRF-Token"] = token
    r = await client.post("/api/runs", json={"repo_url": "https://github.com/a/b; rm -rf ~", "issue_number": 1})
    assert r.status_code == 422
    r = await client.post("/api/runs", json={"repo_url": "https://github.com/a/b", "issue_number": -3})
    assert r.status_code == 422
    assert (await client.get("/api/health")).status_code == 200


async def test_api_key_is_enforced_when_set(client, monkeypatch):
    monkeypatch.setattr(settings, "api_key", "s3cret")
    assert (await client.get("/api/runs")).status_code == 401
    assert (await client.get("/api/runs", headers={"X-API-Key": "wrong"})).status_code == 401
    assert (await client.get("/api/runs", headers={"X-API-Key": "s3cret"})).status_code == 200
    assert (await client.get("/api/runs", headers={"Authorization": "Bearer s3cret"})).status_code == 200
    assert (await client.get("/api/health")).status_code == 200  # health stays open
