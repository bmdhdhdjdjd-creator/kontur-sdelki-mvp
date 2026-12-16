"""Local API for evaluating and recording synthetic screening results."""

import hashlib
import json
import os
from pathlib import Path
from typing import Literal
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

CATALOG = Path(__file__).resolve().parents[1] / "docs" / "rules.json"
GROUPS = json.loads(CATALOG.read_text(encoding="utf-8"))
# Changing expiry or signal semantics requires a new policy version.
MAX_AGE_HOURS = 24
RULE_VERSION = hashlib.sha256(
    CATALOG.read_bytes() + f'|manual-v2|max_age={MAX_AGE_HOURS}'.encode()
).hexdigest()
for group in GROUPS:
    for rule in group['rules']:
        rule.update(category=group['id'], version=RULE_VERSION, max_age_hours=MAX_AGE_HOURS,
                    condition='Ручная отметка «Есть сигнал» сохраняется до обоснованного закрытия.')
RULES = {rule["id"]: rule for group in GROUPS for rule in group["rules"]}

app = FastAPI(title="Контур сделки — учебный API", version="0.1.0")


class Screening(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stage: int = Field(strict=True, ge=0, le=2)
    answers: dict[str, Literal["unknown", "ok", "risk", "na"]] = Field(max_length=len(RULES))


def evaluate(screening: Screening) -> dict:
    eligible = [rule for rule in RULES.values() if rule["stage"] <= screening.stage]
    eligible_ids = {rule["id"] for rule in eligible}
    if screening.answers.keys() - eligible_ids:
        raise HTTPException(422, "В ответах есть правило, недоступное на этом этапе.")
    if any(value == "na" and not RULES[key].get("allow_na") for key, value in screening.answers.items()):
        raise HTTPException(422, "Обязательное правило нельзя отметить как неприменимое.")
    missing = [rule["id"] for rule in eligible if screening.answers.get(rule["id"], "unknown") == "unknown"]
    signals = [rule for rule in eligible if screening.answers.get(rule["id"]) == "risk"]
    signals.sort(key=lambda rule: not rule["critical"])

    if any(rule["critical"] for rule in signals):
        outcome = "pause"
    elif signals:
        outcome = "review"
    elif missing:
        outcome = "incomplete"
    else:
        outcome = "continue"

    return {
        "outcome": outcome,
        "checked": len(eligible) - len(missing),
        "total": len(eligible),
        "missing": missing,
        "signals": signals,
    }


@app.get("/api/rules")
def rules() -> list[dict]:
    return GROUPS


@app.post("/api/assessment")
def assessment(screening: Screening) -> dict:
    return evaluate(screening)


@app.post("/api/snapshots", status_code=201)
def snapshot(screening: Screening) -> dict:
    result = evaluate(screening)
    database_url = os.environ.get("KONTUR_DATABASE_URL")
    if not database_url:
        raise HTTPException(503, "Настройте локальный PostgreSQL для сохранения заключений.")

    snapshot_id = uuid4()
    try:
        with psycopg.connect(database_url, connect_timeout=3) as connection:
            connection.execute(
                "INSERT INTO demo_snapshots (id, stage, answers, conclusion) VALUES (%s, %s, %s, %s)",
                (snapshot_id, screening.stage, Jsonb(screening.answers), Jsonb(result)),
            )
    except psycopg.Error as error:
        raise HTTPException(503, "Хранилище учебных заключений недоступно.") from error

    return {"id": str(snapshot_id), **result}
