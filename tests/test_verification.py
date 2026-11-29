"""Offline tests for the verification actions: "Re-check now" and the human reviewer decision."""

import json
from contextlib import contextmanager
from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend.app.api.verification as verification_api
from backend.app.ai.corroboration import apply_rules
from backend.app.ingestion.adapters.metar_adapter import parse_metar
from backend.app.ingestion.locations import find_location

WHEN = datetime(2026, 11, 29, 15, 0, tzinfo=timezone.utc)


class FakeResult:
    def __init__(self, row=None, scalar=None):
        self.row, self.scalar = row, scalar

    def mappings(self):
        return self

    def first(self):
        return self.row

    def scalar_one_or_none(self):
        return self.scalar


class FakeDb:
    """Just enough of the database for the verification routes (no Neon)."""

    def __init__(self, events):
        self.events = events          # event_id -> row
        self.verification = {}        # event_id -> evidence_summary

    def execute(self, query, params=None):
        sql, params = str(query), params or {}
        if "FROM events WHERE event_id" in sql:
            row = self.events.get(params["id"])
            return FakeResult(dict(row) if row else None)
        if "SELECT evidence_summary FROM verification" in sql:
            return FakeResult(scalar=self.verification.get(params["id"]))
        if "INSERT INTO verification" in sql:
            self.verification[params["event_id"]] = json.loads(params["summary"])
        if "DELETE FROM verification" in sql:
            self.verification.pop(params["id"], None)
        return FakeResult()

    @contextmanager
    def begin(self):
        yield self

    connect = begin


def event(event_id, status="unverified", reasons=None, city="Patna"):
    return {"event_id": event_id, "city": city, "event_type": "weather_observation", "title": "x",
            "severity": "medium", "verification_status": status, "credibility_score": 0.6,
            "risk_reasons": reasons or [], "event_timestamp": WHEN}


def client_for(db, monkeypatch, recheck=None):
    monkeypatch.setattr(verification_api, "engine", db)

    def update_assessment(connection, event_id, severity, status, confidence, reasons):
        db.events[event_id].update(verification_status=status, credibility_score=confidence, risk_reasons=reasons)

    def reassess_event(connection, event_id):
        status = db.events[event_id]["verification_status"]
        return {"status": status, "confidence": 0.7, "reasons": [], "roles": ["model", "station"],
                "checks": [{"check": "temperature", "agree": True}], "agree": [1], "disagree": []}

    monkeypatch.setattr(verification_api, "update_assessment", update_assessment)
    monkeypatch.setattr(verification_api, "reassess_event", reassess_event)
    monkeypatch.setattr(verification_api, "load_sources",
                        lambda c, i: [{"source_name": "METAR"}, {"source_name": "OPEN_METEO"}])
    if recheck:
        monkeypatch.setattr(verification_api, "recheck_city", recheck)
    app = FastAPI()
    app.include_router(verification_api.router)
    return TestClient(app)


# ---------------------------------------------------------------- re-check now
def test_recheck_returns_404_for_missing_event(monkeypatch):
    client = client_for(FakeDb({}), monkeypatch)
    response = client.post("/verify?event_id=999")
    assert response.status_code == 404


def test_recheck_fetches_fresh_data_and_reports_the_new_reading(monkeypatch):
    db = FakeDb({6: event(6), 7: event(7, status="corroborated")})
    asked = []

    def recheck(city):
        asked.append(city)
        return {"event_id": 7, "steps": [{"source": "OPEN_METEO", "saved": 1, "failures": []}]}

    body = client_for(db, monkeypatch, recheck).post("/verify?event_id=6").json()
    assert asked == ["Patna"]
    assert body["event_id"] == 7 and body["previous_event_id"] == 6 and body["fresh"] is True
    assert body["status"] == "corroborated"
    assert [s["label"] for s in body["sources"]] == ["Airport station", "Weather model"]
    assert body["agree"] == 1 and body["disagree"] == 0
    assert db.verification[7]["kind"] == "recheck"


# ---------------------------------------------------------------- reviewer decision
def test_reviewer_confirm_makes_it_verified_and_keeps_the_automatic_status(monkeypatch):
    db = FakeDb({6: event(6, status="needs_review")})
    client = client_for(db, monkeypatch)

    body = client.post("/verify/review", json={"event_id": 6, "decision": "confirm", "note": "local news"}).json()
    assert body["status"] == "verified"
    assert db.events[6]["risk_reasons"][-1] == "Reviewer: confirmed this really happened — local news"
    assert db.verification[6]["automatic_status"] == "needs_review"


