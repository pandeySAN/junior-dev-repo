import hmac
from typing import Optional

from fastapi import Header, HTTPException, Query, WebSocket

from config import settings


def _matches(candidate: Optional[str]) -> bool:
    if not settings.api_key:
        return True  # auth disabled (local development)
    return bool(candidate) and hmac.compare_digest(candidate, settings.api_key)


async def require_api_key(
    x_api_key: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
):
    token = x_api_key
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:]
    if not _matches(token):
        raise HTTPException(status_code=401, detail="Missing or invalid API key")


def ws_authorized(ws: WebSocket) -> bool:
    return _matches(ws.query_params.get("key"))
