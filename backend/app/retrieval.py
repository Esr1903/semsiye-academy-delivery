"""İzinli proje rehberleri için yerel, tam taramalı kosinüs araması."""

import argparse
import hashlib
import json
import math
import os
import tempfile
from pathlib import Path
from time import perf_counter

import faiss
import numpy as np

from . import guide_batch, guides
from .config import PROJECT_ROOT
from .e5 import LocalE5, SearchError

DIRECTORY = PROJECT_ROOT / "indexes/guides"
MIN_SCORE = 0.785
PASSAGE = "passage: {title}\n{text}"
QUERY = "query: "


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _current():
    """Kararı diskteki indeksten bağımsız olarak yeniden doğrula."""
    try:
        chunks = guide_batch.load_chunks()
        for c in chunks:
            rights = c["permissions"]
            if (c["scope"] not in {"project_guide", "academic_card"}
                    or (c["scope"] == "academic_card" and c.get("eligibility") is not False)
                    or c["verification"] != "verified"
                    or not all(rights.get(k) is True for k in ("index", "rag", "display", "store"))
                    or rights.get("send") is not False
                    or _digest(c["text"].encode()) != c["sha256"]):
                raise SearchError("Parça izni veya içeriği doğrulanamadı.")
        if len({c["chunk_id"] for c in chunks}) != len(chunks):
            raise SearchError("Yinelenen parça kimliği.")
        return sorted(chunks, key=lambda c: (c["document_id"], c["number"], c["chunk_id"]))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise SearchError("Güncel rehberler doğrulanamadı.") from exc


def _manifest(model, chunks, data):
    keys = ("chunk_id", "document_id", "source_version", "source_sha256", "sha256", "plan_sha256")
    rows = [
        dict({k: c[k] for k in keys}, position=i, metadata_sha256=guides.digest(c),
             passage_sha256=_digest(PASSAGE.format(**c).encode()))
        for i, c in enumerate(chunks)
    ]
    return dict(version=1, model=model.identity, index="IndexFlatIP", normalization="L2",
                query_prefix=QUERY, passage_format=PASSAGE, rows=rows, index_sha256=_digest(data))


def _vectors(model, texts):
    vectors = np.array(model.encode(texts), dtype=np.float32, order="C", copy=True)
    if (vectors.shape != (len(texts), model.identity["dimension"])
            or not np.isfinite(vectors).all()):
        raise SearchError("Geçersiz vektör boyutu veya değer.")
    faiss.normalize_L2(vectors)
    if not np.allclose(np.linalg.norm(vectors, axis=1), 1):
        raise SearchError("Vektör birim uzunluğa getirilemedi.")
    return vectors


def _unchanged(chunks):
    if chunks != _current():
        raise SearchError("İşlem sırasında izin veya içerik değişti.")


class LocalSearch:
    def __init__(self, directory=DIRECTORY, model=None):
        self.directory = Path(directory)
        self.model = model if model is not None else LocalE5()

    def build(self):
        chunks = _current()
        if not chunks:
            raise SearchError("İndekslenecek izinli parça yok.")
        texts = [PASSAGE.format(**c) for c in chunks]
        start = perf_counter()
        vectors = _vectors(self.model, texts)
        elapsed = perf_counter() - start
        index = faiss.IndexFlatIP(vectors.shape[1])
        index.add(vectors)
        data = faiss.serialize_index(index).tobytes()
        manifest = _manifest(self.model, chunks, data)
        self.directory.mkdir(parents=True, exist_ok=True)
        # Manifest en son değişir. Yarım kalan bir çiftin özeti eşleşmez.
        with tempfile.TemporaryDirectory(dir=self.directory) as folder:
            staged = Path(folder)
            (staged / "guides.faiss").write_bytes(data)
            (staged / "manifest.json").write_text(
                json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
            _unchanged(chunks)
            for name in ("guides.faiss", "manifest.json"):
                os.replace(staged / name, self.directory / name)
        return dict(vectors=index.ntotal, dimension=index.d, index_bytes=len(data),
                    embedding_seconds=elapsed)

    def _read(self, chunks):
        try:
            data = (self.directory / "guides.faiss").read_bytes()
            saved = json.loads((self.directory / "manifest.json").read_text(encoding="utf-8"))
            if saved != _manifest(self.model, chunks, data):
                raise SearchError("İndeks güncel değil veya özeti uyuşmuyor. Yeniden oluşturun.")
            index = faiss.deserialize_index(np.frombuffer(data, dtype=np.uint8).copy())
        except SearchError:
            raise
        except (OSError, ValueError, RuntimeError) as exc:
            raise SearchError("İndeks eksik veya bozuk. Yeniden oluşturun.") from exc
        if (not isinstance(index, faiss.IndexFlatIP) or index.ntotal != len(chunks)
                or index.d != self.model.identity["dimension"]):
            raise SearchError("İndeks türü, boyutu veya satır sayısı hatalı.")
        return index

    def search(self, query, top_k=3, min_score=MIN_SCORE):
        if type(top_k) is not int or top_k < 1 or not math.isfinite(min_score) or not -1 <= min_score <= 1:
            raise ValueError("Pozitif tam sayı top-k ve [-1, 1] aralığında eşik gerekli.")
        if not query.strip():
            return []
        chunks = _current()
        if not chunks:
            return []
        index = self._read(chunks)
        vector = _vectors(self.model, [QUERY + query.strip()])
        scores, positions = index.search(vector, min(top_k, len(chunks)))
        _unchanged(chunks)
        keys = ("chunk_id", "document_id", "university", "ror", "title", "text", "sources",
                "source_version", "term", "checked", "validity", "scope", "item", "levels",
                "area", "category")
        return [dict({k: chunks[pos][k] for k in keys}, score=float(score),
                     eligibility=False, review_due=chunks[pos].get("review_due"))
                for score, pos in zip(scores[0], positions[0])
                if pos >= 0 and float(score) >= min_score]


def main():
    parser = argparse.ArgumentParser(description="Yerel rehber araması")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("build")
    search = sub.add_parser("search")
    search.add_argument("query")
    search.add_argument("--top-k", type=int, default=3)
    search.add_argument("--min-score", type=float, default=MIN_SCORE)
    args = parser.parse_args()
    try:
        engine = LocalSearch()
        result = (engine.build() if args.action == "build"
                  else engine.search(args.query, args.top_k, args.min_score))
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, SearchError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
