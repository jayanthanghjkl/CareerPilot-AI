"""Profile slice: FR-01 upload guards, FR-02 unconfirmed extraction,
FR-03 correct/delete/confirm + version bumps, FR-16 delete (SRS §4/§11)."""

from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from app.config import Settings
from app.llm.mock import heuristic_extract_facts
from app.main import create_app
from app.services.profile import ProviderExtractionError, extract_facts_with_retry

RESUME_LINES = [
    "Asha Raman",
    "asha@example.com | +91 90000 00000",
    "Education",
    "B.E. Computer Science, Example Institute (2022-2026), CGPA 8.7",
    "Skills",
    "Python, SQL, React, Git",
    "Projects",
    "Built a library management app with Python and SQLite",
    "Experience",
    "Software Intern at ExampleSoft - built REST APIs",
    "Achievements",
    "Won first prize at college hackathon 2025",
]


def make_pdf(lines: list[str]) -> bytes:
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    y = 800
    for line in lines:
        pdf.drawString(72, y, line)
        y -= 18
    pdf.save()
    return buffer.getvalue()


def sign_in(client, email="demo1@careerpilot.local"):
    response = client.post("/api/session", json={"email": email})
    assert response.status_code == 200
    return response.json()


def upload(client, data: bytes, *, consent="true", filename="resume.pdf"):
    return client.post(
        "/api/profile/upload",
        data={"consent": consent},
        files={"file": (filename, data, "application/pdf")},
    )


def payload_from(profile: dict, *, confirmed=True, edits=None, deleted=(), extra=()):
    edits = edits or {}
    facts = []
    for fact in profile["facts"]:
        if fact["id"] in deleted:
            continue
        facts.append(
            {
                "id": fact["id"],
                "fact_type": fact["fact_type"],
                "content": edits.get(fact["id"], fact["content"]),
                "confirmed": fact["confirmed"],
            }
        )
    facts.extend(extra)
    return {"facts": facts, "deleted_fact_ids": list(deleted), "confirmed": confirmed}


# --- mock extractor (unit) ---


def test_heuristic_extraction_sections_and_individual_skills():
    text = "\n".join(RESUME_LINES)
    facts = heuristic_extract_facts(text)
    by_type: dict[str, list[str]] = {}
    for fact in facts:
        by_type.setdefault(fact.fact_type, []).append(fact.content)

    assert by_type["education"] == ["B.E. Computer Science, Example Institute (2022-2026), CGPA 8.7"]
    assert by_type["skill"] == ["Python", "SQL", "React", "Git"]  # split individually
    assert by_type["project"] == ["Built a library management app with Python and SQLite"]
    assert by_type["experience"] == ["Software Intern at ExampleSoft - built REST APIs"]
    assert by_type["achievement"] == ["Won first prize at college hackathon 2025"]
    # Header/contact lines before the first heading are not facts.
    assert all("asha@" not in fact.content for fact in facts)
    assert all("Asha Raman" != fact.content for fact in facts)


def test_heuristic_extraction_dedupes_and_fallback_classifies():
    facts = heuristic_extract_facts("Python, SQL\nPython, SQL\nB.Tech, Computer Science, Example University")
    contents = [fact.content for fact in facts]
    assert contents.count("Python") == 1
    assert any(f.fact_type == "education" for f in facts)


def test_extraction_retry_once_then_succeeds_and_then_fails():
    class Flaky:
        name = "flaky"
        calls = 0

        def extract_facts(self, text):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("boom")
            from app.llm.schemas import ExtractedFact, FactExtractionOutput

            return FactExtractionOutput(facts=[ExtractedFact(fact_type="skill", content="Python")])

    flaky = Flaky()
    result = extract_facts_with_retry(flaky, "text")
    assert flaky.calls == 2
    assert result.facts[0].content == "Python"

    class AlwaysDown:
        name = "down"
        calls = 0

        def extract_facts(self, text):
            self.calls += 1
            raise RuntimeError("down")

    down = AlwaysDown()
    with pytest.raises(ProviderExtractionError):
        extract_facts_with_retry(down, "text")
    assert down.calls == 2  # initial try + exactly one retry (NFR-05)


# --- upload guards (FR-01 / AT-01) ---


def test_profile_endpoints_require_auth(client):
    assert client.get("/api/profile").status_code == 401
    assert client.put("/api/profile/confirm", json={"facts": []}).status_code == 401
    assert client.delete("/api/profile").status_code == 401
    response = upload(client, make_pdf(RESUME_LINES))
    assert response.status_code == 401


