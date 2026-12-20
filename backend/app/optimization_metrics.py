"""Optimizasyon için ayrı ön inceleme. İnsan karar dosyasını kullanmaz."""

from collections import Counter
from typing import Literal

from pydantic import BaseModel, ConfigDict

from .advisor import ERRORS
from .experiment_metrics import ratio


class Assessment(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    complete: bool
    scope_error: bool
    factual_error: bool
    proper_abstention: bool | None
    claims: dict[str, Literal["full", "partial", "unsupported", "contradicted"]]
    notes: str


def quality(rows, proposals):
    """Genel retleri iddialardan ayır. Teknik hatayı kalite paydasına ekleme."""
    done = [r for r in rows if r["final"]]
    if len({r["id"] for r in rows}) != len(rows) or set(proposals) != {r["id"] for r in done}:
        raise ValueError("Eksik veya yinelenen ön inceleme.")
    claims, counts = Counter(), Counter()
    for row in done:
        review = Assessment.model_validate(proposals[row["id"]])
        final = row["final"]
        avoid = row["auto"]["expected_mode"] == "kaçın"
        refused = final["status"] == "insufficient"
        if avoid != (review.proper_abstention is not None):
            raise ValueError("Çekimserlik değerlendirmesi beklenen kararla eşleşmiyor.")
        if review.proper_abstention and (not refused or review.scope_error or review.factual_error):
            raise ValueError("Yerinde çekimserlik etiketi tutarsız.")
        generic = refused and final["answer"].strip() == ERRORS["insufficient"]
        if generic and review.claims:
            raise ValueError("Genel ret olgusal iddia içermez.")
        claims.update(review.claims.values())
        counts["scope_error"] += review.scope_error
        counts["unsupported"] += bool(set(review.claims.values()) & {"unsupported", "contradicted"})
        counts["factual_error"] += review.factual_error
        if avoid:
            counts["avoid"] += 1
            counts["proper"] += review.proper_abstention
            counts["reason_complete"] += refused and review.complete
        else:
            counts["answer"] += 1
            counts["unnecessary"] += refused
            counts["complete"] += review.complete and not refused
            counts["correct"] += (review.complete and not refused and not review.factual_error
                                  and not review.scope_error and "contradicted" not in review.claims.values())
    return dict(technical_failure=ratio(len(rows) - len(done), len(rows)),
                correct=ratio(counts["correct"], counts["answer"]),
                completeness=ratio(counts["complete"], counts["answer"]),
                support=ratio(claims["full"], sum(claims.values())),
                scope_error=ratio(counts["scope_error"], len(done)),
                factual_error=ratio(counts["factual_error"], len(done)),
                unsupported=ratio(counts["unsupported"], len(done)),
                proper=ratio(counts["proper"], counts["avoid"]),
                reason_complete=ratio(counts["reason_complete"], counts["avoid"]),
                unnecessary=ratio(counts["unnecessary"], counts["answer"]))
