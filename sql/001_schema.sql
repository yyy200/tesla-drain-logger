-- 001_schema.sql: tables for tesla-drain-logger (from docs/PLAN.md)

create table vehicles (
  id bigint primary key,              -- TeslaPy vehicle['id']
  vin text unique not null,
  display_name text,
  created_at timestamptz not null default now()
);

create table state_samples (
  id bigserial primary key,
  vehicle_id bigint not null references vehicles(id),
  ts timestamptz not null default now(),
  state text not null                 -- online | asleep | offline
);
create index on state_samples (vehicle_id, ts);

create table data_samples (
  id bigserial primary key,
  vehicle_id bigint not null references vehicles(id),
  ts timestamptz not null,            -- charge_state.timestamp (ms), else now()
  battery_level int,
  usable_battery_level int,
  battery_range numeric,
  est_battery_range numeric,
  ideal_battery_range numeric,
  charging_state text,
  charge_energy_added numeric,
  charge_limit_soc int,
  charger_power numeric,
  shift_state text,
  speed numeric,
  latitude double precision,
  longitude double precision,
  odometer numeric,
  sentry_mode boolean,
  locked boolean,
  car_version text,
  outside_temp numeric,
  inside_temp numeric,
  is_climate_on boolean,
  raw jsonb not null
);
create index on data_samples (vehicle_id, ts);

create table charge_sessions (
  id bigserial primary key,
  vehicle_id bigint not null references vehicles(id),
  start_sample_id bigint not null references data_samples(id),
  end_sample_id bigint not null references data_samples(id),
  start_ts timestamptz not null,
  end_ts timestamptz not null,
  start_usable_level int,
  end_usable_level int,
  energy_added_kwh numeric,
  end_range numeric,
  range_at_100 numeric,               -- end_range / (end_usable_level / 100)
  capacity_kwh_est numeric,           -- only when the gain is 20 points or more
  unique (vehicle_id, start_sample_id)
);

create table parked_sessions (
  id bigserial primary key,
  vehicle_id bigint not null references vehicles(id),
  start_sample_id bigint not null references data_samples(id),
  end_sample_id bigint not null references data_samples(id),
  start_ts timestamptz not null,
  end_ts timestamptz not null,
  hours numeric not null,
  start_range numeric,
  end_range numeric,
  range_at_100 numeric,
  drain_pct numeric,
  drain_pct_per_day numeric,
  asleep_fraction numeric,
  sentry_any boolean,
  climate_any boolean,
  avg_outside_temp numeric,
  at_home boolean,
  unique (vehicle_id, start_sample_id)
);

create table alerts (
  id bigserial primary key,
  ts timestamptz not null default now(),
  kind text not null,                 -- auth_failed | call_cap | high_drain | no_sleep
  message text not null,
  seen boolean not null default false
);

create table tesla_token_cache (
  id int primary key default 1 check (id = 1),
  cache jsonb not null,
  updated_at timestamptz not null default now()
);

create table poller_state (
  vehicle_id bigint primary key references vehicles(id),
  mode text not null,
  last_read_at timestamptz,
  last_state_at timestamptz,
  calls_day date,
  calls_today int not null default 0
);

alter table vehicles enable row level security;
alter table state_samples enable row level security;
alter table data_samples enable row level security;
alter table charge_sessions enable row level security;
alter table parked_sessions enable row level security;
alter table alerts enable row level security;
alter table tesla_token_cache enable row level security;
alter table poller_state enable row level security;
