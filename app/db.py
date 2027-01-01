from dataclasses import dataclass
from datetime import UTC, date, datetime

import psycopg
from psycopg.types.json import Jsonb


@dataclass
class State:
    mode: str = "ASLEEP"
    last_read_at: datetime | None = None
    last_state_at: datetime | None = None
    calls_day: date | None = None
    calls_today: int = 0


FIELDS = {
    "charge_state": ("battery_level", "usable_battery_level", "battery_range",
                     "est_battery_range", "ideal_battery_range", "charging_state",
                     "charge_energy_added", "charge_limit_soc", "charger_power"),
    "drive_state": ("shift_state", "speed", "latitude", "longitude"),
    "vehicle_state": ("odometer", "sentry_mode", "locked", "car_version"),
    "climate_state": ("outside_temp", "inside_temp", "is_climate_on"),
}


def sample(raw, now):
    values = {key: (raw.get(group) or {}).get(key)
              for group, keys in FIELDS.items() for key in keys}
    ms = (raw.get("charge_state") or {}).get("timestamp")
    values["ts"] = now if ms is None else datetime.fromtimestamp(ms / 1000, UTC)
    values["raw"] = Jsonb(raw)
    return values


class Database:
    def __init__(self, url):
        self.url = url
        self.conn = None

    def execute(self, query, params=()):
        if self.conn is None or self.conn.closed:
            self.conn = psycopg.connect(self.url, autocommit=True, connect_timeout=20,
                                        prepare_threshold=None)
        return self.conn.execute(query, params)

    def load_cache(self):
        row = self.execute("SELECT cache FROM tesla_token_cache WHERE id = 1").fetchone()
        return row[0] if row else {}

    def dump_cache(self, cache):
        self.execute("""
            INSERT INTO tesla_token_cache (id, cache) VALUES (1, %s)
            ON CONFLICT (id) DO UPDATE SET cache = excluded.cache, updated_at = now()
        """, (Jsonb(cache),))

    def register(self, vehicle):
        self.execute("""
            INSERT INTO vehicles (id, vin, display_name) VALUES (%s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET vin = excluded.vin,
                                           display_name = excluded.display_name
        """, (vehicle["id"], vehicle["vin"], vehicle.get("display_name")))
        row = self.execute("""
            SELECT mode, last_read_at, last_state_at, calls_day, calls_today
            FROM poller_state WHERE vehicle_id = %s
        """, (vehicle["id"],)).fetchone()
        return State(*row) if row else State()

    def save(self, vehicle_id, state):
        self.execute("""
            INSERT INTO poller_state
                (vehicle_id, mode, last_read_at, last_state_at, calls_day, calls_today)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (vehicle_id) DO UPDATE SET
                mode = excluded.mode, last_read_at = excluded.last_read_at,
                last_state_at = excluded.last_state_at, calls_day = excluded.calls_day,
                calls_today = excluded.calls_today, heartbeat_at = now()
        """, (vehicle_id, state.mode, state.last_read_at, state.last_state_at,
              state.calls_day, state.calls_today))

    def summary(self, vehicle_id, status):
        self.execute("INSERT INTO state_samples (vehicle_id, state) VALUES (%s, %s)",
                     (vehicle_id, status))

    def data(self, vehicle_id, raw, now):
        values = sample(raw, now)
        # Column names come exclusively from the fixed mapping above.
        columns = ", ".join(values)
        placeholders = ", ".join(["%s"] * len(values))
        self.execute(f"INSERT INTO data_samples (vehicle_id, {columns}) "
                     f"VALUES (%s, {placeholders})", (vehicle_id, *values.values()))

    def alert(self, kind, message):
        self.execute("INSERT INTO alerts (kind, message) VALUES (%s, %s)", (kind, message))
