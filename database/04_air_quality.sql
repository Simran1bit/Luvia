-- Air quality per city (Open-Meteo Air Quality / CAMS model, India's CPCB AQI).
-- Kept separate from `events` on purpose: air quality is shown beside the
-- weather, it does not change weather severity or verification.
-- Idempotent: safe to run more than once.

CREATE TABLE IF NOT EXISTS air_quality (
    aq_id BIGSERIAL PRIMARY KEY,

    city VARCHAR(100) NOT NULL,
    state VARCHAR(100),
    latitude DOUBLE PRECISION NOT NULL,
    longitude DOUBLE PRECISION NOT NULL,

    observed_at TIMESTAMPTZ NOT NULL,           -- the model hour the values describe

    aqi INTEGER,                                -- CPCB National AQI (0-500)
    category VARCHAR(20),                       -- Good / Satisfactory / Moderate / Poor / Very Poor / Severe
    dominant VARCHAR(10),                       -- pollutant with the highest sub-index

    -- CPCB averaging: 24-h means for PM2.5, PM10, NO2, SO2; highest 8-h mean for O3, CO
    pm2_5 NUMERIC(7,1),                         -- ug/m3
    pm10 NUMERIC(7,1),
    no2 NUMERIC(7,1),
    so2 NUMERIC(7,1),
    o3 NUMERIC(7,1),
    co NUMERIC(7,2),                            -- mg/m3

    pm2_5_now NUMERIC(7,1),                     -- current hourly value, for display
    pm10_now NUMERIC(7,1),

    source VARCHAR(30) NOT NULL DEFAULT 'OPEN_METEO_AQ',
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT uq_air_quality_city_time UNIQUE (city, observed_at)
);

CREATE INDEX IF NOT EXISTS idx_air_quality_observed ON air_quality (observed_at);