def test_reviewer_false_alarm_then_undo_restores_the_automatic_status(monkeypatch):
    db = FakeDb({6: event(6, status="needs_review")})
    client = client_for(db, monkeypatch)

    assert client.post("/verify/review", json={"event_id": 6, "decision": "false_alarm"}).json()["status"] == "rejected"
    # Changing your mind keeps the ORIGINAL automatic status, not the first decision.
    client.post("/verify/review", json={"event_id": 6, "decision": "confirm"})
    assert db.verification[6]["automatic_status"] == "needs_review"

    body = client.post("/verify/review", json={"event_id": 6, "decision": "clear"}).json()
    assert body["status"] == "needs_review"
    assert not any(r.startswith("Reviewer: ") for r in db.events[6]["risk_reasons"])
    assert 6 not in db.verification


def test_reviewer_rejects_unknown_decisions(monkeypatch):
    client = client_for(FakeDb({6: event(6)}), monkeypatch)
    assert client.post("/verify/review", json={"event_id": 6, "decision": "maybe"}).status_code == 422


def test_automatic_checks_never_override_a_reviewer():
    disagree = {"roles": ["model", "station"], "labels": [], "checks": [], "agree": [],
                "disagree": [{"check": "rain", "a": "A", "b": "B", "a_value": "wet", "b_value": "dry", "unit": ""}],
                "radar_heavy_rain": False}
    assert apply_rules("rejected", "high", "weather_observation", 0.0, disagree)[0] == "rejected"
    assert apply_rules("verified", "high", "weather_observation", 1.0, disagree)[0] == "verified"


# ---------------------------------------------------------------- nearby airports
def test_city_uses_a_nearby_airport_and_records_the_distance():
    gurugram = find_location("Gurugram")
    assert gurugram["metar_icao"] == "VIDP"   # Delhi airport, 14 km away
    report = {"icaoId": "VIDP", "obsTime": int(WHEN.timestamp()), "temp": 18, "dewp": 10,
              "lat": 28.5665, "lon": 77.1031, "rawOb": "METAR VIDP 291500Z 00000KT 3000 HZ NSC 18/10 Q1018"}
    row = parse_metar(report, gurugram)
    assert row["location_name"] == "Gurugram"
    assert 12 <= row["raw"]["distance_km"] <= 16


def test_placeholder_station_position_falls_back_to_the_city():
    itanagar = find_location("Itanagar")
    report = {"icaoId": "VEHO", "obsTime": int(WHEN.timestamp()), "temp": 20, "dewp": 12,
              "lat": -99.99, "lon": -99.99, "rawOb": "METAR VEHO 291500Z 00000KT 9999 NSC 20/12 Q1015"}
    row = parse_metar(report, itanagar)
    assert (row["latitude"], row["longitude"]) == (itanagar["latitude"], itanagar["longitude"])
    assert row["raw"]["distance_km"] == 0


# ---------------------------------------------------------------- two independent measurements
def _src(name, readings, raw):
    return {"source_name": name, "raw_content": json.dumps({"readings": readings, "raw": raw})}


LEH_SOURCES = [
    _src("OPEN_METEO", {"temp_c": -0.2}, {"current": {"temperature_2m": -0.2, "relative_humidity_2m": 19, "wind_speed_10m": 3}, "rain_1h_mm": 0.0}),
    _src("METAR", {"temp_c": 0.0}, {"icao": "VILH", "dewpoint_c": -9, "wind_kmh": 4, "wx": ""}),
]


def test_hazard_measured_by_model_and_airport_is_verified():
    from backend.app.ai.corroboration import corroborate
    result = corroborate(LEH_SOURCES)
    assert result["confirmed_hazards"] == ["cold"]
    status, confidence, reasons = apply_rules("needs_review", "high", "cold_wave", None, result)
    assert status == "verified" and confidence == 0.85
    assert any("each measured cold-wave temperatures" in r for r in reasons)


def test_one_source_alone_does_not_verify_a_hazard():
    from backend.app.ai.corroboration import corroborate
    result = corroborate(LEH_SOURCES[:1])
    assert apply_rules("needs_review", "high", "cold_wave", None, result)[0] == "needs_review"


def test_reviewer_false_alarm_beats_two_measurements():
    from backend.app.ai.corroboration import corroborate
    assert apply_rules("rejected", "high", "cold_wave", 0.0, corroborate(LEH_SOURCES))[0] == "rejected"
