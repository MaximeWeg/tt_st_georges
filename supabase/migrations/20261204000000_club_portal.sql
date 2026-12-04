create table public.club_roles (
    user_id uuid primary key references auth.users (id) on delete cascade,
    role text not null check (role in ('member', 'committee', 'admin')),
    created_at timestamptz not null default now()
);

create table public.season_reports (
    season text not null,
    period text not null,
    meta jsonb not null,
    awards jsonb not null default '{}'::jsonb,
    primary key (season, period)
);

create table public.players (
    license text primary key,
    name text not null,
    ranking text,
    updated_at timestamptz not null default now()
);

create table public.player_statistics (
    season text not null,
    period text not null,
    license text not null references public.players (license),
    statistics jsonb not null,
    primary key (season, period, license),
    foreign key (season, period)
        references public.season_reports (season, period)
        on delete cascade
);

create table public.player_contacts (
    license text primary key references public.players (license) on delete cascade,
    email text,
    phone text,
    updated_at timestamptz not null default now()
);

create function public.is_club_member()
returns boolean
language sql
stable
security definer
set search_path = ''
as $function$
    select exists (
        select 1
        from public.club_roles
        where user_id = (select auth.uid())
          and role in ('member', 'committee', 'admin')
    );
$function$;

create function public.is_committee()
returns boolean
language sql
stable
security definer
set search_path = ''
as $function$
    select exists (
        select 1
        from public.club_roles
        where user_id = (select auth.uid())
          and role in ('committee', 'admin')
          and (select auth.jwt()->>'aal') = 'aal2'
    );
$function$;

create function public.sync_season_report(report jsonb)
returns void
language plpgsql
security definer
set search_path = ''
as $function$
declare
    report_season text := report #>> '{meta,season}';
    report_period text := report #>> '{meta,period}';
    report_roster jsonb := coalesce(report->'roster', report->'players');
begin
    if report_season is null or report_period is null then
        raise exception 'Report metadata must include season and period';
    end if;
    if jsonb_typeof(report->'players') is distinct from 'array' then
        raise exception 'Report players must be an array';
    end if;
    if jsonb_typeof(report_roster) is distinct from 'array' then
        raise exception 'Report roster must be an array';
    end if;

    insert into public.season_reports (season, period, meta, awards)
    values (
        report_season,
        report_period,
        report->'meta',
        coalesce(report->'awards', '{}'::jsonb)
    )
    on conflict (season, period) do update
    set meta = excluded.meta,
        awards = excluded.awards;

    insert into public.players (license, name, ranking, updated_at)
    select distinct player.license, player.name, player.ranking, now()
    from jsonb_to_recordset(report_roster) as player(
        license text,
        name text,
        ranking text
    )
    where player.license is not null
      and player.name is not null
    on conflict (license) do update
    set name = excluded.name,
        ranking = excluded.ranking,
        updated_at = excluded.updated_at;

    insert into public.player_statistics (
        season,
        period,
        license,
        statistics
    )
    select
        report_season,
        report_period,
        player.value->>'license',
        player.value
    from jsonb_array_elements(report->'players') as player(value)
    where player.value->>'license' is not null
    on conflict (season, period, license) do update
    set statistics = excluded.statistics;

    delete from public.player_statistics as saved
    where saved.season = report_season
      and saved.period = report_period
      and not exists (
          select 1
          from jsonb_array_elements(report->'players') as incoming(value)
          where incoming.value->>'license' = saved.license
      );
end;
$function$;

alter table public.club_roles enable row level security;
alter table public.season_reports enable row level security;
alter table public.players enable row level security;
alter table public.player_statistics enable row level security;
alter table public.player_contacts enable row level security;

create policy "Users can read their own role"
on public.club_roles for select to authenticated
using (user_id = (select auth.uid()));

create policy "Club members can read season reports"
on public.season_reports for select to authenticated
using ((select public.is_club_member()));

create policy "Club members can read player names and licenses"
on public.players for select to authenticated
using ((select public.is_club_member()));

create policy "Club members can read sporting statistics"
on public.player_statistics for select to authenticated
using ((select public.is_club_member()));

create policy "Committee can read player contacts"
on public.player_contacts for select to authenticated
using ((select public.is_committee()));

create policy "Committee can add player contacts"
on public.player_contacts for insert to authenticated
with check ((select public.is_committee()));

create policy "Committee can update player contacts"
on public.player_contacts for update to authenticated
using ((select public.is_committee()))
with check ((select public.is_committee()));

create policy "Committee can remove player contacts"
on public.player_contacts for delete to authenticated
using ((select public.is_committee()));

revoke all on public.club_roles,
    public.season_reports,
    public.players,
    public.player_statistics,
    public.player_contacts
from anon, authenticated;

grant select on public.club_roles,
    public.season_reports,
    public.players,
    public.player_statistics,
    public.player_contacts
to authenticated;
grant insert, update, delete on public.player_contacts to authenticated;
grant all on public.club_roles,
    public.season_reports,
    public.players,
    public.player_statistics,
    public.player_contacts
to service_role;

revoke all on function public.is_club_member() from public, anon;
revoke all on function public.is_committee() from public, anon;
grant execute on function public.is_club_member() to authenticated;
grant execute on function public.is_committee() to authenticated;
revoke all on function public.sync_season_report(jsonb)
from public, anon, authenticated;
grant execute on function public.sync_season_report(jsonb) to service_role;
