"""Starts the web application."""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from starlette.routing import Route

from app.api import get_engine, router
from app.config import PROJECT_DIR, settings
from app.genie.routes import router as genie_router
from app.mcp_server import mcp, mcp_app
from app.models import Base
from app.seed import seed
from app.services.errors import ServiceError

STATUS_CODES = {"not_logged_in": 401, "bad_login": 401, "not_found": 404, "email_taken": 409, "too_many_messages": 429}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Runs once at startup: make the tables and load the dataset if they are missing."""
    Base.metadata.create_all(get_engine())
    with Session(get_engine()) as session:
        seed(session, settings.data_dir)
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy Commerce API", lifespan=lifespan)
app.include_router(router)
app.include_router(genie_router)
app.router.routes.append(Route("/mcp", endpoint=mcp_app))  # the SDK's own app answers /mcp


@app.exception_handler(ServiceError)
def show_service_error(_request: Request, error: ServiceError) -> JSONResponse:
    status = STATUS_CODES.get(error.code, 422)
    return JSONResponse({"error": {"code": error.code, "message": error.message}}, status_code=status)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


# The built web page. Last, because it answers every address not matched above.
FRONTEND = PROJECT_DIR / "frontend" / "dist"
if FRONTEND.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND, html=True))
