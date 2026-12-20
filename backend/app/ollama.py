"""Yalnız doğrulanmış yerel Ollama etiketine bağlanan istemci."""

import json
import os
import re
from http.client import HTTPConnection, HTTPException

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from typing import Literal

from .guides import _unique_keys

MODEL = "qwen3:4b-instruct"
DIGEST = "0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0"
OPTIONS = {"temperature": 0, "seed": 42, "num_ctx": 4096, "num_predict": 512}


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    document_id: str
    source_ids: list[str] = Field(min_length=1)


class Generation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    status: Literal["answered", "insufficient"]
    citations: list[Citation] = Field(max_length=3)
    advice: str = Field(min_length=1, max_length=220)


class ModelError(Exception):
    """Yalnız sabit hata kodunu dışarı taşı."""


def request(path, payload=None):
    # HTTPConnection ortam proxy'si kullanmaz ve yönlendirmeleri takip etmez.
    conn = HTTPConnection("127.0.0.1", 11435, timeout=90 if payload else 4)
    try:
        body = json.dumps(payload, ensure_ascii=False).encode() if payload else None
        conn.request("POST" if payload else "GET", path, body, {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise ModelError("model_missing" if response.status == 404 else "model_unavailable")
        raw = response.read(1_048_577)
        if len(raw) > 1_048_576:
            raise ModelError("invalid_response")
        result = json.loads(raw, object_pairs_hook=_unique_keys)
        if not isinstance(result, dict):
            raise ModelError("invalid_response")
        return result
    except TimeoutError as exc:
        raise ModelError("timeout") from exc
    except (OSError, HTTPException) as exc:
        raise ModelError("model_unavailable") from exc
    except (ValueError, RecursionError) as exc:
        raise ModelError("invalid_response") from exc
    finally:
        conn.close()


def advisor_model():
    name = os.getenv("SEMSIYE_MODEL", MODEL)
    digest = os.getenv("SEMSIYE_DIGEST", DIGEST if name == MODEL else "")
    if (not re.fullmatch(r"[a-z0-9][a-z0-9._-]*:[a-z0-9][a-z0-9._-]*", name)
            or "cloud" in name or not re.fullmatch("[0-9a-f]{64}", digest)):
        raise ModelError("model_missing")
    return name, digest


def generate_raw(messages, *, output_type=Generation, model=MODEL, digest=DIGEST):
    """Deney kaydı için ayrıştırma öncesi yerel yanıtı döndür."""
    models = request("/api/tags").get("models")
    if not isinstance(models, list):
        raise ModelError("invalid_response")
    if not any(isinstance(m, dict) and m.get("name") == model and m.get("digest") == digest
               and not m.get("remote_host") and not m.get("remote_model") for m in models):
        raise ModelError("model_missing")
    return request("/api/chat", {
        "model": model, "stream": False, "messages": messages, "options": OPTIONS,
        "format": output_type.model_json_schema(), "keep_alive": "5m",
    })


def parse_generation(result, *, output_type=Generation, model=MODEL):
    if (result.get("model") != model or result.get("done") is not True
            or result.get("done_reason") != "stop"):
        raise ModelError("invalid_response")
    try:
        content = result["message"]["content"]
        output = output_type.model_validate(json.loads(content, object_pairs_hook=_unique_keys))
    except (KeyError, TypeError, ValidationError, ValueError, RecursionError) as exc:
        raise ModelError("invalid_response") from exc
    return output, telemetry(result)


def telemetry(result):
    return {k: result[k] for k in ("prompt_eval_count", "eval_count", "eval_duration",
                                     "load_duration", "total_duration")
               if type(result.get(k)) is int and result[k] >= 0}


def generate(messages):
    model, digest = advisor_model()
    return parse_generation(generate_raw(messages, model=model, digest=digest), model=model)