def test_upload_requires_consent(client):
    sign_in(client)
    assert upload(client, make_pdf(RESUME_LINES), consent="false").status_code == 400
    # missing consent entirely
    response = client.post(
        "/api/profile/upload",
        files={"file": ("resume.pdf", make_pdf(RESUME_LINES), "application/pdf")},
    )
    assert response.status_code == 400
    assert client.get("/api/profile").json()["facts"] == []


def test_upload_rejects_non_pdf_and_scanned_pdf(client):
    sign_in(client)
    assert upload(client, b"this is not a pdf").status_code == 422
    scanned = upload(client, make_pdf([]))
    assert scanned.status_code == 422
    assert "scanned" in scanned.json()["detail"].lower()
    assert client.get("/api/profile").json()["facts"] == []


def test_upload_rejects_oversized_file(tmp_path):
    small = Settings(
        database_url=f"sqlite:///{tmp_path / 'tiny.db'}",
        data_dir=tmp_path / "data",
        max_resume_bytes=64,
    )
    with TestClient(create_app(small)) as tiny_client:
        sign_in(tiny_client)
        assert upload(tiny_client, make_pdf(RESUME_LINES)).status_code == 413


def test_no_facts_pdf_rejected_and_existing_facts_kept(client):
    sign_in(client)
    ok = upload(client, make_pdf(RESUME_LINES))
    assert ok.status_code == 200
    before = client.get("/api/profile").json()["facts"]

    rejected = upload(client, make_pdf(["Just A Name", "someone@example.com"]))
    assert rejected.status_code == 422
    assert client.get("/api/profile").json()["facts"] == before


# --- extraction + confirmation (FR-02 / FR-03 / AT-02) ---


def test_upload_extracts_unconfirmed_facts_and_records_consent(client):
    sign_in(client)
    response = upload(client, make_pdf(RESUME_LINES))
    assert response.status_code == 200
    body = response.json()
    assert body["extracted_count"] == 8
    assert body["confirmed"] is False
    assert body["profile_version"] == 1
    assert body["consent_at"] is not None
    assert all(fact["confirmed"] is False for fact in body["facts"])
    assert {fact["fact_type"] for fact in body["facts"]} == {
        "education", "skill", "project", "experience", "achievement",
    }
    # GET /api/profile reads the same facts back.
    profile = client.get("/api/profile").json()
    assert [f["id"] for f in profile["facts"]] == [f["id"] for f in body["facts"]]


def test_confirm_correct_delete_add(client):
    sign_in(client)
    upload(client, make_pdf(RESUME_LINES))
    profile = client.get("/api/profile").json()
    education_id = next(f["id"] for f in profile["facts"] if f["fact_type"] == "education")
    git_id = next(f["id"] for f in profile["facts"] if f["content"] == "Git")

    payload = payload_from(
        profile,
        edits={education_id: "B.E. Computer Science, Example Institute (2022-2026), CGPA 8.8"},
        deleted=[git_id],
        extra=[{"fact_type": "skill", "content": "Docker", "confirmed": True}],
    )
    # confirm every remaining fact
    for fact in payload["facts"]:
        fact["confirmed"] = True
    response = client.put("/api/profile/confirm", json=payload)
    assert response.status_code == 200
    body = response.json()
    assert body["confirmed"] is True
    assert body["profile_version"] == 1  # first confirmation: no bump (was unconfirmed)
    contents = [f["content"] for f in body["facts"]]
    assert "Docker" in contents
    assert "Git" not in contents
    assert any("CGPA 8.8" in c for c in contents)
    assert all(f["confirmed"] for f in body["facts"])


def test_noop_confirm_after_confirmation_does_not_bump(client):
    sign_in(client)
    upload(client, make_pdf(RESUME_LINES))
    profile = client.get("/api/profile").json()
    payload = payload_from(profile)
    for fact in payload["facts"]:
        fact["confirmed"] = True
    assert client.put("/api/profile/confirm", json=payload).json()["profile_version"] == 1

    again = client.get("/api/profile").json()
    payload2 = payload_from(again)
    for fact in payload2["facts"]:
        fact["confirmed"] = True
    assert client.put("/api/profile/confirm", json=payload2).json()["profile_version"] == 1


