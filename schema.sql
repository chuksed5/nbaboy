-- NBA props bot: tables for games, players, player history and injuries.
-- Run this once in Supabase: SQL Editor -> New query -> paste -> Run.

create table if not exists players (
  espn_id     bigint primary key,
  name        text not null,
  team_abbr   text,
  position    text,
  updated_at  timestamptz not null default now()
);

create table if not exists games (
  espn_event_id text primary key,
  game_date     date not null,          -- US Eastern game day
  start_time    timestamptz,
  home_abbr     text,
  away_abbr     text,
  status        text,                   -- e.g. scheduled, in_progress, final
  updated_at    timestamptz not null default now()
);

create table if not exists player_games (
  player_id   bigint not null references players(espn_id),
  event_id    text   not null,
  game_date   date   not null,
  opponent    text,
  minutes     numeric,
  points      int,
  rebounds    int,
  assists     int,
  primary key (player_id, event_id)
);

create index if not exists player_games_player_date
  on player_games (player_id, game_date desc);

create table if not exists injuries (
  id           bigserial primary key,
  team_abbr    text,
  player_name  text,
  status       text,
  detail       text,
  source       text,                    -- espn or nba_pdf
  fetched_at   timestamptz not null default now()
);

create index if not exists injuries_fetched
  on injuries (fetched_at desc);

create table if not exists job_runs (
  id           bigserial primary key,
  job_name     text not null,
  started_at   timestamptz not null default now(),
  finished_at  timestamptz,
  ok           boolean,
  note         text
);

-- Lock the tables. Only the service key (used by the server and the
-- scheduled job) can read or write. The phone app must go through the
-- server, never straight from the browser.
alter table players       enable row level security;
alter table games         enable row level security;
alter table player_games  enable row level security;
alter table injuries      enable row level security;
alter table job_runs      enable row level security;
