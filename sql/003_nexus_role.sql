-- 003_nexus_role.sql: read-only role for the NEXUS drain card (from docs/PLAN.md)
-- Set its password separately, once, in the Supabase SQL editor, and never commit it:
--   alter role nexus_reader with password '<choose one>';
-- Through Supabase's pooler the user name is nexus_reader.<project-ref>.

create role nexus_reader with login;

grant usage on schema public to nexus_reader;
grant select on drain_summary, drain_by_sentry, parked_sessions, alerts to nexus_reader;
grant update (seen) on alerts to nexus_reader;

-- Row level security is on, so the role also needs policies.
create policy nexus_read_parked on parked_sessions for select to nexus_reader using (true);
create policy nexus_read_alerts on alerts for select to nexus_reader using (true);
create policy nexus_mark_seen on alerts for update to nexus_reader using (true);
