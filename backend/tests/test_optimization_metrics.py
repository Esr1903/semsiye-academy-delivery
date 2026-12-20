import pytest
from app import advisor, optimization_metrics as metrics, rag_v4


def test_generic_retention_is_not_an_institutional_claim():
    row = dict(id="x", auto={"expected_mode": "kaçın"},
               final=rag_v4.refusal(advisor.ERRORS["insufficient"]))
    label = dict(complete=False, scope_error=False, factual_error=False,
                 proper_abstention=True, claims={}, notes="Karar yerinde, açıklama eksik.")
    scores = metrics.quality([row, dict(id="y", final=None)], {"x": label})
    assert scores["proper"]["value"] == 1
    assert scores["reason_complete"]["value"] == 0
    assert scores["support"]["value"] is None
    assert scores["technical_failure"]["value"] == 0.5
    with pytest.raises(ValueError):
        metrics.quality([row], {"x": dict(label, claims={"Genel ret": "full"})})


def test_supported_but_unrelated_and_incomplete():
    row = dict(id="x", auto={"expected_mode": "yanıtla"},
               final=dict(status="answered", answer="Başka program bilgisi"))
    label = dict(complete=False, scope_error=True, factual_error=False,
                 proper_abstention=None, claims={"Program": "full"}, notes="İlgisiz.")
    summary = metrics.quality([row], {"x": label})
    assert summary["scope_error"]["value"] == summary["support"]["value"] == 1
    assert summary["correct"]["value"] == summary["completeness"]["value"] == 0
    assert summary["unsupported"]["value"] == 0
    assert summary["proper"]["value"] is None


def test_no_citation_in_empty_context():
    with pytest.raises(ValueError):
        rag_v4.Abstention(status="insufficient", advice="Dönemi teyit edin.",
                           citations=[{"document_id": "A", "source_ids": ["X"]}])
