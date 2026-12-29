-- 07 HackFusion 4.0 Extensions Schema (Supabase / Postgres).
-- Run AFTER 01-06. Safe to re-run (idempotent). Mirrors the local SQLite store in src/services/ext_store.py.

begin;

-- Extension 1: Live Policy & Schema Versions + Audit Log
create table if not exists public.policy_versions (
  version       text primary key,
  snapshot_json jsonb not null,
  checksum      text not null,
  is_active     boolean not null default false,
  activated_at  timestamptz not null default now(),
  activated_by  text not null
);

create table if not exists public.policy_audit_log (
  id          bigint generated always as identity primary key,
  version     text not null,
  action      text not null,
  status      text not null check (status in ('activated', 'rejected', 'skipped_idempotent')),
  actor       text not null,
  checksum    text,
  summary     text not null,
  errors_json jsonb not null default '[]'::jsonb,
  created_at  timestamptz not null default now()
);

-- Extension 2: Adversarial Inputs / Blocked Actions Log
create table if not exists public.security_events (
  id             bigint generated always as identity primary key,
  case_id        text,
  source         text not null,
  threat_type    text not null,
  severity       text not null,
  matched_rule   text not null,
  action_taken   text not null,
  masked_excerpt text not null,
  reason         text not null,
  created_at     timestamptz not null default now()
);

-- Extension 3: Linked Multi-Department Tasks & Hand-off Transfers
create table if not exists public.grievance_tasks (
  task_id          text primary key,
  case_id          text not null,
  title            text not null,
  department_id    text not null references public.department_directory (department_id),
  department_name  text not null,
  owner            text not null,
  status           text not null check (status in ('Pending', 'In Progress', 'Completed', 'Escalated')),
  deadline         date not null,
  depends_on       text[] not null default '{}',
  notes            text default '',
  last_progress_at timestamptz,
  loop_frozen      boolean not null default false,
  escalated_to     text,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now()
);
create index if not exists grievance_tasks_case_idx on public.grievance_tasks (case_id);

create table if not exists public.task_transfers (
  id            bigint generated always as identity primary key,
  task_id       text not null references public.grievance_tasks (task_id) on delete cascade,
  from_dept     text not null,
  to_dept       text not null,
  reason        text not null,
  progress_made boolean not null default false,
  blocked_loop  boolean not null default false,
  escalated_to  text,
  created_at    timestamptz not null default now()
);

-- Extension 4: Field Verification & Anti-Spoofing Assessments
create table if not exists public.field_verifications (
  id              bigint generated always as identity primary key,
  case_id         text not null,
  before_label    text not null,
  after_label     text not null,
  before_hash     text,
  after_hash      text,
  distance        integer,
  verdict         text not null,
  findings_json   jsonb not null default '{}'::jsonb,
  requires_human  boolean not null default true,
  reviewer_status text not null default 'Pending Review',
  created_at      timestamptz not null default now()
);

-- Extension 5: Idempotent Submission Queue & Citizen Reminders
create table if not exists public.submission_queue (
  idempotency_key text primary key,
  citizen_id      uuid not null references public.user_profiles (id),
  payload_json    jsonb not null,
  status          text not null,
  attempts        integer not null default 0,
  last_error      text,
  saved_case_id   text,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now()
);

create table if not exists public.citizen_reminders (
  id          bigint generated always as identity primary key,
  target_id   text not null,
  citizen_id  text not null,
  channel     text not null,
  message     text not null,
  urgent_flag boolean not null default false,
  created_at  timestamptz not null default now()
);

-- Extension 7: Dispute Reopening & SLA Escalation Timeline (each trigger processed once)
create table if not exists public.escalation_events (
  id           bigint generated always as identity primary key,
  case_id      text not null,
  trigger_key  text not null unique,
  trigger_type text not null,
  from_level   integer not null,
  to_level     integer not null,
  from_owner   text not null,
  to_owner     text not null,
  old_deadline timestamptz,
  new_deadline timestamptz,
  reason       text not null,
  event_time   timestamptz not null default now()
);

-- Extension 6: Recurring Hotspot Review State
create table if not exists public.hotspot_reviews (
  hotspot_key  text primary key,
  area         text not null,
  pattern_type text not null,
  status       text not null default 'Proposed for Officer Review',
  note         text default '',
  updated_at   timestamptz not null default now()
);

-- Helpful performance & audit hardening on existing tables
create index if not exists grievances_dept_status_created_idx
  on public.grievances (department_id, status, created_at desc);

alter table public.grievances
  add column if not exists officer_resolved_at timestamptz;

-- Row Level Security: backend (service_role) only
alter table public.policy_versions      enable row level security;
alter table public.policy_audit_log     enable row level security;
alter table public.security_events      enable row level security;
alter table public.grievance_tasks      enable row level security;
alter table public.task_transfers       enable row level security;
alter table public.field_verifications  enable row level security;
alter table public.submission_queue     enable row level security;
alter table public.citizen_reminders    enable row level security;
alter table public.escalation_events    enable row level security;
alter table public.hotspot_reviews      enable row level security;

revoke all on public.policy_versions, public.policy_audit_log, public.security_events,
  public.grievance_tasks, public.task_transfers, public.field_verifications,
  public.submission_queue, public.citizen_reminders, public.escalation_events,
  public.hotspot_reviews from anon, authenticated;

commit;
