import io
import json
import struct
import wave
import zipfile

from fastapi.testclient import TestClient

from .conftest import HEADERS

RECORD = {"word": "شلونك", "meaning": "كيف حالك", "category": "Expression"}


def chat(client, content, engine="auto"):
    session = client.post("/api/chat/sessions").json()["id"]
    response = client.post(f"/api/chat/sessions/{session}/messages", json={"content": content, "engine": engine})
    assert response.status_code == 200, response.text
    return session, response.json()[1]


def total(client):
    return client.get("/api/records").json()["total"]


def test_everything_requires_sign_in(client):
    from app.main import app

    anonymous = TestClient(app, headers=HEADERS)
    for path in ("/api/records", "/api/audio", "/api/transcriptions", "/api/records/export", "/api/dashboard",
                 "/api/audio/x/file", "/api/chat/sessions", "/api/settings"):
        assert anonymous.get(path).status_code == 401, path
    assert anonymous.post("/api/records", json=RECORD).status_code == 401
    assert client.post("/api/auth/setup", json={"username": "other", "password": "x" * 12}).status_code == 409


def test_state_changes_need_the_csrf_header(client):
    response = client.post("/api/records", json=RECORD, headers={"x-requested-with": ""})
    assert response.status_code == 403


def test_viewer_is_read_only(client):
    from app.db import new_session
    from app.models import User
    from sqlalchemy import select

    with new_session() as db:
        db.scalar(select(User)).role = "viewer"
        db.commit()
    assert client.get("/api/records").status_code == 200
    assert client.post("/api/records", json=RECORD).status_code == 403
    assert client.post("/api/chat/sessions").status_code == 403


def test_record_crud_search_and_duplicates(client):
    created = client.post("/api/records", json=RECORD)
    assert created.status_code == 201
    record_id = created.json()["id"]
    assert client.post("/api/records", json=RECORD).status_code == 409
    assert client.get("/api/records", params={"q": "شلون", "category": "Expression"}).json()["total"] == 1
    assert client.get("/api/records", params={"q": "%"}).json()["total"] == 0  # wildcard is literal
    assert client.put(f"/api/records/{record_id}", json={**RECORD, "meaning": "كيفك"}).json()["meaning"] == "كيفك"
    provenance = client.get(f"/api/records/{record_id}").json()["provenance"]
    assert provenance[-1]["previous"]["meaning"] == "كيف حالك"
    assert client.post("/api/records", json={"word": "  "}).status_code == 422
    assert client.delete(f"/api/records/{record_id}").status_code == 204
    assert total(client) == 0


def test_import_and_export(client):
    data = "word,meaning,category\nزين,جيد,Adjective\nزين,جيد,Adjective\n,فارغ,\n=HYPERLINK,خطر,\n"
    result = client.post("/api/records/import", files={"file": ("a.csv", data.encode())}).json()
    assert (result["added"], result["duplicates_skipped"], result["error_count"]) == (2, 1, 1)
    assert "'=HYPERLINK" in client.get("/api/records/export", params={"format": "csv"}).text
    lines = client.get("/api/records/export", params={"format": "jsonl"}).text.strip().splitlines()
    assert len(lines) == 2 and json.loads(lines[0])["word"]
    assert client.post("/api/records/import", files={"file": ("a.exe", b"x")}).status_code == 415


def test_chatbot_plain_text_needs_approval(client):
    _, reply = chat(client, "شلونك معناها كيف حالك، باچر معناها غداً، هواية معناها كثير.")
    assert [(r["data"]["word"], r["data"]["meaning"]) for r in reply["records"]] == [
        ("شلونك", "كيف حالك"), ("باچر", "غداً"), ("هواية", "كثير")]
    assert all(r["data"]["category"] is None for r in reply["records"])  # not invented
    assert total(client) == 0  # nothing enters the dataset without approval
    ids = [r["id"] for r in reply["records"]]
    assert len(client.post("/api/chat/pending/approve", json={"ids": ids}).json()["saved"]) == 3
    assert total(client) == 3
    record = client.get("/api/records").json()["items"][0]
    provenance = client.get(f"/api/records/{record['id']}").json()["provenance"]
    assert "معناها" in provenance[0]["submitted_input"]
    _, again = chat(client, "باچر = غداً")
    assert again["records"][0]["status"] == "duplicate"
    skipped = client.post("/api/chat/pending/approve", json={"ids": [again["records"][0]["id"]]}).json()
    assert skipped["saved"] == [] and total(client) == 3


def test_chatbot_table_context_and_errors(client):
    _, table = chat(client, "| Word | Meaning | Category |\n|---|---|---|\n| شكو | ماذا يوجد | Expression |\n| زين | جيد | Adjective |")
    assert [r["data"]["category"] for r in table["records"]] == ["Expression", "Adjective"]
    _, context = chat(client, "The Iraqi word باچر is commonly used to refer to tomorrow.")
    record = context["records"][0]["data"]
    assert (record["word"], record["meaning"], record["category"]) == ("باچر", "tomorrow", None)
    _, broken = chat(client, '[{"word": "زين"')
    assert broken["records"] == [] and "Invalid JSON" in broken["meta"]["errors"][0]
    _, forced = chat(client, "شلونك = كيف حالك", engine="llm")
    assert forced["records"] == [] and "API key" in forced["meta"]["errors"][0]


