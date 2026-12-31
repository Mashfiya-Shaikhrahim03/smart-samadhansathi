-- 01 Base schema for Smart SamadhanSathi (Supabase / Postgres).
-- Run this first on a NEW Supabase project (SQL Editor). Safe to run again: it only creates what is missing.
-- It was written from the live project's structure. The three reference tables
-- (department_directory, grievance_category_master, mock_grievance_history) are created EMPTY here:
-- load the hackathon dataset into them (see sql/README.md) before running the app.

-- Reference data (the hackathon dataset) -------------------------------------------------------
create table if not exists public.department_directory (
  department_id        text primary key,
  department_name      text,
  service_scope        text,
  jurisdiction_type    text,
  jurisdiction_mapping text,
  contact_email_demo   text,
  contact_channel      text,
  mock_webhook_id      text,
  is_real_contact      boolean,
  notes                text
);

create table if not exists public.grievance_category_master (
  category_id               text primary key,
  category                  text,
  subcategory               text,
  responsible_department_id text,
  responsible_department    text,
  default_assignee          text,
  sla_days                  bigint,
  sensitive                 boolean,
  identity_hiding           boolean,
  default_priority          text,
  auto_resolution_allowed   boolean,
  policy_note               text,
  constraint fk_category_department foreign key (responsible_department_id)
    references public.department_directory (department_id)
);

create table if not exists public.mock_grievance_history (
  grievance_id            text primary key,
  complaint_text          text,
  category_id             text,
  category                text,
  subcategory             text,
  department_id           text,
  broad_location_taluka   text,
  broad_location_locality text,
  submission_date         text,
  resolution_date         text,
  status                  text,
  resolution_text         text,
  citizen_feedback        text,
  priority                text,
  sla_days                bigint,
  sensitive               boolean,
  identity_hiding         boolean,
  resolution_actor        text,
  ai_auto_closed          boolean,
  data_origin             text,
  constraint fk_history_department foreign key (department_id) references public.department_directory (department_id),
  constraint fk_history_category   foreign key (category_id)   references public.grievance_category_master (category_id)
);

-- Accounts ---------------------------------------------------------------------------------------
create table if not exists public.user_profiles (
  id         uuid primary key references auth.users (id),
  full_name  text not null,
  email      text not null unique,
  role       text not null,
  department text default 'Citizen',
  created_at timestamptz default now(),
  constraint user_profiles_role_check check (role in ('citizen', 'officer'))   -- 'admin' is added in 04
);

-- Complaints and chats ----------------------------------------------------------------------------
create table if not exists public.grievances (
  id              bigint generated always as identity primary key,
  citizen_id      uuid not null references public.user_profiles (id),
  complaint_text  text not null check (length(btrim(complaint_text)) > 0),
  language        text not null default 'English',
  category_id     text references public.grievance_category_master (category_id),
  department_id   text references public.department_directory (department_id),
  locality        text,
  taluka          text,
  priority        text not null default 'MEDIUM' check (priority in ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
  status          text not null default 'Submitted' check (status in ('Submitted', 'In Progress', 'Resolved', 'Closed')),
  resolution_text text,
  created_at      timestamptz not null default now(),
  attachments     text[] not null default '{}',
  handled_by      uuid references public.user_profiles (id),
  resolved_at     timestamptz,
  decision        text check (decision in ('AUTO_RESOLVE', 'HUMAN_REVIEW')),
  decision_reason text,
  confidence      real,
  district        text
);
create index if not exists grievances_citizen_idx    on public.grievances (citizen_id);
create index if not exists grievances_department_idx on public.grievances (department_id);

create table if not exists public.chats (
  id           uuid primary key,
  citizen_id   uuid not null references public.user_profiles (id),
  title        text not null,
  messages     jsonb not null default '[]'::jsonb,
  draft        jsonb,
  trace_id     text,
  grievance_id bigint references public.grievances (id),
  updated_at   timestamptz not null default now()
);
create index if not exists chats_citizen_idx on public.chats (citizen_id, updated_at desc);

-- Row level security -------------------------------------------------------------------------------
-- The app's backend uses the service_role key (it bypasses RLS) and filters by department in code.
-- These rules protect the data if a browser-level key is ever used.
alter table public.department_directory      enable row level security;
alter table public.grievance_category_master enable row level security;
alter table public.mock_grievance_history    enable row level security;
alter table public.user_profiles             enable row level security;
alter table public.grievances                enable row level security;
alter table public.chats                     enable row level security;

drop policy if exists "Users can view own profile" on public.user_profiles;
create policy "Users can view own profile" on public.user_profiles
  for select to authenticated using (auth.uid() = id);

drop policy if exists "Citizens view own grievances" on public.grievances;
create policy "Citizens view own grievances" on public.grievances
  for select to authenticated using (citizen_id = (select auth.uid()));

drop policy if exists "Citizens view own chats" on public.chats;
create policy "Citizens view own chats" on public.chats
  for select to authenticated using (citizen_id = (select auth.uid()));
-- (The officer policy "Officers view department grievances" is created in 02.)

-- Private storage bucket for complaint attachments (signed links only) ---------------------------------
insert into storage.buckets (id, name, public) values ('complaint-files', 'complaint-files', false)
on conflict (id) do nothing;