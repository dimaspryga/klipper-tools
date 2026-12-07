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
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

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

create policy "owners manage profiles" on public.user_profiles for all using (auth.uid() = id) with check (auth.uid() = id);
create policy "owners manage subtitle presets" on public.subtitle_presets for all using (auth.uid() = owner_id) with check (auth.uid() = owner_id);
create policy "owners manage effect presets" on public.effect_presets for all using (auth.uid() = owner_id) with check (auth.uid() = owner_id);
create policy "owners manage projects" on public.video_projects for all using (auth.uid() = owner_id) with check (auth.uid() = owner_id);
create policy "owners manage clips" on public.generated_clips for all using (auth.uid() = owner_id) with check (auth.uid() = owner_id);
create policy "owners manage jobs" on public.processing_jobs for all using (auth.uid() = owner_id) with check (auth.uid() = owner_id);

insert into storage.buckets (id, name, public) values ('clips-output', 'clips-output', false)
on conflict (id) do nothing;

drop policy if exists "owners read clips output" on storage.objects;
create policy "owners read clips output" on storage.objects for select
using (bucket_id = 'clips-output' and auth.uid()::text = (storage.foldername(name))[1]);

drop policy if exists "owners upload clips output" on storage.objects;
create policy "owners upload clips output" on storage.objects for insert
with check (bucket_id = 'clips-output' and auth.uid()::text = (storage.foldername(name))[1]);

drop policy if exists "owners delete clips output" on storage.objects;
create policy "owners delete clips output" on storage.objects for delete
using (bucket_id = 'clips-output' and auth.uid()::text = (storage.foldername(name))[1]);
