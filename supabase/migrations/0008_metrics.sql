-- 0008_metrics: daily numbers for the admin panel's metrics page (PRD F6).
--
-- security_invoker: the view runs with the caller's rights, so the RLS policies on the tables
-- underneath decide what each role sees (S11); a role that cannot read call_sessions gets nothing.
-- Days are counted in Bangladesh time, where the shop is: a fixed UTC+6 (no daylight saving),
-- written as an interval because not every Postgres build ships the time zone database.
-- Latency is the median voice-to-voice time of voice turns, the same number
-- eval/voice_latency_report.py reports.

create view metrics_daily with (security_invoker = true) as
with per_session as (
  select (s.started_at at time zone interval '+06:00')::date as day,
         s.channel,
         o.resolved,
         exists (select 1 from tickets t where t.session_id = s.id) as handed_off
  from call_sessions s
  left join call_outcomes o on o.session_id = s.id
),
latency as (
  select (s.started_at at time zone interval '+06:00')::date as day,
         percentile_cont(0.5) within group (order by t.v2v_ms) as median_v2v_ms
  from transcripts t
  join call_sessions s on s.id = t.session_id
  where t.v2v_ms is not null
  group by 1
)
select p.day,
       count(*)::int                                           as conversations,
       (count(*) filter (where p.channel = 'voice'))::int      as voice,
       (count(*) filter (where p.channel = 'chat'))::int       as chat,
       -- Only conversations that already have an outcome count towards the resolution rate.
       round(avg(case when p.resolved then 1.0 else 0.0 end)
             filter (where p.resolved is not null), 3)          as resolution_rate,
       round(avg(case when p.handed_off then 1.0 else 0.0 end), 3) as handoff_rate,
       round(l.median_v2v_ms)::int                              as median_v2v_ms
from per_session p
left join latency l on l.day = p.day
group by p.day, l.median_v2v_ms;

grant select on metrics_daily to authenticated, service_role;
