from app import final48 as f


def test_order():
    cells = f.matrix()
    assert cells[:36] == f.e.matrix("final")
    assert len({c["id"] for c in cells}) == len(cells) == 48
    assert [c["question_id"] for c in cells[36:]] == sorted({c["question_id"] for c in cells[:36]})


def test_filter():
    data = dict(profile="a", input="b", S98="x", S99a="y")
    assert f.safe_fixture(dict(data, expected="no", rubric="no", question_id="no",
                               Secret="no", S90={"answer": "no"})) == data


def test_extra_no_retry(monkeypatch):
    calls = []
    def timeout(messages, **kwargs):
        calls.append(messages)
        raise f.ollama.ModelError("timeout")
    monkeypatch.setattr(f.ollama, "generate_raw", timeout)
    monkeypatch.setattr(f.retrieval, "_unchanged", lambda _: None)
    config = dict(model="x", digest="y", options={}, v4_prompt=f.e.guides.digest(f.r1.messages("", [], {})))
    row = f.extra_trial(dict(arm="rag"), "Belge?", {"S98": "Belge.", "expected": "gizli"}, [], config)
    assert len(calls) == 1 and "gizli" not in str(calls)
    assert row["status"] == "timeout" and row["context"][0]["document_id"] == "S98"
    assert row["final"] is None and "generation_ms" in row["metrics"]
