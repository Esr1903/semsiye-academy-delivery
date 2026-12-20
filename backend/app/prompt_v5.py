"""V5 tasarım adayı. Yalnız izin ve kapsam denetiminden geçmiş kartlar için."""
import json
from pathlib import Path

from . import advisor
from .optimize_rag_v4r1 import attachments

PROMPT = Path(__file__).resolve().parents[2] / "prompts/experiment/v5"
FIELDS = ("document_id", "university", "ror", "title", "item", "levels",
          "category", "area", "term", "checked", "validity", "text")


def messages(question, hits, extra):
    if not isinstance(question, str) or not question.strip():
        raise ValueError("Öğrenci sorusu gerekli.")
    cards = [{**{k: hit[k] for k in FIELDS},
              "source_ids": [s["ref"] for s in hit["sources"]]} for hit in hits]
    payload = json.dumps(dict(question=question, attachments=attachments(extra),
                              evidence=cards, conflict=advisor.conflict(hits)),
                         ensure_ascii=False, allow_nan=False)
    template = (PROMPT / "user.md").read_text("utf8")
    if template.count("{payload}") != 1:
        raise ValueError("Tek veri alanı bekleniyor.")
    return [{"role": "system", "content": (PROMPT / "system.md").read_text("utf8")},
            {"role": "user", "content": template.replace("{payload}", payload)}]
