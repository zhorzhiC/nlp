"""Verify model isolation, provider payloads and persistent attribution."""
import json
from types import SimpleNamespace
import httpx
import pytest
from fastapi.testclient import TestClient
from backend.config import read_env_file
from backend.generation import YandexGenerator
from backend.llm_models import model_catalog
from backend.store import History

HIT = {"id": "chunk", "paper_id": "paper", "title": "Paper", "section": "Results",
       "paragraph_ids": ["p1"], "text": "The experiment uses BLEU and SARI for evaluation."}

class Tokenizer:
    def apply_chat_template(self, messages, **kwargs):
        return list(range(sum(len(m["content"].split()) for m in messages)))

def test_cloud_uses_the_same_sources_and_validates_citations(monkeypatch):
    cloud = YandexGenerator("deepseek-v4.1-flash", "test-key", "test-folder")
    cloud.tokenizer = Tokenizer()
    captured = []
    def respond(url, **kwargs):
        captured.append((url, kwargs))
        value = {"answer": "BLEU and SARI", "unanswerable": False,
                 "citations": [{"id": "S1", "quote": HIT["text"]}]}
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "choices": [{"message": {"content": json.dumps(value)}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20}})
    monkeypatch.setattr(httpx, "post", respond)
    answer = cloud.answer("Which metrics were used?", [HIT])
    assert not answer["unanswerable"]
    assert answer["sources"][0]["chunk_id"] == HIT["id"]
    assert answer["provider"] == "yandex"
    assert answer["usage"] == {"prompt_tokens": 100, "completion_tokens": 20}
    url, request = captured[0]
    assert url == "https://ai.api.cloud.yandex.net/v1/chat/completions"
    assert request["headers"]["Authorization"] == "Api-Key test-key"
    assert request["json"]["model"] == "gpt://test-folder/deepseek-v4.1-flash"
    assert HIT["text"] in request["json"]["messages"][1]["content"]
    schema = request["json"]["response_format"]["json_schema"]
    assert schema["strict"] and schema["schema"]["additionalProperties"] is False
    assert "test-key" not in json.dumps(answer)

@pytest.mark.parametrize("status", [401, 403, 429, 503])
def test_cloud_errors_do_not_expose_credentials_or_provider_body(monkeypatch, status):
    cloud = YandexGenerator("deepseek-v4.1-flash", "secret-key", "private-folder")
    def respond(url, **kwargs):
        return httpx.Response(status, request=httpx.Request("POST", url), text="secret-key private-folder")
    monkeypatch.setattr(httpx, "post", respond)
    with pytest.raises(RuntimeError) as error:
        cloud._generate("Question")
    assert str(status) in str(error.value)
    assert "secret-key" not in str(error.value) and "private-folder" not in str(error.value)

def test_missing_cloud_configuration_fails_before_network(monkeypatch):
    cloud = YandexGenerator("deepseek-v4.1-flash", "", "")
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("Network must not be used"))
    assert not cloud.status()["available"]
    with pytest.raises(RuntimeError, match="Yandex"):
        cloud._generate("Question")

def test_cloud_cannot_send_credentials_over_http(monkeypatch):
    cloud = YandexGenerator("deepseek-v4.1-flash", "secret", "folder", "http://localhost")
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("Network must not be used"))
    with pytest.raises(RuntimeError):
        cloud._generate("Question")

def test_cloud_still_rejects_invented_quotes(monkeypatch):
    cloud = YandexGenerator("deepseek-v4.1-flash", "key", "folder")
    cloud.tokenizer = Tokenizer()
    monkeypatch.setattr(cloud, "_generate", lambda prompt: (json.dumps({
        "answer": "Invented", "unanswerable": False,
        "citations": [{"id": "S1", "quote": "A fabricated scientific result."}]}), {}))
    answer = cloud.answer("Question", [HIT])
    assert answer["unanswerable"] and not answer["sources"]
    assert len(answer["rejected_citations"]) == 1

@pytest.fixture
def api_models(monkeypatch, tmp_path):
    from backend import app as module
    calls = []
    class Generator:
        def __init__(self, model): self.model = model
        def status(self): return {"available": True, "model": self.model, "reason": ""}
        def answer(self, question, hits):
            calls.append((self.model, question, hits))
            return {"answer": self.model, "model": self.model, "sources": [], "unanswerable": False}
    class Index:
        corpus = {"papers": [{"id": "paper"}], "sha256": "test"}
        def search(self, *args):
            return {"hits": [HIT], "index_version": "test", "seconds": 0}
        def close(self): pass
    local = Generator("local-test")
    cloud = Generator("cloud-test")
    monkeypatch.setattr(module, "index", Index())
    monkeypatch.setattr(module, "generator", local)
    monkeypatch.setattr(module, "cloud_generators", {"deepseek-v4.1-flash": cloud})
    monkeypatch.setattr(module, "history", History(tmp_path / "history.sqlite3"))
    with TestClient(module.app) as client:
        yield client, calls, cloud, module

def test_selection_is_per_request_and_history_retains_model(api_models):
    client, calls, _, _ = api_models
    first = client.post("/api/chat", json={"message": "First", "model": "deepseek-v4.1-flash"}).json()
    assert first["answer"] == "cloud-test" and first["model_id"] == "deepseek-v4.1-flash"
    second = client.post("/api/chat", json={"message": "Second", "conversation_id": first["conversation_id"]}).json()
    assert second["answer"] == "local-test" and second["model_id"] == "local-qwen"
    messages = client.get(f'/api/conversations/{first["conversation_id"]}').json()
    assert messages[1]["payload"]["model_name"] == "DeepSeek V4.1 Flash"
    assert messages[3]["payload"]["provider"] == "ollama"
    assert [c[0] for c in calls] == ["cloud-test", "local-test"]
    assert calls[0][2] == calls[1][2] == [HIT]

def test_unknown_model_is_rejected_without_generation(api_models):
    client, calls, _, _ = api_models
    response = client.post("/api/chat", json={"message": "Q", "model": "https://external.invalid"})
    assert response.status_code == 422 and not calls

def test_unavailable_cloud_never_falls_back_to_another_model(api_models, monkeypatch):
    client, calls, cloud, _ = api_models
    monkeypatch.setattr(cloud, "status", lambda: {"available": False})
    assert client.post("/api/chat", json={"message": "Q", "model": "deepseek-v4.1-flash"}).status_code == 503
    assert not calls
    monkeypatch.setattr(cloud, "status", lambda: {"available": True})
    def fail(*args): raise RuntimeError("Cloud unavailable")
    monkeypatch.setattr(cloud, "answer", fail)
    assert client.post("/api/chat", json={"message": "Q", "model": "deepseek-v4.1-flash"}).status_code == 503
    assert not calls

def test_catalog_contains_no_connection_secrets():
    catalog = model_catalog(SimpleNamespace(status=lambda: {"available": False, "model": "local"}))
    assert catalog["default_model"] == "local-qwen"
    assert catalog["models"][0]["available"] is False
    assert all(set(option) == {"id", "name", "provider", "available", "description", "reason"} for option in catalog["models"])

def test_env_settings_remain_literal(tmp_path):
    path = tmp_path / "settings.env"
    path.write_text("# ignored\nKEY='value with spaces'\nOTHER=$(never_execute) # comment\n", encoding="utf-8")
    assert read_env_file(path) == {"KEY": "value with spaces", "OTHER": "$(never_execute)"}
