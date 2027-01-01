# Tesla drain logger

Milestone 1 records vehicle state and battery samples in Supabase. The worker uses TeslaPy's unofficial Owner API. It issues no vehicle commands. Session calculations and the NEXUS card belong to later milestones.

## Set up Postgres

1. Create a **free** Supabase project named `tesla-logger`. In the SQL editor, run [001_schema.sql](sql/001_schema.sql), [002_views.sql](sql/002_views.sql), then [004_heartbeat.sql](sql/004_heartbeat.sql) once each. The last migration lets idle ticks update the heartbeat independently of vehicle reads. Save `003_nexus_role.sql` for NEXUS.
2. Copy the project's Postgres session pooler URI into the private configuration below. Use the direct database credentials for the worker. Percent-encode special characters in the password.
3. Keep database access private. The database contains the authorization cache, vehicle identifiers and raw data that may include location.

## Sign in locally

On your own computer with Python 3.12 and a browser, work from the repository root in a private terminal.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
chmod 600 .env
```

Edit `.env` privately. Set `TESLA_EMAIL` and `DATABASE_URL`. Leave `VEHICLE_VIN` empty for the first car or set it to select one. Leave both home coordinates empty unless you want home detection later. The default daily drain threshold is 3%. Use shell-safe values with single quotes where needed.

```sh
(set -a && . ./.env && python scripts/login.py)
```

Sign in only in Tesla's browser page. Paste the final redirect into the hidden local prompt. Never share the redirect or credentials. The script stores authorization in Postgres. Repeat this step if authorization is revoked. The worker reloads the cache after its one-hour cooldown.

## Run on the home Ubuntu laptop

Keep the laptop plugged in and connected to Wi-Fi. Install Docker Engine with Compose. Put the same private configuration in a mode-600 `.env` in the project directory on the laptop. No cache file needs copying.

Set `HandleLidSwitch=ignore` and `HandleLidSwitchExternalPower=ignore` under `[Login]` in `/etc/systemd/logind.conf`. On a supported ThinkPad, install TLP and set `STOP_CHARGE_THRESH_BAT0=80` in `/etc/tlp.conf`. The following host settings disable sleep system-wide and enable Docker on boot. Reboot to apply the laptop settings.

```sh
sudo systemctl mask sleep.target suspend.target hibernate.target
sudo systemctl enable --now docker
docker compose up -d --build
docker compose logs -f logger
```

Run one logger. Compose restarts it unless explicitly stopped. Check `poller_state.heartbeat_at` for activity every minute after vehicle selection. Logs omit raw payloads. TeslaPy 2.9.2 can wake the car inside its separate location helper, so the worker uses only location returned with the normal data read. Absent fields stay null.

While driving, the worker reads data every minute. While charging, it reads every five minutes. Both modes skip summary checks. Asleep and parked modes check state every 15 minutes. Parked data reads require an online summary and at least 30 minutes since the last read. After 400 polling calls in a UTC day, only one summary every 30 minutes is allowed until UTC midnight.

## Verify milestone 1

Run `pytest` in the activated environment. Tests use synthetic JSON and fakes. No Tesla or database access is needed.

For the live check, leave the car parked at home for 48 hours. Confirm uninterrupted heartbeats, no wake calls in logs and at least 70% of parked time asleep. At the end of the trial, estimate hours by weighting each summary by time to the next check. Check gaps and offline time separately before accepting the result.

```sql
with intervals as (
  select vehicle_id, state, lead(ts, 1, now()) over
    (partition by vehicle_id order by ts) - ts as elapsed
  from state_samples where ts >= now() - interval '48 hours'
)
select vehicle_id, state, sum(elapsed) as duration, max(elapsed) as longest_gap
from intervals group by vehicle_id, state;
```

If the trial fails, increase the parked pause to 60 minutes and asleep checks to 30 minutes, then repeat. Stop for review if it fails again.

For future regression tests, save a representative raw sample locally for each data mode under `tests/fixtures/*.raw.json` (ignored). Sleeping cars have summaries only. Strip VIN, coordinates, tokens and identifying fields throughout before sharing any fixture. Never commit raw exports or `.env`.