def test_change_after_confirmation_bumps_version_each_time(client):
    sign_in(client)
    upload(client, make_pdf(RESUME_LINES))
    profile = client.get("/api/profile").json()
    payload = payload_from(profile)
    for fact in payload["facts"]:
        fact["confirmed"] = True
    client.put("/api/profile/confirm", json=payload)

    # edit after confirmation -> v2
    profile = client.get("/api/profile").json()
    skill_id = next(f["id"] for f in profile["facts"] if f["content"] == "Python")
    payload = payload_from(profile, edits={skill_id: "Python (advanced)"})
    for fact in payload["facts"]:
        fact["confirmed"] = True
    body = client.put("/api/profile/confirm", json=payload).json()
    assert body["profile_version"] == 2
    assert any(f["content"] == "Python (advanced)" for f in body["facts"])

    # delete after confirmation -> v3
    payload = payload_from(body, deleted=[skill_id])
    for fact in payload["facts"]:
        fact["confirmed"] = True
    body = client.put("/api/profile/confirm", json=payload).json()
    assert body["profile_version"] == 3
    assert all(f["content"] != "Python (advanced)" for f in body["facts"])


def test_cannot_confirm_with_unconfirmed_or_no_facts(client):
    sign_in(client)
    upload(client, make_pdf(RESUME_LINES))
    profile = client.get("/api/profile").json()

    partial = payload_from(profile, confirmed=True)  # facts still confirmed=False
    assert client.put("/api/profile/confirm", json=partial).status_code == 422

    all_ids = [f["id"] for f in profile["facts"]]
    empty = {"facts": [], "deleted_fact_ids": all_ids, "confirmed": True}
    assert client.put("/api/profile/confirm", json=empty).status_code == 422
    # failed confirmations changed nothing
    assert len(client.get("/api/profile").json()["facts"]) == len(all_ids)


def test_save_without_confirming_persists_corrections(client):
    sign_in(client)
    upload(client, make_pdf(RESUME_LINES))
    profile = client.get("/api/profile").json()
    first_id = profile["facts"][0]["id"]
    payload = payload_from(profile, confirmed=False, edits={first_id: "Corrected education line"})
    response = client.put("/api/profile/confirm", json=payload)
    assert response.status_code == 200
    body = response.json()
    assert body["confirmed"] is False
    assert any(f["content"] == "Corrected education line" for f in body["facts"])


def test_reupload_after_confirmation_bumps_version_and_resets_facts(client):
    sign_in(client)
    upload(client, make_pdf(RESUME_LINES))
    profile = client.get("/api/profile").json()
    payload = payload_from(profile)
    for fact in payload["facts"]:
        fact["confirmed"] = True
    client.put("/api/profile/confirm", json=payload)

    again = upload(client, make_pdf(RESUME_LINES))
    assert again.status_code == 200
    assert again.json()["profile_version"] == 2
    assert again.json()["confirmed"] is False
    assert all(f["confirmed"] is False for f in again.json()["facts"])


# --- ownership + delete (NFR-01 / FR-16) ---


def test_other_users_facts_are_invisible_and_untouchable(client):
    sign_in(client, "demo1@careerpilot.local")
    upload(client, make_pdf(RESUME_LINES))
    demo1_fact_id = client.get("/api/profile").json()["facts"][0]["id"]

    sign_in(client, "demo2@careerpilot.local")
    assert client.get("/api/profile").json()["facts"] == []
    attack = {
        "facts": [
            {"id": demo1_fact_id, "fact_type": "skill", "content": "Hacked", "confirmed": True}
        ],
        "deleted_fact_ids": [],
        "confirmed": False,
    }
    assert client.put("/api/profile/confirm", json=attack).status_code == 404

    sign_in(client, "demo1@careerpilot.local")
    contents = [f["content"] for f in client.get("/api/profile").json()["facts"]]
    assert "Hacked" not in contents


def test_delete_profile_removes_facts_and_files(client, settings):
    sign_in(client)
    upload(client, make_pdf(RESUME_LINES))
    user_dir = settings.private_dir / "1"
    assert list(user_dir.glob("*"))  # resume stored privately

    response = client.delete("/api/profile")
    assert response.status_code == 200
    assert response.json()["deleted_files"] >= 1
    assert list(user_dir.glob("*")) == []

    profile = client.get("/api/profile").json()
    assert profile["facts"] == []
    assert profile["confirmed"] is False
    assert profile["profile_version"] == 1
