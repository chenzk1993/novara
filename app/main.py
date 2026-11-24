from __future__ import annotations

import logging
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse

from app.config import Settings
from app.dialogue.engine import DialogueEngine, SessionNotFound
from app.llm import LLMClient
from app.nlu import NLU
from app.schemas import ChatRequest, ChatResponse, Session
from app.storage import SQLiteSessionStore

WEB_INDEX = Path(__file__).resolve().parent.parent / "web" / "index.html"


def build_engine(settings: Settings) -> DialogueEngine:
    store = SQLiteSessionStore(settings.db_path)
    return DialogueEngine(store=store, nlu=NLU(LLMClient(settings)))


def create_app(engine: DialogueEngine, settings: Settings) -> FastAPI:
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    app = FastAPI(title="Oks Aircon Service", version="1.0.0")

    def require_token(authorization: str | None = Header(default=None)) -> None:
        if not settings.api_token:
            return
        if authorization != f"Bearer {settings.api_token}":
            raise HTTPException(status_code=401, detail="unauthorized")

    @app.exception_handler(SessionNotFound)
    async def session_not_found_handler(request, exc):
        return JSONResponse(status_code=404, content={"detail": "session not found"})

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request, exc):
        return JSONResponse(
            status_code=400, content={"detail": jsonable_encoder(exc.errors())}
        )

    @app.post(
        "/api/v1/chat",
        response_model=ChatResponse,
        dependencies=[Depends(require_token)],
    )
    def chat(request: ChatRequest) -> ChatResponse:
        return engine.chat(request)

    @app.get(
        "/api/v1/sessions/{session_id}",
        response_model=Session,
        dependencies=[Depends(require_token)],
    )
    def get_session(session_id: str) -> Session:
        session = engine.store.get(session_id)
        if session is None:
            raise SessionNotFound(session_id)
        return session

    @app.delete(
        "/api/v1/sessions/{session_id}",
        status_code=204,
        response_model=None,
        dependencies=[Depends(require_token)],
    )
    def delete_session(session_id: str) -> None:
        if not engine.store.delete(session_id):
            raise SessionNotFound(session_id)

    @app.get("/healthz")
    def healthz():
        db_ok = engine.store.health()
        return JSONResponse(
            status_code=200 if db_ok else 503,
            content={
                "status": "ok" if db_ok else "error",
                "db": "ok" if db_ok else "error",
                "llm_configured": bool(settings.llm_api_key),
            },
        )

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(WEB_INDEX)

    return app


_settings = Settings.from_env()
app = create_app(build_engine(_settings), _settings)
