"""Skeleton contract: /api/health + demo session (SRS §9, NFR-01)."""

from __future__ import annotations


def test_health_ok_with_mock_llm(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["llm_provider"] == "mock"
    assert body["database"] == "ok"
    assert body["demo_users"] == 2


def test_demo_users_listed(client):
    response = client.get("/api/session/demo-users")
    assert response.status_code == 200
    emails = [u["email"] for u in response.json()]
    assert emails == ["demo1@careerpilot.local", "demo2@careerpilot.local"]


def test_me_requires_sign_in(client):
    assert client.get("/api/session/me").status_code == 401


def test_sign_in_demo1_then_me(client):
    response = client.post("/api/session", json={"email": "Demo1@CareerPilot.Local"})
    assert response.status_code == 200
    assert response.json()["user"]["email"] == "demo1@careerpilot.local"
    assert response.json()["confirmed"] is False

    me = client.get("/api/session/me")
    assert me.status_code == 200
    assert me.json()["user"]["display_name"] == "Demo Candidate 1"


def test_sign_in_unknown_email_forbidden(client):
    response = client.post("/api/session", json={"email": "stranger@example.com"})
    assert response.status_code == 403


def test_second_demo_user_is_a_different_identity(client):
    client.post("/api/session", json={"email": "demo1@careerpilot.local"})
    first = client.get("/api/session/me").json()["user"]
    client.post("/api/session", json={"email": "demo2@careerpilot.local"})
    second = client.get("/api/session/me").json()["user"]
    assert first["id"] != second["id"]


def test_logout_invalidates_session(client):
    client.post("/api/session", json={"email": "demo1@careerpilot.local"})
    assert client.get("/api/session/me").status_code == 200
    assert client.post("/api/session/logout").status_code == 200
    assert client.get("/api/session/me").status_code == 401
