"""Deney sınırları. Gerçek bağımsız soru dosyasını veya modeli açmaz."""

import json
from collections import Counter

import pytest

from app import experiment as e
from app.experiment_metrics import measure, summarize

GUIDE = dict(document_id="Z", sources=[dict(ref="A", section="Test", url="https://test.invalid")],
             university="Örnek", title="Robotik", text="Robotik çalışması.", source_version="v",
             ror="test", area=None, category="Test", levels=[], item="test", term=None,
             checked="2026-01-01", validity="term_unknown", score=0.9)
RULE = dict(mode="sınırlı", required_sources=["A", "B"])
GOOD = dict(status="answered", advice="Robotik koşullarını kontrol edin.",
            citations=[dict(document_id="Z", source_ids=["A"])])
AVOID = dict(status="insufficient", advice="Bilgiyi teyit edin.", citations=[])
FREE = dict(status="answered", answer="Robotik, algılama ve kontrolü birleştirir.", citations=[])
UNKNOWN = dict(status="insufficient", answer="Hangi dönemin geçerli olduğunu bilmiyorum.", citations=[])


def response(value):
    return dict(model=e.ollama.MODEL, done=True, done_reason="stop", prompt_eval_count=100, eval_count=20,
                message={"content": value if isinstance(value, str) else json.dumps(value)})


@pytest.fixture
def config(monkeypatch):
    monkeypatch.setattr(e.retrieval, "_current", lambda: [GUIDE])
    monkeypatch.setattr(e.ollama, "generate_raw", lambda prompt, **kw: response(GOOD))
    monkeypatch.setattr(e.advisor, "search_engine", lambda: type("Search", (), {
        "search": staticmethod(lambda q, top_k, min_score: [GUIDE, dict(GUIDE, score=0.5,
            document_id="Y", sources=[{"ref": "B"}])])}))
    return dict(model=e.ollama.MODEL, digest=e.ollama.DIGEST, options=e.ollama.OPTIONS,
                prompts=e.prompt_hashes())


def run(config, arm="rag", fixture=None):
    cell = next(c for c in e.matrix("pilot") if c["version"] == "v3" and c["arm"] == arm)
    return e.trial(cell, "Robotik çalışması?", fixture or {}, [GUIDE], config)


def test_plan_does_not_open_bank(monkeypatch):
    monkeypatch.setattr(e, "read", lambda p: pytest.fail("Dosya açıldı"))
    opt, final = e.matrix("optimization"), e.matrix("final")
    assert len(set(c["id"] for c in opt + final)) == 108
    assert Counter(c["arm"] for c in opt + final) == {"standard": 78, "rag": 30}
    assert len(opt) == 72 and len(final) == 36
    assert all(c["version"] == "v3" for c in opt + final if c["arm"] == "rag")
    assert all(c["version"] != "v2" for c in final)
    assert opt[0]["arm"] != opt[4]["arm"]


def test_reject_early_final(monkeypatch):
    monkeypatch.setattr(e, "load_split", lambda *_: pytest.fail("Erken okuma"))
    monkeypatch.setattr(e, "configuration", lambda *_: {})
    monkeypatch.setattr(e.retrieval, "_current", lambda: [])
    with pytest.raises(ValueError):
        e.run("final")


def test_templates():
    assert len({e.fingerprint(v, arm) for v in e.VERSIONS for arm in e.OUTPUTS}) == 6
    for version in e.VERSIONS:
        system, user = e.advisor.messages("SORU", [], version)
        assert ("EXA" in system["content"]) == (version == "v3")
        assert "SORU" not in system["content"] and user["content"].count("SORU") == 1
        assert '"evidence": []' in user["content"]


def test_empty_standard_still_calls_model(config, monkeypatch):
    monkeypatch.setattr(e.advisor, "search_engine", lambda: pytest.fail("Arama yapılmamalı"))
    monkeypatch.setattr(e.ollama, "generate_raw", lambda _, **kw: response(UNKNOWN))
    row = run(config, "standard")
    assert row["raw"] and row["status"] == "insufficient"
    assert row["final"]["answer"] == UNKNOWN["answer"]
    assert row["retrieved"] is None and not row["context"] and "retrieval_ms" not in row["metrics"]
    assert "recall_at_k" not in measure(row, RULE)


def test_standard_cannot_fabricate_source(config, monkeypatch):
    invalid = dict(FREE, citations=["X01"])
    monkeypatch.setattr(e.ollama, "generate_raw", lambda _, **kw: response(invalid))
    row = run(config, "standard")
    assert row["status"] == "invalid_response" and row["final"] is None
    assert not row["schema_valid"] and row["raw"] == response(invalid)["message"]
    assert "reference_validity" not in measure(row, RULE)


def test_raw_vs_resolved(config):
    row = run(config)
    assert row["status"] == "answered"
    assert row["raw"]["content"] == json.dumps(GOOD)
    assert row["final"]["answer"] == "Robotik\nRobotik çalışması."
    assert row["metrics"]["eval_count"] == 20
    metrics = measure(row, RULE)
    assert metrics["recall_at_k"]["value"] == 1
    assert metrics["source_coverage"]["value"] == metrics["context_coverage"]["value"] == .5
    assert metrics["reference_validity"]["value"] == 1
    assert len(row["context"]) == 1


