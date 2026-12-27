import logging
import uuid
import json
import asyncio
import secrets
from datetime import datetime
from typing import Dict, List, Optional
import shutil
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Request, Header
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from pydantic import BaseModel, Field, field_validator

from db.database import get_db
from db.models import Run, Event
from agent.safety import parse_repo_url
from api.auth import require_api_key
from api.ws import manager
from config import settings
from ml.issue_classifier import IssueClassifier

public = APIRouter()
router = APIRouter(dependencies=[Depends(require_api_key)])
_classifier = IssueClassifier()

# --- CSRF protection ---------------------------------------------------------
# One server-generated token per process. Clients fetch it via GET /api/csrf-token
# and must send it back as the X-CSRF-Token header on state-changing requests.
_csrf_token: Optional[str] = None


def _ensure_csrf_token() -> str:
    global _csrf_token
    if _csrf_token is None:
        _csrf_token = secrets.token_urlsafe(32)
    return _csrf_token


async def require_csrf(
    request: Request,
    x_csrf_token: Optional[str] = Header(default=None),
):
    """Require a valid CSRF token on state-changing methods when API auth is off.

    When API_KEY is set, the API key itself authenticates the caller, so CSRF
    is not needed. When API_KEY is unset (localhost dev), CSRF protects against
    cross-site forged requests from a victim's browser.
    """
    if settings.api_key:
        return  # API key already authenticates; skip CSRF
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    expected = _ensure_csrf_token()
    if not x_csrf_token or not _constant_time_compare(x_csrf_token, expected):
        raise HTTPException(status_code=403, detail="Missing or invalid CSRF token")


def _constant_time_compare(a: str, b: str) -> bool:
    if len(a) != len(b):
        return False
    result = 0
    for x, y in zip(a, b):
        result |= ord(x) ^ ord(y)
    return result == 0


# Apply CSRF to all state-changing routes on the authenticated router.
router.dependencies.append(Depends(require_csrf))


class StartRunRequest(BaseModel):
    repo_url: str
    issue_number: int = Field(gt=0, lt=10_000_000)

    @field_validator("repo_url")
    @classmethod
    def _valid_repo(cls, v: str) -> str:
        owner, repo = parse_repo_url(v)  # raises ValueError -> HTTP 422
        return f"https://github.com/{owner}/{repo}"


class ClassifyRequest(BaseModel):
    title: str = Field(max_length=500)
    body: str = Field(default="", max_length=20000)


class SteerRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class RunResponse(BaseModel):
    id: str
    repo_url: str
    issue_number: int
    issue_title: str
    status: str
    branch_name: str
    pr_url: Optional[str]
    total_tokens: int
    total_cost: float
    iterations: int
    created_at: datetime

    class Config:
        from_attributes = True


class EventResponse(BaseModel):
    id: int
    seq: int
    node: str
    kind: str
    text: str
    term_lines: List
    tests: Optional[List]
    named_tests: Optional[List]
    hunk: Optional[Dict]
    is_gate: bool
    iteration: int
    tokens: int
    cost: float

    class Config:
        from_attributes = True


@public.get("/health")
async def health():
    return {
        "status": "ok",
        "classifier_loaded": _classifier.is_loaded(),
        "classifier_classes": _classifier.classes(),
    }


@public.get("/budget")
async def get_budget():
    """Return the run budget limits so the frontend can render accurate progress bars."""
    return {
        "max_tokens_per_run": settings.max_tokens_per_run,
        "max_cost_per_run": settings.max_cost_per_run,
        "max_iterations": settings.max_iterations,
        "max_run_seconds": settings.max_run_seconds,
        "max_diff_lines": settings.max_diff_lines,
        "max_concurrent_runs": settings.max_concurrent_runs,
        "gate_timeout_seconds": settings.gate_timeout_seconds,
    }


@public.get("/csrf-token")
async def get_csrf_token():
    """Return a CSRF token for clients to include on state-changing requests."""
    return {"csrf_token": _ensure_csrf_token()}


@router.post("/ml/classify")
async def classify_issue(body: ClassifyRequest):
    label, confidence = _classifier.predict(f"{body.title} {body.body}")
    return {"label": label, "confidence": round(confidence, 4)}


@router.post("/ml/train")
async def retrain_classifier():
    from ml.training.train_classifier import train
    metrics = train(eval=True)
    _classifier.reload()
    return metrics


@router.post("/runs", response_model=RunResponse)
async def start_run(
    body: StartRunRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    # Atomically lock running runs to prevent a TOCTOU race where two
    # requests both pass the concurrency check before either inserts.
    result = await db.execute(
        select(Run).where(Run.status == "running").with_for_update()
    )
    active = result.scalars().all()
    if len(active) >= settings.max_concurrent_runs:
        raise HTTPException(status_code=429, detail=f"{settings.max_concurrent_runs} runs are already in progress. Wait for one to finish or cancel it.")
    run_id = str(uuid.uuid4())
    run = Run(
        id=run_id,
        repo_url=body.repo_url,
        issue_number=body.issue_number,
        status="running",
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)

    background_tasks.add_task(_run_agent, run_id, body.repo_url, body.issue_number)
    return run


@router.get("/runs", response_model=List[RunResponse])
async def list_runs(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Run).order_by(Run.created_at.desc()).limit(50))
    return result.scalars().all()


