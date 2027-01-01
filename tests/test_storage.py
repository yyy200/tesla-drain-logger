from datetime import UTC, datetime
from unittest.mock import Mock

import pytest
import teslapy

from app.config import Config
from app.db import Database, sample
from app.tesla_client import AuthFailed, read_data, select_vehicle, session


def test_config(monkeypatch):
    monkeypatch.setenv("TESLA_EMAIL", "test@example.invalid")
    monkeypatch.setenv("DATABASE_URL", "unused")
    for name in ("VEHICLE_VIN", "HOME_LAT", "HOME_LON", "ALERT_DRAIN_PCT_PER_DAY"):
        monkeypatch.setenv(name, "")
    config = Config.from_env()
    assert not config.vin
    assert config.home_lat is config.home_lon is None
    assert config.alert_drain_pct_per_day == 3


def test_missing_fields_and_utc():
    now = datetime.now(UTC)
    raw = {"charge_state": {"timestamp": 1704067200123, "battery_range": 180.5},
           "drive_state": None, "extra": True}
    row = sample(raw, now)
    assert row["ts"] == datetime(2024, 1, 1, microsecond=123000, tzinfo=UTC)
    assert row["raw"].obj == raw
    assert row["battery_range"] == 180.5
    assert row["speed"] is row["latitude"] is row["battery_level"] is None
    assert sample({}, now)["ts"] == now


def test_empty_cache_cannot_initiate_login():
    db = Database("unused")
    db.execute = Mock()
    db.execute.return_value.fetchone.return_value = None
    with session(Config("test@example.invalid", "", "", None, None, 3), db) as client:
        assert client.timeout == 20
        assert client.get_adapter("https://").max_retries.total == 2
        with pytest.raises(AuthFailed):
            select_vehicle(client, "")


def test_pinned_client_reads_without_stale_fields_or_commands():
    api = Mock()
    api.api.side_effect = [
        {"response": []},  # TeslaPy constructor requests order metadata
        {"response": {"id_s": "1", "charge_state": {"battery_level": 75}}},
    ]
    car = teslapy.Vehicle({"id_s": "1", "drive_state": {"speed": 30}}, api)
    assert read_data(car) == {"id_s": "1", "charge_state": {"battery_level": 75}}
    assert [call.args[0] for call in api.api.call_args_list] == [
        "VEHICLE_ORDER_LIST", "VEHICLE_DATA"
    ]
