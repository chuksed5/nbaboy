-- check_line: how often has a player cleared a line recently?
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run.
--
-- Use it like this:
--   select * from check_line('Trae Young', 12.5, 'points');
--   select * from check_line('Matas Buzelis', 5.5, 'ar');       -- assists + rebounds
--   select * from check_line('Isaiah Stewart', 12.5, 'pra');    -- points + assists + rebounds
-- stat can be: points, rebounds, assists, pra, ar
-- The 4th value is how many recent games to look at (default 10).

create or replace function check_line(
  p_name  text,
  p_line  numeric,
  p_stat  text default 'points',
  p_games int  default 10
)
returns table (
  player          text,
  stat            text,
  line            numeric,
  games           int,
  avg_value       numeric,
  spread          numeric,
  hits            int,
  hit_rate        numeric,
  last5_hits      int,
  avg_minutes     numeric,
  min_minutes     numeric,
  max_minutes     numeric,
  est_probability numeric
)
language sql
stable
as $$
  with recent as (
    select
      p.name as pname,
      pg.minutes as mins,
      case p_stat
        when 'points'   then pg.points
        when 'rebounds' then pg.rebounds
        when 'assists'  then pg.assists
        when 'pra'      then pg.points + pg.rebounds + pg.assists
        when 'ar'       then pg.assists + pg.rebounds
      end::numeric as val,
      row_number() over (order by pg.game_date desc, pg.event_id desc) as rn
    from player_games pg
    join players p on p.espn_id = pg.player_id
    where p.name ilike p_name
  ),
  last_n as (
    select * from recent where rn <= p_games and val is not null
  )
  select
    max(pname),
    p_stat,
    p_line,
    count(*)::int,
    round(avg(val), 1),
    round(coalesce(stddev_samp(val), 0), 1),
    (count(*) filter (where val > p_line))::int,
    round((count(*) filter (where val > p_line))::numeric / nullif(count(*), 0), 2),
    (count(*) filter (where val > p_line and rn <= 5))::int,
    round(avg(mins), 1),
    min(mins),
    max(mins),
    -- rough probability: logistic curve standing in for the normal curve
    round(1 / (1 + exp(-1.702 * ((avg(val) - p_line)
          / coalesce(nullif(stddev_samp(val), 0), 1)))), 2)
  from last_n;
$$;
