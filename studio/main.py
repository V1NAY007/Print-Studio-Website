"""FastAPI routes and staff authentication."""

from hmac import compare_digest, digest
from os import getenv
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from itsdangerous import BadSignature, TimestampSigner
from sqlalchemy import text
from sqlalchemy.orm import Session

from studio.assistant import chat_reply
from studio.db import change_status, inbox_data, make_engine, save_quote
from studio.schemas import ChatInput, LoginInput, QuoteInput, StatusInput

ROOT = Path(__file__).resolve().parent.parent
COOKIE = "register_staff"
SESSION_SECONDS = 8 * 60 * 60


def create_app(database_url: str | None = None) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    engine = make_engine(database_url)
    templates = Jinja2Templates(directory=ROOT / "templates")
    app.mount("/assets", StaticFiles(directory=ROOT / "assets"), name="assets")

    def database():
        with Session(engine) as db:
            yield db

    # Use a concrete dependency annotation for the routes defined inside this factory.
    DB = Annotated[Session, Depends(database)]

    @app.middleware("http")
    async def protect_requests(request: Request, call_next):
        path = request.url.path
        if path.startswith("/api/") and request.method == "POST":
            content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
            if content_type != "application/json":
                return JSONResponse({"error": "Send a JSON request."}, status_code=415)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        if path.startswith("/api/") or path == "/staff":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException):
        return JSONResponse({"error": error.detail}, status_code=error.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError):
        field = error.errors()[0]["loc"][-1]
        label = field if isinstance(field, str) and field in {
            "product", "quantity", "size", "due", "sides", "artwork", "name", "email",
            "notes", "username", "password", "status", "message",
        } else "request"
        label = {"due": "needed-by date", "sides": "print sides"}.get(label, label)
        return JSONResponse({"error": f"Check the {label} and try again."}, status_code=422)

    @app.get("/")
    def home(request: Request):
        mode = "Gemini configured · Send a message to begin" if getenv("GEMINI_API_KEY") else "Guided mode · Gemini key missing"
        return templates.TemplateResponse(request=request, name="index.html", context={"mode": mode})

    @app.get("/staff")
    def staff_page(request: Request):
        return templates.TemplateResponse(request=request, name="staff.html")

    @app.get("/healthz")
    def health(db: DB):
        db.execute(text("SELECT 1 FROM quotes LIMIT 1"))
        return {"status": "ok"}

    @app.post("/api/chat")
    def chat(data: ChatInput):
        return chat_reply(data)

    @app.post("/api/quotes", status_code=201)
    def submit(data: QuoteInput, response: Response, db: DB):
        try:
            reference, created = save_quote(db, data)
        except ValueError as error:
            code = 409 if str(error).startswith("This request") else 422
            raise HTTPException(code, str(error)) from None
        if not created:
            response.status_code = 200
        return {"reference": reference}

    def staff_config():
        username, password, secret = (getenv(key, "") for key in ("ADMIN_USERNAME", "ADMIN_PASSWORD", "SESSION_SECRET"))
        if not username or not password or len(secret) < 32:
            raise HTTPException(503, "Staff sign-in is unavailable. Check the server configuration.")
        credential = digest(secret.encode(), (username + "\0" + password).encode(), "sha256")
        return username, password, TimestampSigner(secret, salt="register-staff"), credential.hex().encode()

    def require_staff(request: Request):
        _, _, signer, credential = staff_config()
        cookie = request.cookies.get(COOKIE, "")
        try:
            signed = signer.unsign(cookie, max_age=SESSION_SECONDS)
        except BadSignature:
            raise HTTPException(401, "Sign in to open the staff inbox.") from None
        if not compare_digest(signed, credential):
            raise HTTPException(401, "Sign in to open the staff inbox.")

    def secure_cookie(request: Request) -> bool:
        return getenv("RENDER") == "true" or request.url.scheme == "https"

    @app.post("/api/staff/login")
    def login(data: LoginInput, request: Request, response: Response):
        username, password, signer, credential = staff_config()
        user_matches = compare_digest(data.username.encode(), username.encode())
        password_matches = compare_digest(data.password.encode(), password.encode())
        if not (user_matches and password_matches):
            raise HTTPException(401, "Incorrect staff username or password.")
        response.set_cookie(COOKIE, signer.sign(credential).decode(), max_age=SESSION_SECONDS,
                            httponly=True, secure=secure_cookie(request), samesite="strict", path="/api/staff")
        return {"ok": True}

    @app.post("/api/staff/logout", dependencies=[Depends(require_staff)])
    def logout(request: Request, response: Response):
        response.delete_cookie(COOKIE, httponly=True, secure=secure_cookie(request),
                               samesite="strict", path="/api/staff")
        return {"ok": True}

    @app.get("/api/staff/quotes", dependencies=[Depends(require_staff)])
    def staff_quotes(db: DB):
        return inbox_data(db)

    @app.post("/api/staff/status", dependencies=[Depends(require_staff)])
    def staff_status(data: StatusInput, db: DB):
        if not change_status(db, str(data.id), data.status):
            raise HTTPException(404, "Quote not found.")
        return {"ok": True}

    return app


app = create_app()
