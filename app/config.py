import os
from dataclasses import dataclass


@dataclass(frozen=True, repr=False)
class Config:
    email: str
    database_url: str
    vin: str
    home_lat: float | None
    home_lon: float | None
    alert_drain_pct_per_day: float

    @classmethod
    def from_env(cls):
        def coordinate(name):
            value = os.getenv(name, "").strip()
            return float(value) if value else None

        email = os.getenv("TESLA_EMAIL", "").strip()
        url = os.getenv("DATABASE_URL", "").strip()
        if not email or not url:
            raise ValueError("TESLA_EMAIL and DATABASE_URL are required")
        return cls(email, url, os.getenv("VEHICLE_VIN", "").strip(),
                   coordinate("HOME_LAT"), coordinate("HOME_LON"),
                   float(os.getenv("ALERT_DRAIN_PCT_PER_DAY") or 3))
