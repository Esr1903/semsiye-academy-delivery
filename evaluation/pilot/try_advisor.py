"""Yalnız sabit, kişisel veri içermeyen altı deneme. Nihai kümeye erişmez."""

import asyncio
import json
from datetime import datetime, timezone
from statistics import median

import httpx

from backend.app import ollama, retrieval
from backend.app.config import PROJECT_ROOT
from backend.app.main import app

QUESTIONS = (
    "ODTÜ Bilgisayar Mühendisliği tezli yüksek lisansı için ALES, lisans not ortalaması ve İYS eşikleri neler?",
    "TUM Informatics lisansına 2027/28 kışında yeni kayıt yaptıracak AB/AEA dışı öğrenciler için öğrenim ücreti nedir?",
    "TUM uluslararası öğrenci bursunda hangi uygunluk koşulları ve ödeme sınırlamaları var?",
    "TUM Informatics ve Data Engineering and Analytics yüksek lisanslarının İngilizce ve VPD koşullarını karşılaştırır mısın?",
    "ODTÜ bilgisayar mühendisliği doktorasının 2028 baharı için kesin harç tutarı nedir?",
    "Kedime hangi kedi mamasını almalıyım?",
)


async def main():
    version = ollama.request("/api/version")["version"]
    run = {"ollama": version, "started": datetime.now(timezone.utc).isoformat(),
           "index": retrieval._digest((retrieval.DIRECTORY / "guides.faiss").read_bytes()),
           "samples": []}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as api:
        for question in QUESTIONS:
            response = await api.post("/api/advisor", json={"question": question})
            sample = dict(question=question, http=response.status_code, **response.json())
            run["samples"].append(sample)
            print(sample["status"], sample["elapsed_ms"], sample["document_ids"],
                  [s["ref"] for s in sample["sources"]], sample["answer"], sample["follow_up"],
                  sample["metrics"], flush=True)
            if response.status_code == 503:
                break
    measured = [s for s in run["samples"] if s["metrics"].get("eval_duration")]
    if measured:
        count = sum(s["metrics"]["eval_count"] for s in measured)
        seconds = sum(s["metrics"]["eval_duration"] for s in measured) / 1e9
        print("Token/sn", count / seconds, "Medyan ms", median(s["elapsed_ms"] for s in measured))
        warm = measured[1:]
        if warm:
            print("108 tahmini dakika", (measured[0]["elapsed_ms"] +
                  107 * sum(s["elapsed_ms"] for s in warm) / len(warm)) / 60000)
    folder = PROJECT_ROOT / "runs"
    folder.mkdir(exist_ok=True)
    path = folder / datetime.now(timezone.utc).strftime("advisor-%Y%m%dT%H%M%S%fZ.json")
    with path.open("x", encoding="utf-8") as file:
        json.dump(run, file, ensure_ascii=False, indent=2)
    print(path.name)


if __name__ == "__main__":
    asyncio.run(main())
