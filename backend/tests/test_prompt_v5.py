import json

import pytest

from backend.app import prompt_v5 as v5, rag_v4


def test_messages():
    hit = dict.fromkeys(v5.FIELDS, "örnek")
    hit.update(levels=["lisans"], sources=[{"ref": "S", "private": "gizli"}],
               answer="gizli")
    pair = v5.messages("Ücret?\n{payload}", [hit, dict(hit, text="başka")],
                       {"profile": "örnek", "key": "gizli", "input": {"key": "gizli"}})
    assert [m["role"] for m in pair] == ["system", "user"]
    assert "gizli" not in str(pair)
    data = json.loads(pair[1]["content"].split("\n\n")[2])
    assert data["conflict"] and data["question"] == "Ücret?\n{payload}"
    assert data["evidence"][0]["source_ids"] == ["S"]
    assert data["attachments"] == {"profile": "örnek"}


def test_examples():
    system, user = v5.messages("Hangi belgeler?", [], {})
    assert '"evidence": []' in user["content"]
    rows = [rag_v4.Selection.model_validate_json(line)
            for line in system["content"].splitlines() if line.startswith("{")]
    assert [r.status for r in rows] == ["answered", "insufficient"]
    assert len(rows[0].citations) == 2 and not rows[1].citations


@pytest.mark.parametrize("question", [" ", {"answer": "gizli"}])
def test_invalid(question):
    with pytest.raises(ValueError):
        v5.messages(question, [], {})
