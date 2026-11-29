"""Verification actions for one event.

POST /verify?event_id=N         "Re-check now": fetch FRESH data for the event's city
                                from every source (Open-Meteo model, the airport's METAR,
                                the nearest IMD radar), store it, and cross-check the
                                city's newest reading again (backend/app/ai/corroboration.py).
POST /verify/review              A human decision on an event: "confirm" (it really
                                happened -> verified) or "false_alarm" (-> rejected),
                                with an optional note. Automatic checks never undo it.

Both write the current assessment to the ``verification`` table.
"""

import json

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text

from backend.app.database import engine
from backend.app.ingestion.live_pipeline import recheck_city
from backend.app.services.event_persistence import load_sources, reassess_event, update_assessment

router = APIRouter(prefix="/verify", tags=["Verification"])

ROLE_NAMES = {"OPEN_METEO": "Weather model", "METAR": "Airport station", "IMD_STATION": "IMD station",
              "IMD_RADAR": "IMD radar"}
REVIEW_PREFIX = "Reviewer: "


def _float(value):
    return None if value is None else float(value)


def _event(connection, event_id: int):
    event = connection.execute(
        text("""
            SELECT event_id, city, event_type, title, severity, verification_status,
                   credibility_score, risk_reasons, event_timestamp
            FROM events WHERE event_id = :id
        """),
        {"id": event_id},
    ).mappings().first()
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")
    return event


def _save_verification(connection, event_id, status, confidence, summary):
    connection.execute(
        text("""
            INSERT INTO verification (event_id, corroboration_score, final_score, status, evidence_summary)
            VALUES (:event_id, :corroboration, :final, :status, CAST(:summary AS JSONB))
            ON CONFLICT (event_id) DO UPDATE SET
                corroboration_score = EXCLUDED.corroboration_score,
                final_score = EXCLUDED.final_score,
                status = EXCLUDED.status,
                evidence_summary = EXCLUDED.evidence_summary,
                verified_at = CURRENT_TIMESTAMP
        """),
        {
            "event_id": event_id,
            "corroboration": min(len(summary.get("sources", [])) / 3, 1.0),
            "final": confidence,
            "status": status,
            "summary": json.dumps(summary, default=str),
        },
    )


@router.post("")
def recheck_event(event_id: int):
    """Re-check the event's city with fresh data from every source."""
    with engine.connect() as connection:
        event = _event(connection, event_id)
    if not event["city"]:
        raise HTTPException(status_code=422, detail="This event has no city to re-check")

    try:
        result = recheck_city(event["city"])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    new_id = result["event_id"] or event_id
    with engine.begin() as connection:
        assessment = reassess_event(connection, new_id)
        current = _event(connection, new_id)
        sources = sorted({s["source_name"] for s in load_sources(connection, new_id)})
        summary = {
            "kind": "recheck",
            "sources": sources,
            "checks": assessment["checks"],
            "fetch": [{k: v for k, v in step.items() if k != "failures"} | {"errors": len(step.get("failures", []))}
                      for step in result["steps"]],
        }
        _save_verification(connection, new_id, current["verification_status"],
                           assessment["confidence"], summary)

    return {
        "event_id": new_id,
        "previous_event_id": event_id,
        "fresh": result["event_id"] is not None and result["event_id"] != event_id,
        "observed_at": current["event_timestamp"],
        "status": current["verification_status"],
        "severity": current["severity"],
        "confidence": assessment["confidence"],
        "sources": [{"name": s, "label": ROLE_NAMES.get(s, s)} for s in sources],
        "checks": assessment["checks"],
        "agree": len(assessment["agree"]),
        "disagree": len(assessment["disagree"]),
        "reasons": assessment["reasons"],
    }


class Review(BaseModel):
    event_id: int
    decision: str = Field(pattern="^(confirm|false_alarm|clear)$")
    note: str | None = Field(default=None, max_length=300)


@router.post("/review")
def review_event(review: Review):
    """Save a human decision. ``clear`` removes it and lets the automatic checks decide again."""
    note = (review.note or "").strip()
    with engine.begin() as connection:
        event = _event(connection, review.event_id)
        reasons = [r for r in (event["risk_reasons"] or []) if not str(r).startswith(REVIEW_PREFIX)]
        # The automatic status before any human decision, so "clear" can restore it.
        earlier = connection.execute(
            text("SELECT evidence_summary FROM verification WHERE event_id = :id"), {"id": review.event_id}
        ).scalar_one_or_none() or {}
        if isinstance(earlier, str):
            earlier = json.loads(earlier)
        automatic = (earlier.get("automatic_status") if earlier.get("kind") == "human_review"
                     else event["verification_status"]) or "unverified"

        if review.decision == "clear":
            # Back to the automatic verdict: drop the human status and re-run the checks.
            update_assessment(connection, review.event_id, event["severity"], automatic,
                              _float(earlier.get("automatic_confidence", event["credibility_score"])), reasons)
            connection.execute(text("DELETE FROM verification WHERE event_id = :id"), {"id": review.event_id})
            assessment = reassess_event(connection, review.event_id)
            return {"event_id": review.event_id, "status": assessment["status"], "review": None}

        status = "verified" if review.decision == "confirm" else "rejected"
        text_ = ("confirmed this really happened" if status == "verified" else "marked this as a false alarm")
        reasons.append(f"{REVIEW_PREFIX}{text_}{f' — {note}' if note else ''}")
        confidence = 1.0 if status == "verified" else 0.0
        update_assessment(connection, review.event_id, event["severity"], status, confidence, reasons)
        sources = sorted({s["source_name"] for s in load_sources(connection, review.event_id)})
        _save_verification(connection, review.event_id, status, confidence, {
            "kind": "human_review", "decision": review.decision, "note": note or None, "sources": sources,
            "automatic_status": automatic,
            "automatic_confidence": _float(earlier.get("automatic_confidence") if earlier.get("kind") == "human_review"
                                           else event["credibility_score"]),
        })

    return {"event_id": review.event_id, "status": status,
            "review": {"decision": review.decision, "note": note or None}}
