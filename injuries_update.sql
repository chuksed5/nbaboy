-- Adds the columns the injury job needs and a safe "current injuries" view.
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run.

alter table injuries add column if not exists espn_injury_id text;
alter table injuries add column if not exists player_id      bigint;
alter table injuries add column if not exists team_name      text;
alter table injuries add column if not exists injury_type    text;
alter table injuries add column if not exists short_comment  text;
alter table injuries add column if not exists availability   text;
alter table injuries add column if not exists reported_at    timestamptz;

create unique index if not exists injuries_espn_injury_id_key
  on injuries (espn_injury_id);

-- Only rows from the newest refresh. security_invoker keeps row-level
-- security in force, so the view is not readable through the public key.
create or replace view current_injuries
with (security_invoker = true) as
select
  i.player_name,
  i.team_name,
  i.availability,
  i.status,
  i.injury_type,
  i.short_comment,
  i.reported_at,
  (i.reported_at < now() - interval '36 hours') as stale,
  i.fetched_at
from injuries i
where i.source = 'espn'
  and i.fetched_at = (select max(fetched_at) from injuries where source = 'espn');
