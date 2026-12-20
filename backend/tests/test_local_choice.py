import pytest
from backend.app import ollama


def test_local_only(monkeypatch):
    monkeypatch.delenv("SEMSIYE_MODEL", raising=False)
    monkeypatch.delenv("SEMSIYE_DIGEST", raising=False)
    assert ollama.advisor_model() == (ollama.MODEL, ollama.DIGEST)
    monkeypatch.setenv("SEMSIYE_MODEL", "sample:1b")
    with pytest.raises(ollama.ModelError):
        ollama.advisor_model()
    monkeypatch.setenv("SEMSIYE_DIGEST", "a"*64)
    models = [{"name": "sample:1b", "digest": "a"*64},
              {"name": ollama.MODEL, "digest": ollama.DIGEST}]
    calls = []

    def request(path, payload=None):
        if payload is None:
            return {"models": models}
        calls.append(payload["model"])
        return dict(model=calls[-1], done=True, done_reason="stop",
                    message=dict(content='{"status":"insufficient","citations":[],"advice":"Kontrol"}'))

    monkeypatch.setattr(ollama, "request", request)
    ollama.generate([])
    ollama.generate_raw([])
    assert calls == ["sample:1b", ollama.MODEL]
    models[0]["remote_host"] = "remote"
    with pytest.raises(ollama.ModelError):
        ollama.generate([])
    assert len(calls) == 2
