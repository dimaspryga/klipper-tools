create extension if not exists "pgcrypto";

create table if not exists public.user_profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  email text unique not null,
  display_name text,
  role text not null default 'owner',
  created_at timestamptz not null default now()
);

create table if not exists public.subtitle_presets (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references public.user_profiles(id) on delete cascade,
  name text not null,
  language_mode text not null default 'id_primary_en_sub',
  config jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create table if not exists public.effect_presets (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references public.user_profiles(id) on delete cascade,
  name text not null,
  config jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create table if not exists public.video_projects (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references public.user_profiles(id) on delete cascade,
  source_url text not null,
  title text,
  channel text,
  duration integer,
  status text not null default 'queued',
  settings jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.generated_clips (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references public.user_profiles(id) on delete cascade,
  project_id uuid references public.video_projects(id) on delete cascade,
  title text not null,
  hook_caption text,
  language_mode text not null default 'id_primary_en_sub',
  aspect_ratio text not null,
  duration integer not null,
  viral_score integer,
  style_name text,
  storage_path text,
  caption_srt_id text,
  caption_srt_en text,
  download_count integer not null default 0,
  favorite boolean not null default false,
  created_at timestamptz not null default now()
);

create table if not exists public.processing_jobs (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references public.user_profiles(id) on delete cascade,
  project_id uuid not null references public.video_projects(id) on delete cascade,
  status text not null default 'queued',
  progress integer not null default 0,
  step text,
  error text,
  archive_path text,
  local_archive_path text,
  cancel_requested boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

alter table public.processing_jobs
  add column if not exists archive_path text;
alter table public.processing_jobs
  add column if not exists local_archive_path text;
alter table public.processing_jobs
  add column if not exists cancel_requested boolean not null default false;

create table if not exists public.processing_job_events (
  id uuid primary key default gen_random_uuid(),
  job_id uuid not null references public.processing_jobs(id) on delete cascade,
  owner_id uuid not null references public.user_profiles(id) on delete cascade,
  level text not null default 'info' check (level in ('info', 'warning', 'error')),
  message text not null,
  created_at timestamptz not null default now()
);

create index if not exists processing_job_events_job_created_idx
  on public.processing_job_events (job_id, created_at desc);

create or replace function public.claim_next_processing_job()
returns jsonb
language plpgsql
security definer
set search_path = public, auth
as $$
declare
  claimed_job public.processing_jobs%rowtype;
  source_project public.video_projects%rowtype;
begin
  if auth.role() is distinct from 'service_role' then
    raise exception 'Only the worker service role may claim jobs';
  end if;

  select *
    into claimed_job
    from public.processing_jobs
    where status = 'queued'
    order by created_at
    limit 1
    for update skip locked;

  if not found then
    return null;
  end if;

  update public.processing_jobs
    set status = 'downloading',
        progress = 5,
        step = 'Worker mengambil job',
        error = null,
        updated_at = now()
    where id = claimed_job.id
    returning * into claimed_job;

  update public.video_projects
    set status = 'processing',
        updated_at = now()
    where id = claimed_job.project_id
    returning * into source_project;

  if not found then
    raise exception 'Project for queued job % was not found', claimed_job.id;
  end if;

  return jsonb_build_object(
    'id', claimed_job.id,
    'owner_id', claimed_job.owner_id,
    'project_id', claimed_job.project_id,
    'source_url', source_project.source_url,
    'settings', source_project.settings
  );
end;
$$;

revoke all on function public.claim_next_processing_job() from public, anon, authenticated;
grant execute on function public.claim_next_processing_job() to service_role;

create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer set search_path = public
as $$
begin
  insert into public.user_profiles (id, email, display_name)
  values (new.id, new.email, coalesce(new.raw_user_meta_data->>'display_name', split_part(new.email, '@', 1)))
  on conflict (id) do update set email = excluded.email;
  return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();

alter table public.user_profiles enable row level security;
alter table public.subtitle_presets enable row level security;
alter table public.effect_presets enable row level security;
alter table public.video_projects enable row level security;
alter table public.generated_clips enable row level security;
alter table public.processing_jobs enable row level security;
alter table public.processing_job_events enable row level security;

drop policy if exists "owners manage profiles" on public.user_profiles;
create policy "owners manage profiles" on public.user_profiles for all using (auth.uid() = id) with check (auth.uid() = id);
drop policy if exists "owners manage subtitle presets" on public.subtitle_presets;
create policy "owners manage subtitle presets" on public.subtitle_presets for all using (auth.uid() = owner_id) with check (auth.uid() = owner_id);
drop policy if exists "owners manage effect presets" on public.effect_presets;
create policy "owners manage effect presets" on public.effect_presets for all using (auth.uid() = owner_id) with check (auth.uid() = owner_id);
drop policy if exists "owners manage projects" on public.video_projects;
create policy "owners manage projects" on public.video_projects for all using (auth.uid() = owner_id) with check (auth.uid() = owner_id);
drop policy if exists "owners manage clips" on public.generated_clips;
create policy "owners manage clips" on public.generated_clips for all using (auth.uid() = owner_id) with check (auth.uid() = owner_id);
drop policy if exists "owners manage jobs" on public.processing_jobs;
create policy "owners manage jobs" on public.processing_jobs for all using (auth.uid() = owner_id) with check (auth.uid() = owner_id);
drop policy if exists "owners read job activity" on public.processing_job_events;
create policy "owners read job activity" on public.processing_job_events for select using (auth.uid() = owner_id);
drop policy if exists "owners add job activity" on public.processing_job_events;
create policy "owners add job activity" on public.processing_job_events for insert
with check (
  auth.uid() = owner_id
  and exists (
    select 1
    from public.processing_jobs
    where processing_jobs.id = processing_job_events.job_id
      and processing_jobs.owner_id = auth.uid()
  )
);

grant select, insert on public.processing_job_events to authenticated;
grant insert on public.processing_job_events to service_role;

insert into storage.buckets (id, name, public, allowed_mime_types)
values ('clips-output', 'clips-output', false, array['video/mp4', 'application/zip', 'application/x-subrip'])
on conflict (id) do update
set public = excluded.public,
    allowed_mime_types = array['video/mp4', 'application/zip', 'application/x-subrip'];

drop policy if exists "owners read clips output" on storage.objects;
create policy "owners read clips output" on storage.objects for select
using (bucket_id = 'clips-output' and auth.uid()::text = (storage.foldername(name))[1]);

drop policy if exists "owners upload clips output" on storage.objects;
create policy "owners upload clips output" on storage.objects for insert
with check (bucket_id = 'clips-output' and auth.uid()::text = (storage.foldername(name))[1]);

drop policy if exists "owners delete clips output" on storage.objects;
create policy "owners delete clips output" on storage.objects for delete
using (bucket_id = 'clips-output' and auth.uid()::text = (storage.foldername(name))[1]);

notify pgrst, 'reload schema';
