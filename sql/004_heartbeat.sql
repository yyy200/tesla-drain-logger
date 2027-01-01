-- A tick can occur without a state check or data read.
alter table poller_state add column heartbeat_at timestamptz not null default now();