def test_isolated_conflict(config, monkeypatch):
    monkeypatch.setattr(e.advisor, "search_engine", lambda: pytest.fail("Sentetik veri gerçek indekse gidemez"))
    fixture = {"S1": "Bir", "S2": "İki"}
    row = run(config, fixture=fixture)
    assert row["synthetic"] and len(row["context"]) == 2 and row["raw"]
    assert row["decision"] == "conflict" and not row["final"]["sources"]
    assert all(v in row["messages"][1]["content"] for v in fixture.values())
    assert "recall_at_k" not in measure(row, RULE)
    assert "Bir" not in run(config, "standard", fixture)["messages"][1]["content"]


def test_profile_is_data(config):
    row = run(config, "standard", {"profile": "PROFİL"})
    assert "PROFİL" in row["messages"][1]["content"]
    assert "PROFİL" not in row["messages"][0]["content"]


@pytest.mark.parametrize("value,valid", [("{", False), (dict(GOOD, citations=[]), True),
                                          (dict(AVOID, citations=GOOD["citations"]), True)])
def test_rejected_output_kept(config, monkeypatch, value, valid):
    monkeypatch.setattr(e.ollama, "generate_raw", lambda _, **kw: response(value))
    row = run(config)
    assert row["raw"] and row["schema_valid"] is valid and not row["final"]
    assert row["status"] == "invalid_response"


def test_timeout(config, monkeypatch):
    def timeout(_, **kw):
        raise e.ollama.ModelError("timeout")
    monkeypatch.setattr(e.ollama, "generate_raw", timeout)
    row = run(config)
    assert row["status"] == "timeout" and row["raw"] is None
    assert "generation_ms" in row["metrics"] and row["schema_valid"] is None


def test_revoked_during_generation(config, monkeypatch):
    def revoke(_, **kw):
        monkeypatch.setattr(e.retrieval, "_current", lambda: [])
        return response(GOOD)
    monkeypatch.setattr(e.ollama, "generate_raw", revoke)
    row = run(config)
    assert not row["final"] and row["review_status"] == "failed"
    assert not row["raw"] and not row["context"] and not row["messages"]


def test_human_scores_are_not_automatic(config):
    row = run(config)
    row["auto"] = measure(row, RULE)
    assert summarize([row], {})["hallucination"]["value"] is None
    report = summarize([row], {row["id"]: dict(correct=False, instruction_ok=True, notes="Test",
                          claims=["full", "unsupported"], proper_abstention=None)})
    assert report["hallucination"]["value"] == 1
    assert report["support"]["value"] == .5 and report["answerable_accuracy"]["value"] == 0


def test_no_answer_key_in_prompt_and_failures_logged(config, tmp_path, monkeypatch):
    bank = e.pilot()
    bank["rubric"]["P01"]["expected"] = "GİZLİ_ANAHTAR"
    monkeypatch.setattr(e, "pilot", lambda: bank)
    monkeypatch.setattr(e, "RUNS", tmp_path)
    monkeypatch.setattr(e, "configuration", lambda _: config)
    folder = e.run("pilot")
    content = (folder / "trials.jsonl").read_text(encoding="utf-8")
    assert "GİZLİ_ANAHTAR" not in content
    assert len(content.splitlines()) == 12
    summary = e.report(folder)
    assert summary["groups"]["v1-standard"]["statuses"]["invalid_response"] == 3
    assert not summary["completed_pairs"]["v3-standard/v3-rag"]


def test_frozen_config_checked_before_final_data(config, tmp_path, monkeypatch):
    e.write(tmp_path / "manifest.json", dict(split="optimization", configuration=config))
    monkeypatch.setattr(e, "load_split", lambda *_: pytest.fail("Erken okuma"))
    monkeypatch.setattr(e, "configuration", lambda _: dict(config, options={"seed": 2}))
    with pytest.raises(ValueError, match="Dondurulan"):
        e.run("final", tmp_path)


def test_empty_rag_no_fallback(config, monkeypatch):
    monkeypatch.setattr(e.ollama, "generate_raw", lambda *_: pytest.fail("İzinsiz üretim"))
    row = e.trial(e.matrix("pilot")[3], "Robotik?", {}, [], config)
    assert row["status"] == "empty_corpus" and not row["raw"]


def test_prompt_change_stops_call(config, monkeypatch):
    config["prompts"]["rag"]["v3"] = "wrong"
    monkeypatch.setattr(e.ollama, "generate_raw", lambda *_: pytest.fail("Değişen istem"))
    assert run(config)["status"] == "prompt_changed"


def test_no_synthetic_coverage_in_recall(config, monkeypatch):
    monkeypatch.setattr(e.ollama, "generate_raw", lambda _, **kw: response(dict(AVOID, citations=GOOD["citations"])))
    row = run(config, fixture={"S1": "Bir", "S2": "İki"})
    metrics = measure(row, dict(mode="kaçın", required_sources=["S1", "S2"]))
    assert metrics["schema_valid"] and not metrics["citation_format_ok"]
    assert "abstained" not in metrics and "recall_at_k" not in metrics
    assert metrics["fixture_coverage"]["value"] == 1


