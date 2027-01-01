import json
import logging
import time
from datetime import UTC, datetime, timedelta

from oauthlib.oauth2 import OAuth2Error
from requests.exceptions import HTTPError, RequestException

from app.config import Config
from app.db import Database
from app.tesla_client import AuthFailed, read_data, select_vehicle, session

MINUTE = timedelta(minutes=1)
LIMIT = 400


def log(event, **fields):
    print(json.dumps({"ts": datetime.now(UTC).isoformat(), "event": event, **fields}),
          flush=True)


def mode_for(raw):
    drive = raw.get("drive_state") or {}
    if drive.get("shift_state") in ("D", "R", "N") or (drive.get("speed") or 0) > 0:
        return "DRIVING"
    if (raw.get("charge_state") or {}).get("charging_state") in ("Charging", "Starting"):
        return "CHARGING"
    return "PARKED"


def due(now, previous, minutes):
    return previous is None or now - previous >= minutes * MINUTE


class Poller:
    def __init__(self, config, db, connect=session):
        self.config = config
        self.db = db
        self.connect = connect
        self.client = self.vehicle = self.state = None
        self.resume_at = None
        self.delay = 5

    def tick(self, now):
        try:
            if self.resume_at and now < self.resume_at:
                return
            if self.client is None:
                self.client = self.connect(self.config, self.db)
            if not self.client.authorized:
                raise AuthFailed()
            if self.vehicle is None:
                vehicle = select_vehicle(self.client, self.config.vin)
                self.state = self.db.register(vehicle)
                self.vehicle = vehicle
                self.vehicle_id = vehicle["id"]
            if self.state.calls_day != now.date():
                self.state.calls_day = now.date()
                self.state.calls_today = 0
            self.poll(now)
        except (AuthFailed, OAuth2Error):
            self.auth_failed(now)
        except HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else None
            if status == 401:
                self.auth_failed(now)
            elif status == 408 and self.vehicle is not None:
                self.state.mode = "ASLEEP"
                self.state.last_state_at = now
                log("asleep", status=408)
            else:
                self.backoff(now, status)
        except RequestException:
            self.backoff(now)
        finally:
            if self.state is not None:
                self.db.save(self.vehicle_id, self.state)

    def auth_failed(self, now):
        self.resume_at = now + 60 * MINUTE
        if self.client is not None:
            self.client.close()
        self.client = self.vehicle = None
        log("auth_failed")
        self.db.alert("auth_failed", "Run scripts/login.py locally to renew access.")

    def backoff(self, now, status=None):
        self.resume_at = now + self.delay * MINUTE
        log("backoff", minutes=self.delay, status=status)
        self.delay = min(60, self.delay * 2)

    def count_call(self):
        # Reserve before dispatch so failures and restarts consume budget too.
        self.state.calls_today += 1
        self.db.save(self.vehicle_id, self.state)
        if self.state.calls_today == LIMIT:
            log("call_cap")
            self.db.alert("call_cap", "Daily polling limit reached.")

    def check(self, now):
        self.count_call()
        status = self.vehicle.get_vehicle_summary()["state"]
        self.state.last_state_at = now
        self.db.summary(self.vehicle_id, status)
        log("summary", state=status)
        if status != "online":
            self.state.mode = "ASLEEP"
            return False
        return True

    def read(self, now):
        self.count_call()
        raw = read_data(self.vehicle)
        self.db.data(self.vehicle_id, raw, now)
        self.state.last_read_at = now
        self.state.mode = mode_for(raw)
        log("data", mode=self.state.mode, calls_today=self.state.calls_today)

    def poll(self, now):
        state = self.state
        if state.calls_today >= LIMIT:
            if due(now, state.last_state_at, 30) and due(now, state.last_read_at, 30):
                self.check(now)
                self.delay = 5
            return

        if state.mode in ("ASLEEP", "PARKED"):
            if not due(now, state.last_state_at, 15):
                return
            if state.mode == "PARKED" and not due(now, state.last_read_at, 15):
                return
        elif state.mode in ("DRIVING", "CHARGING"):
            interval = 1 if state.mode == "DRIVING" else 5
            if due(now, state.last_read_at, interval):
                self.read(now)
                self.delay = 5
            return

        if not self.check(now):
            self.delay = 5
            return
        if state.mode == "PARKED" and not due(now, state.last_read_at, 30):
            self.delay = 5
            return
        if state.calls_today < LIMIT:
            state.mode = "ONLINE"
            self.read(now)
        self.delay = 5


def main():
    logging.disable(logging.CRITICAL)
    try:
        config = Config.from_env()
    except ValueError:
        log("invalid_configuration")
        return
    poller = Poller(config, Database(config.database_url))
    while True:
        started = time.monotonic()
        try:
            poller.tick(datetime.now(UTC))
        except Exception as exc:
            # Database and HTTP exception text may include private values.
            log("tick_failed", error=type(exc).__name__)
        time.sleep(max(0, 60 - (time.monotonic() - started)))


if __name__ == "__main__":
    main()
