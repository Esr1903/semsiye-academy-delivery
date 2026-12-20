"""Yerel kurulumun salt okunur denetimi. Model üretimi ve indirme yok."""

import socket
from datetime import datetime, timezone

from pathlib import Path
from importlib import metadata
import json

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def missing(root):
    for path in ("frontend/package-lock.json", "frontend/node_modules/vite/bin/vite.js",
                 "data/guides/drafts.v1.json", "data/opportunities/v1.json",
                 "indexes/guides/manifest.json", "indexes/guides/guides.faiss",
                 "data/local/academic-batch-v1.json", "data/local/guide-batch-v1.json"):
        if not (root / path).is_file():
            yield path
    requirements = root / "backend/requirements.txt"
    if requirements.is_file():
        for line in requirements.read_text(encoding="utf8").splitlines():
            if "==" not in line:
                continue
            name, version = line.split("==")
            try:
                if metadata.version(name) != version:
                    yield line
            except metadata.PackageNotFoundError:
                yield line
    else:
        yield "backend/requirements.txt"
    spec = root / "frontend/package.json"
    if spec.is_file():
        pkg = json.loads(spec.read_text(encoding="utf8"))
        for name in {**pkg["dependencies"], **pkg["devDependencies"]}:
            if not (spec.parent / "node_modules" / name / "package.json").is_file():
                yield name
    else:
        yield "frontend/package.json"


def main():
    for problem in missing(PROJECT_ROOT):
        print("Eksik veya uyumsuz:", problem)
    try:
        from . import database, e5, experiment, guide_batch, lab, ollama, retrieval
        from .config import settings
    except (ImportError, OSError, ValueError):
        raise SystemExit("Backend yüklenemedi. Bağımlılıkları kontrol edin.") from None
    for stage, files in lab.ARCHIVES.items():
        try:
            for entry in files.values():
                lab.trusted(*entry)
            print(stage, "arşiv dosyalarının özetleri doğrulandı.")
        except (OSError, ValueError):
            print(stage, "arşiv dosyası eksik veya değişmiş.")
    for port in (5173, 8000, 11435):
        with socket.socket() as sock:
            sock.settimeout(.4)
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                print(f"{port} kullanımda. Çalışan hizmeti kontrol edin.")
    print("SQLite", database.database_health(settings.database_file))
    try:
        pieces = retrieval._current()
        print("İzinli parça", len(pieces))
        now = datetime.now(timezone.utc)
        for academic in (True, False):
            batch = guide_batch._read(academic)
            if not batch or batch.get("state") != "approved":
                print("Yerel kaynak kararı eksik veya kapalı.")
                continue
            decision = batch["decision"]
            if academic:
                for key, due in decision["proposal"]["review_due"].items():
                    label = "İnceleme vadesi geçti" if datetime.fromisoformat(due) <= now else "İnceleme"
                    print(key, label, due)
            else:
                print("Rehber incelemesi", guide_batch.next_review("academic_lab",
                      datetime.fromisoformat(decision["approved_at"])))
        experiment.configuration(pieces)
        print("İndeks özeti güncel izinlerle eşleşiyor.")
    except (OSError, ValueError, KeyError, TypeError, retrieval.SearchError):
        print("İzin veya indeks doğrulanamadı. Onayı kontrol edin. Küme değiştiyse indeksi yenileyin.")
    try:
        e5.verify_model(e5.MODEL)
        print("E5 dosyaları doğrulandı.")
    except (OSError, e5.SearchError):
        print("E5 dosyaları eksik veya uyumsuz.")
    try:
        models = ollama.request("/api/tags")["models"]
        name, digest = ollama.advisor_model()
        ok = any(m.get("name") == name and m.get("digest") == digest
                 and not m.get("remote_host") and not m.get("remote_model") for m in models)
        print(name, "doğrulandı." if ok else "etiket veya sürüm eksik.")
    except (ollama.ModelError, KeyError, TypeError, AttributeError):
        print("Model seçimi geçersiz veya yerel Ollama erişilemiyor. Arşiv için gerekmez.")
    if not (PROJECT_ROOT / "frontend/node_modules/vite/bin/vite.js").is_file():
        print("Frontend bağımlılıkları eksik.")


if __name__ == "__main__":
    main()