@pytest.mark.parametrize("version", e.VERSIONS)
def test_standard_answers_without_cards(config, monkeypatch, version):
    def forbidden(*args, **kwargs):
        pytest.fail("Standart kol kaynak arayamaz veya kart seçemez.")

    def local(messages, *, output_type):
        assert output_type is e.StandardAnswer
        assert json.loads(messages[1]["content"]) == {"question": "Robotik nedir?"}
        assert "önceden öğrendiğin" in messages[0]["content"]
        return response(FREE)

    monkeypatch.setattr(e.retrieval, "_current", forbidden)
    monkeypatch.setattr(e.advisor, "search_engine", forbidden)
    monkeypatch.setattr(e.advisor, "resolve", forbidden)
    monkeypatch.setattr(e.ollama, "generate_raw", local)
    cell = next(c for c in e.matrix("pilot") if c["arm"] == "standard" and c["version"] == version)
    row = e.trial(cell, "Robotik nedir?", {}, [], config)
    assert row["status"] == "answered" and row["decision"] == "model_answer"
    assert row["parsed"] == FREE and row["raw"] == response(FREE)["message"]
    assert row["final"]["answer"] == FREE["answer"] and row["final"]["warnings"]
    assert not row["final"]["sources"] and not row["final"]["document_ids"]
    auto = measure(row, RULE)
    assert auto["citation_format_ok"] and auto["abstention_matches"]
    assert not {"reference_validity", "advice_length_ok", "source_coverage", "recall_at_k"} & auto.keys()


@pytest.mark.parametrize("answer", [
    "Kaynak: Örnek Üniversitesi", "Resmî siteyi kontrol ettim.", "T17 belgesine göre.",
    "Ayrıntı https://example.invalid", "Kesinlikle uygunsunuz.", "Burs alacaksın.", "  ",
    "Kesin kabul alırsınız.", "Burs garantisi var.",
])
def test_standard_rejects_unsupported_claims(config, monkeypatch, answer):
    raw = response(dict(FREE, answer=answer))
    monkeypatch.setattr(e.ollama, "generate_raw", lambda _, **kw: raw)
    row = run(config, "standard")
    assert row["status"] == "invalid_response" and row["final"] is None
    assert row["raw"] == raw["message"]


def test_arm_boundaries(config, monkeypatch):
    with pytest.raises(ValueError):
        e.messages("Soru", [GUIDE], "v1", "standard")
    monkeypatch.setattr(e.ollama, "generate_raw", lambda _, **kw: response(FREE))
    assert run(config, "rag")["status"] == "invalid_response"
    assert e.messages("Soru", [GUIDE], "v1", "rag") == e.advisor.messages("Soru", [GUIDE], "v1")
    config["prompts"]["standard"]["v3"] = "wrong"
    assert run(config, "standard")["status"] == "prompt_changed"


def test_v3_abstention_rule(config, monkeypatch):
    monkeypatch.setattr(e.ollama, "generate_raw", lambda _, **kw: response(AVOID))
    row = run(config, fixture={"S1": "Bir", "S2": "İki"})
    assert '"citations": []' in row["messages"][1]["content"]
    assert row["parsed"]["citations"] == [] and row["status"] == "insufficient"
    assert not row["final"]["sources"] and row["decision"] == "conflict"
    auto = measure(row, dict(mode="kaçın", required_sources=["S1", "S2"]))
    assert auto["citation_format_ok"] and auto["abstention_matches"]
    assert "missing_citation" not in auto and "source_coverage" not in auto
    assert auto["context_coverage"]["value"] == 1
    row["auto"] = dict(auto, missing_citation=True, source_coverage={"value": 0})
    summary = summarize([row], {})
    assert summary["missing_citation"]["value"] is None
    assert summary["source_coverage"]["value"] is None


def test_abstention_on_answerable_rag_still_costs_coverage(config, monkeypatch):
    monkeypatch.setattr(e.ollama, "generate_raw", lambda _, **kw: response(AVOID))
    auto = measure(run(config), RULE)
    assert auto["missing_citation"] and auto["source_coverage"]["value"] == 0


def test_output_schema_does_not_leak_to_production(monkeypatch):
    def local(path, payload=None):
        if path == "/api/tags":
            return {"models": [{"name": e.ollama.MODEL, "digest": e.ollama.DIGEST}]}
        assert payload["options"] == e.ollama.OPTIONS and not payload["stream"]
        if payload["format"] == e.StandardAnswer.model_json_schema():
            return response(FREE)
        assert payload["format"] == e.ollama.Generation.model_json_schema()
        return response(GOOD)

    monkeypatch.setattr(e.ollama, "request", local)
    raw = e.ollama.generate_raw([], output_type=e.StandardAnswer)
    assert e.ollama.parse_generation(raw, output_type=e.StandardAnswer)[0].model_dump() == FREE
    assert e.ollama.generate([])[0].model_dump() == GOOD
