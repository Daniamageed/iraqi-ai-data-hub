import json

import anthropic
import httpx2
import pytest
from sqlalchemy import select

from app.db import new_session
from app.models import CorpusDocument, DatasetRecord, Transcription
from app.services import llm
from app.services.importer import Importer

from .conftest import write_json


def test_importer_merges_links_and_recovers(env):
    write_json(env / "words" / "a.json", [{"المفردة": "زين", "المعنى": "جيد", "الجملة": "شغل زين"}])
    write_json(env / "words" / "b.json", {"moslawi_dialect": [{"word": "زين", "meaning": "جيد"}]})
    (env / "words" / "cut.json").write_text('[{"word": "هسه", "meaning": "الآن"}, {"word": "با', encoding="utf-8")
    (env / "audio").mkdir()
    (env / "audio" / "talk 1.m4a").write_bytes(b"\0\0\0\x18ftypM4A " + b"\0" * 20)
    write_json(env / "audio" / "talk 1.json", {"transcription_segments": ["هلا", "شلونكم"]})
    write_json(env / "audio" / "other.json", {"transcription_segments": ["ماكو"]})
    write_json(env / "news.json", [{"title": "خبر", "text": "نص الخبر", "url": "u"}])
    with new_session() as db:
        Importer(db, env).run()
        records = {r.word: r for r in db.scalars(select(DatasetRecord)).unique()}
        assert set(records) == {"زين", "هسه"} and len(records["زين"].provenance) == 2
        linked = {t.title: t.audio_id for t in db.scalars(select(Transcription))}
        assert linked["talk 1"] and linked["other"] is None
        second = Importer(db, env).run()  # running again adds nothing
        assert not second.summary.get("records_added") and not second.summary.get("transcripts_added")
        assert len(db.scalars(select(CorpusDocument)).all()) == 1


REAL_CLIENT = anthropic.Anthropic


def fake_api(monkeypatch, text, stop_reason="end_turn", seen=None):
    """Serves a canned streaming response through the real SDK."""
    message = {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "content": [],
               "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}
    events = [
        ("message_start", {"message": message}),
        ("content_block_start", {"index": 0, "content_block": {"type": "text", "text": ""}}),
        ("content_block_delta", {"index": 0, "delta": {"type": "text_delta", "text": text}}),
        ("content_block_stop", {"index": 0}),
        ("message_delta", {"delta": {"stop_reason": stop_reason, "stop_sequence": None},
                           "usage": {"output_tokens": 5}}),
        ("message_stop", {}),
    ]
    body = "".join(f"event: {n}\ndata: {json.dumps({'type': n, **d})}\n\n" for n, d in events)

    def handler(request):
        if seen is not None:
            seen.append(request)
        return httpx2.Response(200, text=body, headers={"content-type": "text/event-stream"})

    real = REAL_CLIENT
    monkeypatch.setattr(llm.anthropic, "Anthropic", lambda **kw: real(
        **kw, http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler))))


def test_llm_output_is_validated(env, monkeypatch):
    from app import config

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    config.get_settings.cache_clear()
    good = {"records": [{"word": "باچر", "meaning": "غداً", "dialect": "Iraqi Arabic", "category": "Time",
                         "example": None}]}
    seen = []
    fake_api(monkeypatch, json.dumps(good), seen=seen)
    assert llm.extract("باچر معناها غداً")[0]["category"] == "Time"
    sent = json.loads(seen[0].content)
    assert sent["model"] == "claude-opus-5-6" and sent["output_config"]["format"]["type"] == "json_schema"
    fake_api(monkeypatch, '{"records": [{"wrong": 1}]}')
    with pytest.raises(llm.LLMError):
        llm.extract("x")
    fake_api(monkeypatch, json.dumps(good), stop_reason="max_tokens")
    with pytest.raises(llm.LLMError):
        llm.extract("x")


def test_words_missing_from_the_input_are_flagged(client, monkeypatch):
    from app import config

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    config.get_settings.cache_clear()
    fake_api(monkeypatch, json.dumps({"records": [
        {"word": "اختراع", "meaning": "شي", "dialect": None, "category": None, "example": None}]}))
    session = client.post("/api/chat/sessions").json()["id"]
    reply = client.post(f"/api/chat/sessions/{session}/messages", json={"content": "نص حر عن اليوم"}).json()[1]
    assert reply["meta"]["engine"] == "llm" and reply["records"][0]["status"] == "needs_review"
