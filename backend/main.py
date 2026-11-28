import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import update

from api.routes import public as public_router
from api.routes import router as api_router
from api.ws import router as ws_router
from config import settings
from db.database import AsyncSessionLocal, init_db
from db.models import Run

log = logging.getLogger("jda")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    # Runs that were in flight when the server stopped can never finish.
    async with AsyncSessionLocal() as db:
        await db.execute(update(Run).where(Run.status == "running").values(status="interrupted"))
        await db.commit()
    if not settings.api_key:
        log.warning("API_KEY is not set: the API is open. Fine on localhost, unsafe anywhere else.")
    yield


app = FastAPI(title="Junior Dev Agent", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type", "X-API-Key", "Authorization"],
)

app.include_router(public_router, prefix="/api")
app.include_router(api_router, prefix="/api")
app.include_router(ws_router)

frontend_dir = Path(__file__).parent.parent / "frontend"
app.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="frontend")
