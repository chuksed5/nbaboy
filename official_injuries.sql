-- Official NBA injury report: table, "current" view, and a lookup function.
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run.
-- Requires injuries_update.sql and injuries_update2.sql to have been run first.

create table if not exists official_injuries (
  id           bigserial primary key,
  row_key      text not null unique,      -- game_date|team|player
  report_time  timestamptz not null,      -- time stamp of the PDF
  game_date    date not null,
  game_time    text,
  matchup      text,
  team_name    text not null,
  player_name  text,                      -- null when the team has not submitted
  player_id    bigint,
  status       text not null,             -- Out, Doubtful, Questionable, Probable,
                                          -- Available, or 'Not yet submitted'
  reason       text,
  fetched_at   timestamptz not null default now()
);

alter table official_injuries enable row level security;

-- Only rows from the newest report.
create or replace view current_official_injuries
with (security_invoker = true) as
select *
from official_injuries
where report_time = (select max(report_time) from official_injuries);

-- Look up one player in both sources.
--   select * from check_injury('Powell');
-- No rows means the player is on neither list. That does NOT mean he is
-- healthy if his team shows team_report_missing = true, or if the team has
-- not filed.
create or replace function check_injury(p_name text)
returns table (
  player               text,
  team                 text,
  official_status      text,
  official_reason      text,
  official_report_time timestamptz,
  espn_label           text,
  espn_note            text,
  espn_for_next_game   boolean,
  espn_stale           boolean,
  team_report_missing  boolean
)
language sql
stable
as $$
  with o as (
    select player_name, team_name, status, reason, report_time
    from current_official_injuries
    where player_name is not null and player_name ilike '%' || p_name || '%'
  ),
  e as (
    select player_name, team_name, availability, short_comment,
           applies_to_next_game, stale
    from current_injuries
    where player_name ilike '%' || p_name || '%'
  )
  select
    coalesce(o.player_name, e.player_name),
    coalesce(o.team_name, e.team_name),
    o.status,
    o.reason,
    o.report_time,
    e.availability,
    e.short_comment,
    e.applies_to_next_game,
    e.stale,
    exists (
      select 1 from current_official_injuries n
      where n.team_name = coalesce(o.team_name, e.team_name)
        and n.status = 'Not yet submitted'
    )
  from o
  full outer join e on lower(o.player_name) = lower(e.player_name);
$$;
