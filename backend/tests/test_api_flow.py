"""End-to-end test of the HTTP API. Needs Postgres with pgvector (docker compose up -d db).
The LLM is replaced by a fake so no API key is needed."""
import time
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text

SAMPLE = Path(__file__).parent.parent / "eval" / "sample_docs" / "northwind_handbook.txt"


def _db_available() -> bool:
    try:
        from app.db import engine

        with engine.connect() as conn:
            conn.execute(text("select 1"))
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _db_available(), reason="Postgres is not reachable (docker compose up -d db)")


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c


def signup(client) -> dict:
    email = f"{uuid.uuid4().hex[:10]}@example.com"
    res = client.post("/auth/register", json={"email": email, "password": "correct-horse"})
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def upload_and_wait(client, headers, path: Path = SAMPLE) -> dict:
    with path.open("rb") as fh:
        res = client.post("/documents", headers=headers, files={"file": (path.name, fh, "text/plain")})
    assert res.status_code == 201, res.text
    doc_id = res.json()["id"]
    for _ in range(50):
        doc = client.get(f"/documents/{doc_id}", headers=headers).json()
        if doc["status"] in ("ready", "failed"):
            return doc
        time.sleep(0.2)
    raise AssertionError("document never finished processing")


def parse_sse(body: str) -> list[tuple[str, object]]:
    import json

    events = []
    for block in body.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.split("\n") if ": " in line)
        events.append((lines["event"], json.loads(lines["data"])))
    return events


@pytest.fixture
def fake_llm(monkeypatch):
    def fake(question, hits, history):
        yield "Refunds are paid "
        yield "within 5 business days [1]."

    monkeypatch.setattr("app.routers.chat.stream_answer", fake)


def test_requires_login(client):
    assert client.get("/documents").status_code == 401
    assert client.post("/chat/stream", json={"question": "hi"}).status_code == 401


@pytest.mark.parametrize("origin", ["http://localhost:5173", "http://127.0.0.1:5173"])
def test_cors_preflight_allows_local_frontend_origins(client, origin):
    response = client.options(
        "/auth/register",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


def test_wrong_password_is_rejected(client):
    email = f"{uuid.uuid4().hex[:10]}@example.com"
    client.post("/auth/register", json={"email": email, "password": "correct-horse"})
    assert client.post("/auth/login", json={"email": email, "password": "wrong-password"}).status_code == 401
    assert client.post("/auth/login", json={"email": email, "password": "correct-horse"}).status_code == 200


def test_upload_ingest_and_ask(client, fake_llm):
    headers = signup(client)
    doc = upload_and_wait(client, headers)
    assert doc["status"] == "ready" and doc["num_chunks"] >= 1

    res = client.post("/chat/stream", headers=headers, json={"question": "How soon are refunds paid?"})
    assert res.status_code == 200
    events = parse_sse(res.text)
    names = [name for name, _ in events]
    assert names[0] == "meta" and names[1] == "sources" and names[-1] == "done"

    sources = dict(events)["sources"]
    assert sources and sources[0]["filename"] == "northwind_handbook.txt"
    assert any("5 business days" in s["snippet"] for s in sources)
    answer = "".join(data["text"] for name, data in events if name == "token")
    assert "[1]" in answer

    conversation_id = dict(events)["meta"]["conversation_id"]
    messages = client.get(f"/chat/conversations/{conversation_id}/messages", headers=headers).json()
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[1]["sources"] == sources


def test_users_cannot_see_each_others_documents(client, fake_llm):
    owner, intruder = signup(client), signup(client)
    doc = upload_and_wait(client, owner)

    assert client.get("/documents", headers=intruder).json() == []
    assert client.get(f"/documents/{doc['id']}", headers=intruder).status_code == 404
    assert client.delete(f"/documents/{doc['id']}", headers=intruder).status_code == 404

    res = client.post("/chat/stream", headers=intruder, json={"question": "How soon are refunds paid?"})
    events = parse_sse(res.text)
    assert dict(events)["sources"] == []  # nothing leaks across accounts


def test_delete_removes_document_and_chunks(client):
    headers = signup(client)
    doc = upload_and_wait(client, headers)
    assert client.delete(f"/documents/{doc['id']}", headers=headers).status_code == 204
    assert client.get("/documents", headers=headers).json() == []


def test_rejects_unsupported_and_empty_uploads(client):
    headers = signup(client)
    bad = client.post("/documents", headers=headers, files={"file": ("x.exe", b"binary", "application/octet-stream")})
    assert bad.status_code == 415
    empty = client.post("/documents", headers=headers, files={"file": ("x.txt", b"", "text/plain")})
    assert empty.status_code == 400


def test_failed_ingestion_is_reported(client):
    headers = signup(client)
    res = client.post("/documents", headers=headers, files={"file": ("blank.txt", b"   \n  ", "text/plain")})
    doc_id = res.json()["id"]
    for _ in range(50):
        doc = client.get(f"/documents/{doc_id}", headers=headers).json()
        if doc["status"] != "queued" and doc["status"] != "processing":
            break
        time.sleep(0.2)
    assert doc["status"] == "failed" and "readable text" in doc["error"]