@router.get("/runs/{run_id}", response_model=RunResponse)
async def get_run(run_id: str, db: AsyncSession = Depends(get_db)):
    run = await db.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


@router.get("/runs/{run_id}/events", response_model=List[EventResponse])
async def get_events(run_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Event).where(Event.run_id == run_id).order_by(Event.seq)
    )
    events = result.scalars().all()
    return [
        EventResponse(
            id=e.id,
            seq=e.seq,
            node=e.node,
            kind=e.kind,
            text=e.text,
            term_lines=e.term_lines,
            tests=e.tests,
            named_tests=e.named_tests,
            hunk=e.hunk,
            is_gate=e.is_gate,
            iteration=e.iteration,
            tokens=e.tokens,
            cost=e.cost,
        )
        for e in events
    ]


@router.post("/runs/{run_id}/approve")
async def approve_run(run_id: str, db: AsyncSession = Depends(get_db)):
    run = await db.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    manager.approve(run_id)
    return {"ok": True}


@router.post("/runs/{run_id}/steer")
async def steer_run(run_id: str, body: SteerRequest, db: AsyncSession = Depends(get_db)):
    run = await db.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    manager.steer(run_id, body.text)
    return {"ok": True}


@router.delete("/runs/{run_id}")
async def stop_run(run_id: str, db: AsyncSession = Depends(get_db)):
    run = await db.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    manager.cancel_run(run_id)
    if run.status == "running":
        run.status = "cancelled"
    await db.commit()
    return {"ok": True}


async def _run_agent(run_id: str, repo_url: str, issue_number: int):
    from agent.orchestrator import AgentOrchestrator
    from agent.state import AgentState
    from db.database import AsyncSessionLocal

    state = AgentState(
        run_id=run_id,
        repo_url=repo_url,
        issue_number=issue_number,
    )

    async def emit(event_dict: dict):
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(Event).where(Event.run_id == run_id).order_by(Event.seq.desc()).limit(1)
            )
            last = result.scalar_one_or_none()
            seq = (last.seq + 1) if last else 0

            ev = Event(
                run_id=run_id,
                seq=seq,
                node=event_dict["node"],
                kind=event_dict["kind"],
                text=event_dict["text"],
                term_lines_json=json.dumps(event_dict.get("term_lines", [])),
                tests_json=json.dumps(event_dict["tests"]) if event_dict.get("tests") is not None else None,
                named_tests_json=json.dumps(event_dict["named_tests"]) if event_dict.get("named_tests") is not None else None,
                hunk_json=json.dumps(event_dict["hunk"]) if event_dict.get("hunk") else None,
                is_gate=event_dict.get("gate", False),
                iteration=event_dict.get("iteration", 0),
                tokens=event_dict.get("tokens", 0),
                cost=event_dict.get("cost", 0.0),
            )
            db.add(ev)

            run = await db.get(Run, run_id)
            if run:
                run.total_tokens = state.total_tokens
                run.total_cost = state.total_cost
                run.iterations = state.iteration
                if event_dict.get("issue_title"):
                    run.issue_title = event_dict["issue_title"]
                if event_dict.get("branch_name"):
                    run.branch_name = event_dict["branch_name"]
                if event_dict.get("pr_url"):
                    run.pr_url = event_dict["pr_url"]
                    run.status = "done"

            await db.commit()

        payload = {
            **event_dict,
            "seq": seq,
            "is_gate": event_dict.get("gate", False),
            "total_tokens": state.total_tokens,
            "total_cost": state.total_cost,
            "total_iterations": state.iteration,
        }
        await manager.broadcast(run_id, payload)

    gate_event = manager.get_gate_event(run_id)
    cancel_token = manager.get_cancel_token(run_id)
    pause_event = manager.get_pause_event(run_id)
    steer_queue = manager.get_steer_queue(run_id)

    orch = AgentOrchestrator(state, emit, gate_event, cancel_token, pause_event, steer_queue)
    try:
        await orch.run()
    except asyncio.CancelledError:
        pass
    except Exception as exc:
        logging.exception("run %s crashed", run_id)
        state.failed = True
        await emit({
            "node": state.current_node or "analyze",
            "kind": "bad",
            "text": f"Agent stopped unexpectedly: {exc.__class__.__name__}. See server logs.",
            "term_lines": [["r", exc.__class__.__name__]],
        })
    finally:
        if state.cancelled:
            final_status = "cancelled"
        elif state.needs_human:
            final_status = "needs_human"
        elif state.failed:
            final_status = "failed"
        elif state.pr_url or state.current_node == "publish":
            final_status = "done"
        else:
            final_status = "failed"
        # Without a token the commit exists only in this clone, so keep it.
        keep = final_status == "done" and not settings.github_token
        if keep:
            logging.warning("run %s: commit kept in %s", run_id, state.repo_path)
        if state.repo_path and not keep:
            shutil.rmtree(state.repo_path, ignore_errors=True)
        async with AsyncSessionLocal() as db:
            run = await db.get(Run, run_id)
            if run and run.status not in ("done", "cancelled"):
                run.status = final_status
            await db.commit()
        await manager.broadcast(run_id, {"type": "done", "status": final_status, "reason": state.failure_reason})
        manager.cleanup(run_id)
