-- tonight_candidates: a shortlist of lines worth looking up on Stake.
-- Run once in Supabase: SQL Editor -> New query -> paste -> Run.
-- Needs analyze_leg.sql (and everything before it) already run.
--
--   select * from tonight_candidates();
--     -> points lines each player cleared in at least 8 of his last 10 games
--   select * from tonight_candidates('pra', 9);
--     -> points+assists+rebounds, stricter (9 of 10)
--   select * from tonight_candidates('assists', 8, 10, 36, 40, 1.5);
--     args: stat, hits wanted, games looked at, hours ahead, max rows, lowest line
--
-- For each player on a team with a game in the next p_hours, it finds the
-- highest .5 line he cleared in at least p_target_hits of his last p_games,
-- then runs analyze_leg on it. Players marked 'avoid' or with no data are left
-- out. Sorted: ok first, then caution, then wait; biggest cushion first.
--
-- This is where to LOOK on Stake, not what to bet. Stake's real line may be
-- higher or lower. A lower line than the one shown is safer; a higher one is
-- not, so run analyze_leg on the real line.

create or replace function tonight_candidates(
  p_stat        text    default 'points',
  p_target_hits int     default 8,
  p_games       int     default 10,
  p_hours       int     default 36,
  p_limit       int     default 40,
  p_min_line    numeric default 4.5
)
returns table (
  player          text,
  team            text,
  next_game       timestamptz,
  stat            text,
  line            numeric,
  hits            int,
  games           int,
  avg_value       numeric,
  cushion         numeric,
  avg_minutes     numeric,
  min_minutes     numeric,
  official_status text,
  verdict         text,
  cautions        text
)
language plpgsql
stable
as $$
#variable_conflict use_column
begin
  return query
  with soon_teams as (
    select g.home_abbr as abbr from games g
    where g.status = 'scheduled'
      and g.start_time between now() and now() + make_interval(hours => p_hours)
    union
    select g.away_abbr from games g
    where g.status = 'scheduled'
      and g.start_time between now() and now() + make_interval(hours => p_hours)
  ),
  soon_players as (
    select pl.espn_id, pl.name as pname
    from players pl
    where pl.team_abbr in (select st.abbr from soon_teams st)
  ),
  vals as (
    select
      sp.espn_id,
      sp.pname,
      case p_stat
        when 'points'   then pg.points
        when 'rebounds' then pg.rebounds
        when 'assists'  then pg.assists
        when 'pra'      then pg.points + pg.rebounds + pg.assists
        when 'ar'       then pg.assists + pg.rebounds
      end::numeric as val,
      row_number() over (
        partition by sp.espn_id order by pg.game_date desc, pg.event_id desc
      ) as rn
    from soon_players sp
    join player_games pg on pg.player_id = sp.espn_id
  ),
  recent as (
    select v.espn_id, v.pname, v.val
    from vals v
    where v.rn <= p_games and v.val is not null
  ),
  ranked as (
    select
      r.espn_id,
      r.pname,
      r.val,
      row_number() over (partition by r.espn_id order by r.val desc) as rk,
      count(*)     over (partition by r.espn_id) as n
    from recent r
  ),
  cand as (
    select rk.pname, (rk.val - 0.5) as cand_line
    from ranked rk
    where rk.rk = p_target_hits
      and rk.n >= p_target_hits
      and (rk.val - 0.5) >= p_min_line
  )
  select
    a.player, a.team, a.next_game, a.stat, a.line, a.hits, a.games,
    a.avg_value,
    round(a.avg_value - a.line, 1),
    a.avg_minutes, a.min_minutes, a.official_status, a.verdict, a.cautions
  from cand c
  cross join lateral analyze_leg(c.pname, c.cand_line, p_stat, p_games) a
  where a.verdict in ('ok', 'caution', 'wait')
  order by
    case a.verdict when 'ok' then 0 when 'caution' then 1 else 2 end,
    (a.avg_value - a.line) desc,
    a.avg_minutes desc
  limit p_limit;
end;
$$;