def test_chatbot_edit_reject_and_file(client):
    session = client.post("/api/chat/sessions").json()["id"]
    files = {"file": ("w.jsonl", '{"word":"هسه","meaning":""}\n{"word":"ماكو","meaning":"لا يوجد"}\n'.encode())}
    reply = client.post(f"/api/chat/sessions/{session}/files", files=files).json()[1]
    first, second = reply["records"]
    assert first["status"] == "needs_review"
    edited = client.put(f"/api/chat/pending/{first['id']}", json={"word": "هسه", "meaning": "الآن"}).json()
    assert edited["status"] == "valid"
    bad = client.put(f"/api/chat/pending/{first['id']}", json={"word": ""}).json()
    assert bad["status"] == "invalid"
    client.post("/api/chat/pending/reject", json={"ids": [second["id"]]})
    result = client.post("/api/chat/pending/approve", json={"ids": [first["id"], second["id"]]}).json()
    assert result["saved"] == [] and total(client) == 0
    assert len(client.get(f"/api/chat/sessions/{session}").json()) == 2
    assert client.delete(f"/api/chat/sessions/{session}").status_code == 204


def test_audio_and_transcription(client):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setparams((1, 2, 8000, 0, "NONE", ""))
        out.writeframes(struct.pack("<h", 0) * 16000)
    assert client.post("/api/audio", files={"file": ("x.wav", b"not audio at all....")}).status_code == 415
    audio = client.post("/api/audio", files={"file": ("clip.wav", buffer.getvalue())}).json()
    assert audio["duration_seconds"] == 2.0 and audio["transcriptions"] == []
    stream = client.get(f"/api/audio/{audio['id']}/file", headers={"range": "bytes=0-3"})
    assert stream.status_code == 206 and stream.content == b"RIFF"
    made = client.post(f"/api/audio/{audio['id']}/transcription", json={"text": "هلا بيكم"}).json()
    updated = client.patch(f"/api/transcriptions/{made['id']}", json={"status": "verified"}).json()
    assert updated["status"] == "verified" and updated["text"] == "هلا بيكم"
    assert client.get("/api/transcriptions", params={"q": "بيكم"}).json()["total"] == 1
    assert "هلا" in client.get("/api/transcriptions/export", params={"format": "txt"}).text


def test_model_preparation_splits_without_leakage(client):
    rows = [{"word": f"كلمة{'ا' * i}", "meaning": f"معنى {j}"} for i in range(1, 21) for j in (1, 2)]
    rows.append({"word": "ناقص", "meaning": ""})
    client.post("/api/records/import", files={"file": ("r.json", json.dumps(rows).encode())})
    body = {"ratios": [0.7, 0.15, 0.15], "format": "jsonl"}
    report = client.post("/api/prep/preview", json=body).json()["report"]
    assert (report["total_records"], report["accepted_records"], report["rejected_records"]) == (41, 40, 1)
    archive = zipfile.ZipFile(io.BytesIO(client.post("/api/prep/export", json=body).content))
    words = {name: {json.loads(line)["word"] for line in archive.read(f"{name}.jsonl").decode().splitlines()}
             for name in ("train", "validation", "test")}
    assert not (words["train"] & words["test"]) and not (words["train"] & words["validation"])
    assert sum(len(w) for w in words.values()) == 20
    assert "No model has been trained" in archive.read("report.json").decode()
    assert client.post("/api/prep/preview", json={"ratios": [0.5, 0.1, 0.1]}).status_code == 422


def test_dashboard_quality_and_search(client):
    client.post("/api/records", json=RECORD)
    client.post("/api/records", json={"word": "هسه"})
    dashboard = client.get("/api/dashboard").json()
    assert dashboard["totals"]["records"] == 2 and dashboard["totals"]["categories"] == 1
    assert client.get("/api/quality").json()["statuses"]["needs_review"] == 1
    assert client.post("/api/quality/reports").status_code == 201
    result = client.get("/api/explore/search", params={"q": "كيف"}).json()
    assert result["mode"] == "keyword" and result["results"][0]["word"] == "شلونك"


def test_semantic_search_path_with_faiss(client):
    import numpy as np

    from app.services import search

    def toy(texts):  # two-dimensional "embedding": greeting vs. time
        vectors = np.array([[1.0, 0.1] if "كيف" in t else [0.1, 1.0] for t in texts], dtype="float32")
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)

    search.set_encoder(toy)
    client.post("/api/records", json=RECORD)
    client.post("/api/records", json={"word": "هسه", "meaning": "الآن"})
    result = client.get("/api/explore/search", params={"q": "كيف"}).json()
    search.set_encoder(None)
    assert result["mode"] == "semantic" and result["results"][0]["word"] == "شلونك"
