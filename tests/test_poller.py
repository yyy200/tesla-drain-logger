import json
from copy import copy
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import Mock

import pytest
from requests import HTTPError, Response

from app.config import Config
from app.db import State
from app.main import MINUTE, Poller, mode_for

START = datetime(2026, 1, 1, tzinfo=UTC)
DATA = json.loads((Path(__file__).parent / "fixtures/modes.json").read_text())


def error(code):
    response = Response()
    response.status_code = code
    return HTTPError(response=response)


class Vehicle(dict):
    def __init__(self):
        super().__init__(id=1, id_s="1")
        self.calls = []
        self.status = "asleep"
        self.payload = DATA["parked"]

    def get_vehicle_summary(self):
        self.calls.append("summary")
        if isinstance(self.status, Exception):
            raise self.status
        return {"state": self.status}

    def get_vehicle_data(self):
        assert self.status == "online"
        self.calls.append("data")
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload

    def sync_wake_up(self):
        pytest.fail("unexpected wake")


@pytest.fixture
def rig():
    car = Vehicle()
    client = Mock(authorized=True)
    client.vehicle_list.return_value = [car]
    db = Mock()
    db.register.side_effect = lambda vehicle: copy(db.saved)
    db.saved = State()
    def save(vehicle_id, state):
        db.saved = copy(state)
    db.save.side_effect = save
    config = Config("", "", "", None, None, 3)
    return Poller(config, db, lambda *_: client), car, db, client


def test_walk_and_restart(rig):
    p, car, db, _ = rig
    def tick(minute):
        p.tick(START + minute * MINUTE)

    tick(0)
    car.status = "offline"
    tick(15)
    car.status = "online"
    car.payload = DATA["driving"]
    tick(29)
    assert car.calls == ["summary", "summary"]
    tick(30)
    assert db.saved.mode == "DRIVING"
    car.payload = DATA["parked"]
    tick(31)
    assert db.saved.mode == "PARKED"
    p = Poller(p.config, db, p.connect)
    car.payload = DATA["charging"]
    for minute in range(32, 61):
        tick(minute)
    assert db.data.call_count == 2
    assert db.saved.last_state_at == START + 46 * MINUTE
    tick(61)
    assert db.saved.mode == "CHARGING"
    car.payload = DATA["complete"]
    tick(65)
    assert db.data.call_count == 3
    tick(66)
    assert db.saved.mode == "PARKED"
    assert car.calls == [
        "summary", "summary", "summary", "data", "data",
        "summary", "summary", "data", "data",
    ]
    assert db.data.call_count == 4
    assert db.summary.call_count == car.calls.count("summary")
    assert db.saved.calls_today == len(car.calls)


def test_cap_and_rollover(rig):
    p, car, db, _ = rig
    car.status = "online"
    db.saved = State(calls_day=START.date(), calls_today=399)
    for minute in range(31):
        p.tick(START + minute * MINUTE)
    assert car.calls == ["summary", "summary"]
    db.alert.assert_called_once()
    assert db.alert.call_args.args[0] == "call_cap"
    p.tick(START + 1440 * MINUTE)
    assert db.saved.calls_today == 2
    db.data.assert_called_once()


def test_unavailable(rig):
    p, car, db, _ = rig
    car.status = "online"
    car.payload = error(408)
    p.tick(START)
    p.tick(START + 14 * MINUTE)
    assert db.saved.mode == "ASLEEP"
    assert car.calls == ["summary", "data"]
    db.data.assert_not_called()


@pytest.mark.parametrize("authorized", [True, False])
def test_auth_waits_an_hour(rig, authorized):
    p, car, db, client = rig
    client.authorized = authorized
    car.status = error(401)
    p.tick(START)
    client.authorized = True
    car.status = "online"
    p.tick(START + 59 * MINUTE)
    db.alert.assert_called_once()
    assert db.alert.call_args.args[0] == "auth_failed"
    db.data.assert_not_called()
    p.tick(START + 60 * MINUTE)
    db.data.assert_called_once()


@pytest.mark.parametrize("code", [429, 503])
def test_backoff_and_recovery(rig, code):
    p, car, db, _ = rig
    car.status = "online"
    car.payload = error(code)
    elapsed = 0
    for delay in [5, 10, 20, 40, 60, 60]:
        p.tick(START + elapsed * MINUTE)
        elapsed += delay
        assert p.resume_at == START + elapsed * MINUTE
        count = len(car.calls)
        p.tick(p.resume_at - MINUTE)
        assert len(car.calls) == count
    car.payload = DATA["parked"]
    p.tick(p.resume_at)
    assert p.delay == 5
    assert db.saved.mode == "PARKED"


def test_drive_and_charge_signals():
    for gear in "DRN":
        assert mode_for({"drive_state": {"shift_state": gear}}) == "DRIVING"
    assert mode_for({"drive_state": {"speed": 1}}) == "DRIVING"
    assert mode_for({"charge_state": {"charging_state": "Charging"}}) == "CHARGING"


def test_limit_reached_by_data_read_survives_restart(rig):
    p, car, db, _ = rig
    db.saved = State(calls_day=START.date(), calls_today=398)
    car.status = "online"
    car.payload = DATA["driving"]
    p.tick(START)
    assert db.saved.calls_today == 400
    p = Poller(p.config, db, p.connect)
    for minute in range(1, 61):
        p.tick(START + minute * MINUTE)
    assert car.calls == ["summary", "data", "summary", "summary"]
    db.alert.assert_called_once()


def test_sleeps_during_parked_pause(rig):
    p, car, db, _ = rig
    car.status = "online"
    p.tick(START)
    car.status = "asleep"
    for minute in range(1, 46):
        p.tick(START + minute * MINUTE)
    assert car.calls == ["summary", "data", "summary", "summary", "summary"]
    assert db.saved.mode == "ASLEEP"
    assert db.saved.last_read_at == START

@pytest.mark.parametrize(("mode", "interval"), [("driving", 1), ("charging", 5)])
def test_active_reads_until_cap_then_only_half_hour_summaries(rig, mode, interval):
    p, car, db, _ = rig
    db.saved = State(calls_day=START.date(), calls_today=397)
    car.status = "online"
    car.payload = DATA[mode]
    p.tick(START)
    p = Poller(p.config, db, p.connect)
    for minute in range(1, interval):
        p.tick(START + minute * MINUTE)
    assert car.calls == ["summary", "data"]
    p.tick(START + interval * MINUTE)
    assert db.saved.calls_today == 400
    assert car.calls == ["summary", "data", "data"]
    for minute in range(1, 61):
        p.tick(START + (interval + minute) * MINUTE)
        assert car.calls[3:] == ["summary"] * (minute // 30)
    db.alert.assert_called_once()
