"""Sabitlenmiş E5 dosyaları. Yalnız açık indirme komutu ağa çıkar."""

import hashlib
import json
import os
import shutil
import tempfile
from importlib.metadata import version
from pathlib import Path
from urllib.request import urlopen

from .config import PROJECT_ROOT

SPEC = json.loads(Path(__file__).with_name("e5_files.json").read_text(encoding="utf-8"))
MODEL = PROJECT_ROOT / "model-cache" / SPEC["name"].split("/")[-1] / SPEC["revision"]
DIMENSION = 384
LIMIT = 512


class SearchError(RuntimeError):
    """Yerel arama için güvenilir bir girdi eksik."""


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def download():
    """Rehber veya sorgu almayan, yalnız model dosyalarını indiren kurulum adımı."""
    for name, expected in SPEC["files"].items():
        path = MODEL / name
        if path.is_file() and sha256(path) == expected:
            continue
        url = f"https://huggingface.co/{SPEC['name']}/resolve/{SPEC['revision']}/{name}"
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as folder:
            temp = Path(folder) / "download"
            with urlopen(url, timeout=180) as response, temp.open("wb") as stream:
                shutil.copyfileobj(response, stream)
            if sha256(temp) != expected:
                raise SearchError(f"Model dosyası doğrulanamadı: {name}")
            os.replace(temp, path)


def verify_model(path):
    for name, expected in SPEC["files"].items():
        file = path / name
        if not file.is_file() or sha256(file) != expected:
            raise SearchError(f"E5 dosyası eksik veya değişmiş: {name}. Modeli yeniden indirin.")


class LocalE5:
    def __init__(self):
        verify_model(MODEL)
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        import torch
        from sentence_transformers import SentenceTransformer

        torch.set_num_threads(min(4, torch.get_num_threads()))
        self.model = SentenceTransformer(str(MODEL), device="cpu", local_files_only=True,
                                         trust_remote_code=False)
        if (self.model.get_sentence_embedding_dimension() != DIMENSION
                or self.model.max_seq_length != LIMIT or self.model.tokenizer.model_max_length != LIMIT):
            raise SearchError("Model boyutu veya tokenizer sınırı beklenen değerle uyuşmuyor.")
        self.identity = {
            "name": SPEC["name"], "revision": SPEC["revision"], "dimension": DIMENSION,
            "token_limit": LIMIT, "weights_sha256": SPEC["files"]["model.safetensors"],
            "tokenizer_sha256": SPEC["files"]["tokenizer.json"],
            "versions": {p: version(p) for p in ("torch", "transformers", "tokenizers",
                                                  "sentence-transformers", "faiss-cpu", "numpy")},
        }

    def tokens(self, text):
        """Önek ve özel tokenlar dahil, kesilmemiş uzunluk."""
        return len(self.model.tokenizer(text, truncation=False, verbose=False)["input_ids"])

    def encode(self, inputs):
        if any(self.tokens(text) > LIMIT for text in inputs):
            raise SearchError("Önek ve özel tokenlarla 512 token sınırı aşıldı. Metin kesilmedi.")
        return self.model.encode(inputs, convert_to_numpy=True, show_progress_bar=False)


if __name__ == "__main__":
    download()
    verify_model(MODEL)
    print("Yerel E5 dosyaları doğrulandı.", SPEC["revision"])
