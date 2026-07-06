"""FastAPI backend wrapping a local Ollama server. gemma4:e2b generates,
qwen2.5:1.5b judges. All results log to results/query_log.csv."""

import csv
import os
import re
import time
import uuid
from pathlib import Path

import requests
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

OLLAMA_URL = "http://localhost:11434/api/generate"
RESULTS_DIR = Path(__file__).parent.parent / "results"
QUERY_LOG_PATH = RESULTS_DIR / "query_log.csv"

GENERATOR_MODEL = "gemma4:e2b"
JUDGE_MODEL = "qwen2.5:1.5b"

LOG_FIELDS = ["id", "model", "prompt", "response", "latency", "tps", "quality", "quality_note"]

JUDGE_PROMPT_TEMPLATE = """You are grading the quality of an AI assistant's answer.

User's prompt: {prompt}

Assistant's response: {response}

Rate the response's accuracy and helpfulness on a scale of 1 to 5, where:
5 = fully correct, accurate, and clearly written
3 = partially correct or unclear
1 = incorrect, hallucinated, or unhelpful

Reply in EXACTLY this format and nothing else:
Score: <1-5>
Reason: <one short sentence>"""

app = FastAPI(title="Local LLM Backend")


class PromptRequest(BaseModel):
    prompt: str


class GenerateResponse(BaseModel):
    id: str
    response: str
    model: str
    latency: float
    tps: float | None = None
    quality: int | None = None
    quality_note: str | None = None


class QualityUpdate(BaseModel):
    id: str
    quality: int
    quality_note: str


@app.get("/health")
def health():
    return {"status": "ok"}


def _judge(prompt: str, response_text: str) -> tuple[int | None, str | None]:
    try:
        resp = requests.post(
            OLLAMA_URL,
            json={
                "model": JUDGE_MODEL,
                "prompt": JUDGE_PROMPT_TEMPLATE.format(prompt=prompt, response=response_text),
                "stream": False,
                "options": {"num_predict": 60, "temperature": 0.0},
            },
            timeout=60,
        )
        resp.raise_for_status()
        text = resp.json().get("response", "")
    except Exception:
        return None, None

    score_match = re.search(r"Score:\s*([1-5])", text)
    reason_match = re.search(r"Reason:\s*(.+)", text)
    return (
        int(score_match.group(1)) if score_match else None,
        reason_match.group(1).strip() if reason_match else None,
    )


def _append_log(row: dict):
    RESULTS_DIR.mkdir(exist_ok=True)
    for _ in range(5):
        try:
            file_exists = QUERY_LOG_PATH.exists()
            with open(QUERY_LOG_PATH, "a", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=LOG_FIELDS, extrasaction="ignore")
                if not file_exists:
                    writer.writeheader()
                writer.writerow(row)
            return
        except PermissionError:
            time.sleep(0.2)
        except Exception:
            return


@app.post("/generate", response_model=GenerateResponse)
def generate(req: PromptRequest):
    start = time.time()
    try:
        resp = requests.post(
            OLLAMA_URL,
            json={"model": GENERATOR_MODEL, "prompt": req.prompt, "stream": False},
            timeout=120,
        )
        resp.raise_for_status()
    except requests.exceptions.ConnectionError:
        raise HTTPException(
            status_code=503,
            detail=f"Could not reach Ollama. Is 'ollama serve' running and has '{GENERATOR_MODEL}' been pulled?",
        )
    except requests.exceptions.Timeout:
        raise HTTPException(status_code=504, detail="Ollama took too long to respond.")

    latency = round(time.time() - start, 2)
    data = resp.json()
    response_text = data.get("response", "")

    completion_tokens = data.get("eval_count")
    eval_duration_ns = data.get("eval_duration")
    tps = round(completion_tokens / (eval_duration_ns / 1e9), 2) if completion_tokens and eval_duration_ns else None

    # Judged after latency/tps are captured, so grading time never pollutes those numbers.
    quality, quality_note = _judge(req.prompt, response_text)

    log_id = str(uuid.uuid4())
    _append_log({
        "id": log_id,
        "model": GENERATOR_MODEL,
        "prompt": req.prompt.replace("\n", " ").strip(),
        "response": response_text.replace("\n", " ").strip(),
        "latency": latency,
        "tps": tps,
        "quality": quality if quality is not None else "",
        "quality_note": quality_note or "",
    })

    return GenerateResponse(
        id=log_id, response=response_text, model=GENERATOR_MODEL,
        latency=latency, tps=tps, quality=quality, quality_note=quality_note,
    )


@app.post("/quality")
def update_quality(update: QualityUpdate):
    if not QUERY_LOG_PATH.exists():
        raise HTTPException(status_code=404, detail="No query log exists yet.")

    with open(QUERY_LOG_PATH, "r", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    match = next((r for r in rows if r["id"] == update.id), None)
    if match is None:
        raise HTTPException(status_code=404, detail=f"No log entry found with id {update.id}")

    match["quality"] = update.quality
    match["quality_note"] = update.quality_note

    tmp_path = QUERY_LOG_PATH.with_suffix(".tmp")
    for _ in range(5):
        try:
            with open(tmp_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=LOG_FIELDS, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(rows)
            os.replace(tmp_path, QUERY_LOG_PATH)
            return {"status": "ok", "id": update.id}
        except PermissionError:
            time.sleep(0.2)

    raise HTTPException(status_code=500, detail="Could not write query_log.csv -- likely open in another program.")


@app.get("/log")
def get_log():
    if not QUERY_LOG_PATH.exists():
        return {"rows": []}
    with open(QUERY_LOG_PATH, "r", newline="", encoding="utf-8") as f:
        return {"rows": list(csv.DictReader(f))}
