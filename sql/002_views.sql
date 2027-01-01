-- 002_views.sql: stats views (from docs/PLAN.md)

create view drain_summary as
select count(*) as n,
       avg(drain_pct_per_day) as mean_pct_day,
       stddev_samp(drain_pct_per_day) as sd_pct_day,
       avg(drain_pct_per_day) - 1.96 * stddev_samp(drain_pct_per_day) / sqrt(count(*)) as ci_low,
       avg(drain_pct_per_day) + 1.96 * stddev_samp(drain_pct_per_day) / sqrt(count(*)) as ci_high
from parked_sessions
where start_ts > now() - interval '30 days';

create view drain_by_sentry as
select sentry_any, count(*) as n,
       avg(drain_pct_per_day) as mean_pct_day,
       stddev_samp(drain_pct_per_day) as sd_pct_day
from parked_sessions
group by sentry_any;

create view degradation_trend as
with c as (
  select extract(epoch from end_ts) / 31557600.0 as yr, range_at_100 as y
  from charge_sessions where range_at_100 is not null
)
select regr_count(y, yr) as n,
       regr_slope(y, yr) as miles_per_year,
       regr_slope(y, yr) / avg(y) * 100 as pct_per_year,
       sqrt((regr_syy(y, yr) - regr_slope(y, yr)^2 * regr_sxx(y, yr))
            / nullif(regr_count(y, yr) - 2, 0) / nullif(regr_sxx(y, yr), 0)) as se_miles_per_year
from c;
