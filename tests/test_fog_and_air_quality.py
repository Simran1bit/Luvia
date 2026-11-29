"""Offline tests for the fog hazard (airport visibility) and the CPCB air-quality index."""

from backend.app.ai.severity import ImdAlert, classify_readings, decide
from backend.app.ingestion.adapters.air_quality_adapter import category, compute_aqi, sub_index
from backend.app.ingestion.adapters.metar_adapter import fog_reading, parse_metar, visibility_m
from backend.app.ingestion.live_pipeline import assess

# Real report: Amritsar airport, 29 Nov 2026 00:00 IST, during an IMD orange fog warning.
AMRITSAR_FOG = {
    "icaoId": "VIAR", "obsTime": 1764354600, "temp": 13, "dewp": 12, "wdir": "VRB", "wspd": 1,
    "visib": 0.31, "wxString": "BCFG",
    "rawOb": "METAR VIAR 281830Z VRB01KT 0500 R34/P2000 R16/0350 BCFG NSC 13/12 Q1023 NOSIG",
    "lat": 31.71, "lon": 74.8, "name": "Amritsar/Jee Intl",
}
AMRITSAR = {"location_name": "Amritsar", "state": "Punjab", "latitude": 31.634, "longitude": 74.8723,
            "imd_district": "AMRITSAR", "metar_icao": "VIAR"}


# ---------------------------------------------------------------- visibility
def test_visibility_read_in_metres_from_raw_report():
    assert visibility_m(AMRITSAR_FOG) == 500
    assert visibility_m({"rawOb": "METAR VIDP 290000Z 00000KT 9999 NSC 15/10 Q1018"}) == 10000
    assert visibility_m({"rawOb": "METAR VABB 290000Z 27005KT CAVOK 28/20 Q1012"}) == 10000


def test_visibility_falls_back_to_miles():
    assert visibility_m({"rawOb": "", "visib": "6+"}) == 10000
    assert visibility_m({"rawOb": "", "visib": 0.5}) == 805


def test_rain_is_not_mistaken_for_fog():
    # Kochi, 800 m in a thunderstorm: low visibility, but not fog.
    report = {"rawOb": "METAR VOCI 281730Z 35005KT 0800 +TSRA SCT012 25/24 Q1015", "wxString": "+TSRA"}
    assert fog_reading(report) == (None, None)
    assert fog_reading(AMRITSAR_FOG) == (500, "patches of fog")


# ---------------------------------------------------------------- fog severity (IMD fog categories)
def test_fog_thresholds():
    def fog(v):
        return [h.severity for h in classify_readings({"visibility_m": v}) if h.family == "fog"]
    assert fog(600) == []            # shallow fog: not a hazard
    assert fog(500) == ["medium"]    # moderate fog
    assert fog(150) == ["high"]      # dense fog
    assert fog(40) == ["critical"]   # very dense fog


def test_imd_fog_warning_plus_airport_fog_is_verified():
    readings = {"visibility_m": 500, "visibility_cause": "patches of fog", "temp_c": 13}
    alert = ImdAlert(district="Amritsar", color_code=3, families={"fog"}, types=["Fog"])
    decision = decide(readings, alert)
    assert decision.status == "verified"
    assert any("visibility 500 m" in r for r in decision.reasons)


def test_metar_fog_becomes_a_verified_fog_event():
    row = parse_metar(AMRITSAR_FOG, AMRITSAR)
    assert row["readings"]["visibility_m"] == 500
    index = {"amritsar": ImdAlert(district="Amritsar", color_code=3, families={"fog"}, types=["Fog"])}
    event = assess(row, index)
    assert event["event_type"] == "fog"
    assert event["title"].startswith("Fog / low visibility")
    assert event["verification_status"] == "verified"


# ---------------------------------------------------------------- CPCB AQI
def test_cpcb_sub_index_breakpoints():
    assert sub_index("pm2_5", 30) == 50
    assert sub_index("pm2_5", 60) == 100
    assert sub_index("pm2_5", 100) == 233      # Poor band 91-120 -> 201-300
    assert sub_index("pm10", 100) == 100
    assert sub_index("pm2_5", 999) == 500
    assert category(233) == "Poor" and category(50) == "Good" and category(450) == "Severe"


def test_compute_aqi_uses_24h_means_and_worst_pollutant():
    times = [f"2026-11-29T{h:02d}:00" for h in range(24)]
    hourly = {
        "time": times,
        "pm2_5": [100.0] * 24, "pm10": [100.0] * 24, "nitrogen_dioxide": [20.0] * 24,
        "sulphur_dioxide": [5.0] * 24, "ozone": [30.0] * 24, "carbon_monoxide": [500.0] * 24,
    }
    result = compute_aqi(hourly, "2026-11-29T23:00")
    assert result["aqi"] == 233 and result["category"] == "Poor" and result["dominant"] == "PM2.5"


def test_compute_aqi_needs_enough_data():
    hourly = {"time": [f"2026-11-29T{h:02d}:00" for h in range(24)], "pm2_5": [100.0] * 10 + [None] * 14}
    assert compute_aqi(hourly, "2026-11-29T23:00")["aqi"] is None
