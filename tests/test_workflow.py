import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from os import getenv
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from studio import assistant
from studio.db import Activity, Base, Quote, make_engine, save_quote
from studio.main import create_app
from studio.schemas import QuoteInput, studio_today


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("ADMIN_USERNAME", "studio")
    monkeypatch.setenv("ADMIN_PASSWORD", "test-password")
    monkeypatch.setenv("SESSION_SECRET", "test-secret-" * 4)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    postgres_url = getenv("TEST_DATABASE_URL")
    url = postgres_url or f"sqlite:///{tmp_path / 'test.db'}"
    engine = make_engine(url)
    if postgres_url:
        database = "register_test_" + uuid4().hex
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            connection.exec_driver_sql(f"CREATE DATABASE {database}")
        url = engine.url.set(database=database).render_as_string(hide_password=False)
        test_engine = make_engine(url)
    else:
        test_engine = engine
    try:
        Base.metadata.create_all(test_engine)
        with TestClient(create_app(url)) as client:
            yield client, test_engine
    finally:
        test_engine.dispose()
        if postgres_url:
            with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
                connection.exec_driver_sql(f"DROP DATABASE {database} WITH (FORCE)")
            engine.dispose()


def details(**updates):
    return {
        "requestId": str(uuid4()), "product": "Flyers", "quantity": "200",
        "size": "A5", "sides": "Double-sided", "artwork": "pending", "due": "",
        "name": "Demo Customer", "email": "demo@example.com", **updates,
    }


def sign_in(client):
    return client.post("/api/staff/login", json={"username": "studio", "password": "test-password"})


def test_college_fest_workflow(setup, monkeypatch):
    client, _ = setup
    monkeypatch.setenv("GEMINI_API_KEY", "simulated")

    def generate(**kwargs):
        assert kwargs["model"] == (getenv("GEMINI_MODEL") or assistant.DEFAULT_MODEL)
        assert kwargs["config"].response_mime_type == "application/json"
        request = json.loads(kwargs["contents"])
        assert request["message"] == "I need 200 flyers for a college fest"
        assert set(request) == {"message", "draft", "history"}
        assert "private@example.com" not in kwargs["contents"]
        return SimpleNamespace(text=json.dumps({
            "reply": "What size should the flyers be?",
            "patch": {"product": "Flyers", "quantity": 200, "size": "A4"},
            "evidence": {"product": "flyers", "quantity": "200", "size": "A4"},
        }))

    class FakeGemini:
        def __init__(self, **kwargs):
            assert kwargs["api_key"] == "simulated"

        def __enter__(self):
            return SimpleNamespace(models=SimpleNamespace(generate_content=generate))

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(assistant.genai, "Client", FakeGemini)
    chat = client.post("/api/chat", json={
        "message": "I need 200 flyers for a college fest",
        "history": [{"role": "user", "text": "My email is private@example.com"}],
    })
    assert chat.json()["mode"] == "gemini"
    assert chat.json()["patch"] == {"product": "Flyers", "quantity": 200}

    quote = details(**chat.json()["patch"])
    first = client.post("/api/quotes", json=quote)
    retry = client.post("/api/quotes", json=quote)
    assert (first.status_code, retry.status_code) == (201, 200)
    assert first.json() == retry.json()
    assert client.post("/api/quotes", json=dict(quote, size="A4")).status_code == 409

    quote_id = quote["requestId"]
    assert client.get("/api/staff/quotes").status_code == 401
    assert client.post("/api/staff/status", json={"id": quote_id, "status": "reviewing"}).status_code == 401
    assert client.post("/api/staff/login", json={"username": "studio", "password": "wrong"}).status_code == 401
    login = sign_in(client)
    assert login.status_code == 200
    assert "HttpOnly" in login.headers["set-cookie"]
    assert "Max-Age=28800" in login.headers["set-cookie"]

    inbox = client.get("/api/staff/quotes").json()
    assert len(inbox["quotes"]) == len(inbox["events"]) == 1
    entry = inbox["quotes"][0]
    assert entry["reference"] == first.json()["reference"]
    assert entry["flags"] == ["Artwork pending"]
    assert entry["status"] == "new"
    assert (entry["size"], entry["sides"], entry["artwork"]) == ("A5", "Double-sided", "pending")
    for _ in range(2):
        assert client.post("/api/staff/status", json={"id": quote_id, "status": "reviewing"}).status_code == 200
    inbox = client.get("/api/staff/quotes").json()
    assert inbox["counts"]["reviewing"] == 1
    assert inbox["events"][0]["message"] == "Status changed to Reviewing"
    assert len(inbox["events"]) == 2
    assert client.post("/api/staff/logout", json={}).status_code == 200
    assert client.get("/api/staff/quotes").status_code == 401


@pytest.mark.parametrize("invalid", [
    {"quantity": -1}, {"quantity": True}, {"quantity": "2.5"}, {"email": "bad"},
    {"product": "Unknown"}, {"artwork": "unknown"}, {"name": " "},
    {"due": "2026-02-30"}, {"due": (studio_today() - timedelta(days=1)).isoformat()},
])
def test_invalid_quote(setup, invalid):
    client, engine = setup
    assert client.post("/api/quotes", json=details(**invalid)).status_code == 422
    with Session(engine) as db:
        assert db.scalar(select(Quote)) is None
        assert db.scalar(select(Activity)) is None


def test_automation_and_gemini_failure(setup, monkeypatch):
    client, _ = setup
    assert client.post("/api/chat", json={"message": "Artwork?"}).json()["reason"] == "Gemini key missing"
    monkeypatch.setenv("GEMINI_API_KEY", "simulated")

    def unavailable(*args, **kwargs):
        raise httpx.ReadTimeout("simulated failure")

    monkeypatch.setattr(assistant, "ask_gemini", unavailable)
    reply = client.post("/api/chat", json={"message": "Artwork?"}).json()
    assert (reply["mode"], reply["reason"], reply["patch"]) == ("guided", "Gemini request failed", {})
    assert "CMYK" in reply["reply"]
    request = details(artwork="needed", size="", sides="", due=studio_today().isoformat())
    assert client.post("/api/quotes", json=request).status_code == 201
    sign_in(client)
    assert client.get("/api/staff/quotes").json()["quotes"][0]["flags"] == [
        "Design help", "Specs to confirm", "Urgent · deadline within 2 days"
    ]


def test_concurrent_retry(setup):
    _, engine = setup
    data = QuoteInput.model_validate(details())

    def submit(_):
        with Session(engine) as db:
            return save_quote(db, data)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(submit, range(4)))
    assert len({reference for reference, _ in results}) == 1
    assert sum(created for _, created in results) == 1
    with Session(engine) as db:
        assert len(db.scalars(select(Activity)).all()) == 1


def test_expired_session(setup, monkeypatch):
    client, _ = setup
    assert sign_in(client).status_code == 200
    monkeypatch.setattr("studio.main.SESSION_SECONDS", -1)
    assert client.get("/api/staff/quotes").status_code == 401
