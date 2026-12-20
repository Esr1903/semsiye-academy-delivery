"""Yerel mikro ölçüm. Yalnız optimizasyon kümesinin kaynak kapsamını denetler."""

import argparse
import json
import math
import statistics
from pathlib import Path
from time import perf_counter

from backend.app import guide_batch, guides
from backend.app.e5 import MODEL, SPEC
from backend.app.retrieval import DIRECTORY, MIN_SCORE, PASSAGE, LocalSearch

# İlk 10 örnek başlık ve eşik denemesinde kullanıldı. Son altısı ayrı tutuldu.
PROBES = (
    "KOVAN laboratuvarında robotik ve bilgisayarlı görü araştırması için nereden başlamalıyım?",
    "What questions should I ask about responsible data science and the impact of prediction errors?",
    "Makine öğrenmesi projem için veri, tahmin hedefi ve başarımı nasıl planlarım?",
    "How can I explore visual computing and AI research with Matthias Nießner?",
    "Ankara kampüsünde yurt ile derslik arasındaki ulaşımı nasıl kontrol edebilirim?",
    "How do I choose accommodation near the right TUM campus in Munich?",
    "Evde mayalı ekmek nasıl yapılır?",
    "How do I replace a bicycle chain?",
    "Jüpiter gezegeninin kaç uydusu var?",
    "What is the boiling point of water?",
    "Robotik projelerinin listelenmesi KOVAN’ın öğrenci kabul ettiğini gösterir mi?",
    "Which campus should I check before renting a room to study at TUM?",
    "Ankara'da yurttan dersliğe giderken hangi güzergâhı incelemeliyim?",
    "How should I define the target and metrics of a machine learning study?",
    "Kedim için nasıl bir mama seçmeliyim?",
    "Where can I buy a train ticket to Berlin?",
)


# Aynı kaynak farklı derece satırları içerebilir. Bu eşleme yalnız ölçüm içindir.
REQUIRED_CARDS = {
    "O01": {"G01"}, "O02": {"G07"}, "O03": {"G03"}, "O04": {"G09"},
    "O05": {"G11"}, "O06": {"G04"}, "O08": {"G01"}, "O10": {"G07", "G08"},
    "O11": {"G08"}, "O12": {"G11"}, "O13": {"G04"}, "O14": {"G02", "G03"},
    "O17": {"G09"},
}


def optimization():
    path = Path(__file__).with_name("optimization.json")
    return json.loads(path.read_text(encoding="utf-8"))


def supported(documents, required, cards):
    refs = {d["id"]: {s["ref"] for s in d["sources"]} for d in documents}
    return bool(required and cards and cards <= refs.keys()
                and all(refs[key] & required for key in cards)
                and required <= set().union(*(refs[key] for key in cards)))


def preview():
    """İzin yazmadan yalnız belge ve kaynak eşleşmesini karşılaştır."""
    split = optimization()
    drafts = guides.load_drafts()
    active, _ = guide_batch.active(drafts)
    proposal, cards = guide_batch.academic_plan(drafts)
    print("Plan", guides.digest(proposal))
    print("İlk inceleme sınırı", min(proposal["review_due"].values()))
    actual = possible = real = 0
    for key, rubric in split["rubric"].items():
        required = set(rubric["required_sources"])
        if not required:
            print(key, "çekimserlik")
        elif all(ref.startswith("S") for ref in required):
            print(key, "sentetik çelişki")
        else:
            expected = REQUIRED_CARDS[key]
            before = supported(active, required, expected)
            after = supported(cards, required, expected)
            print(key, sorted(required), sorted(expected), before, after)
            real += 1
            actual += before
            possible += after
    print("Gerçek senaryo sayısı, etkin ve aday kapsamı", real, actual, possible)


def coverage(engine, refs):
    split = optimization()
    for item in split["questions"]:
        required = set(split["rubric"][item["id"]]["required_sources"])
        hits = engine.search(item["question"])
        print(item["id"], "gerekli", sorted(required), "dizinde", sorted(required & refs),
              "adaylar", [hit["document_id"] for hit in hits])


def main():
    start = perf_counter()
    engine = LocalSearch()
    print("Model yükleme (s)", perf_counter() - start, engine.model.identity)
    print("Model dosyaları (bayt)", sum((MODEL / f).stat().st_size for f in SPEC["files"]))
    print(engine.build())
    print("Manifest (bayt)", (DIRECTORY / "manifest.json").stat().st_size)
    chunks = guide_batch.load_chunks()
    print("Token", [(c["document_id"], engine.model.tokens(PASSAGE.format(**c))) for c in chunks])
    for n, query in enumerate(PROBES, 1):
        hits = engine.search(query, min_score=-1)
        print(n, [(h["document_id"], round(h["score"], 5), h["score"] >= MIN_SCORE) for h in hits])
    times = []
    for query in PROBES * 2:
        start = perf_counter()
        engine.search(query)
        times.append(1000 * (perf_counter() - start))
    print("Sorgu sayısı, medyan ve p95 (ms)", len(times), statistics.median(times),
          sorted(times)[math.ceil(0.95 * len(times)) - 1])
    coverage(engine, {s["ref"] for c in chunks for s in c["sources"]})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--coverage", action="store_true", help="Sadece kapsamı karşılaştır")
    if parser.parse_args().coverage:
        preview()
    else:
        main()
