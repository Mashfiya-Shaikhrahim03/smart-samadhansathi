-- Optional. The app works without it, using data/policy_runtime.db.
-- 07 HackFusion 4.0 Extensions Schema (OPTIONAL MIRROR DDL — NOT EXECUTED)
-- Runtime state currently persists locally in data/policy_runtime.db so existing
-- Supabase tables, IDs, RLS policies, and history rows remain untouched.
-- Review and approve before running any SQL below on Supabase.

create table if not exists public.case_escalations (
  case_id text primary key,
  escalation_level int not null default 0 check (escalation_level between 0 and 2),
  owner_role text not null default 'Duty officer',
  department_name text,
  original_submitted_at timestamptz,
  current_deadline timestamptz,
  previous_deadlines_json jsonb not null default '[]'::jsonb,
  human_intervention boolean not null default false,
  dispute_count int not null default 0,
  updated_at timestamptz not null default now()
);

create table if not exists public.case_timeline_events (
  id bigint generated always as identity primary key,
  case_id text not null,
  trigger_key text unique,
  event_type text not null,
  actor text not null default 'system',
  summary text not null,
  details_json jsonb,
  created_at timestamptz not null default now()
);

create table if not exists public.citizen_reminders (
  id bigint generated always as identity primary key,
  case_id text not null,
  reminder_no int not null,
  priority text,
  urgent_flagged boolean not null default false,
  sent_at timestamptz not null default now(),
  unique (case_id, reminder_no)
);

create table if not exists public.offline_submissions (
  idempotency_key text primary key,
  citizen_id text not null,
  payload_json jsonb not null,
  status text not null default 'pending',
  grievance_id text,
  created_at timestamptz not null default now(),
  synced_at timestamptz
);

create table if not exists public.grievance_tasks (
  task_id text primary key,
  case_id text not null,
  title text not null,
  owner_dept_id text not null,
  owner_dept_name text not null,
  deadline timestamptz,
  status text not null default 'Open',
  depends_on_json jsonb not null default '[]'::jsonb,
  progress_note text,
  escalated_to text,
  updated_at timestamptz not null default now()
);

create table if not exists public.task_transfers (
  id bigint generated always as identity primary key,
  task_id text not null references public.grievance_tasks(task_id),
  case_id text not null,
  from_dept text not null,
  to_dept text not null,
  progress_made boolean not null default false,
  blocked_loop boolean not null default false,
  escalated_to text,
  reason text,
  created_at timestamptz not null default now()
);

-- Row-Level Security & least-privilege revokes (service role only)
alter table public.case_escalations enable row level security;
revoke all on public.case_escalations from anon, authenticated;

alter table public.case_timeline_events enable row level security;
revoke all on public.case_timeline_events from anon, authenticated;

alter table public.citizen_reminders enable row level security;
revoke all on public.citizen_reminders from anon, authenticated;

alter table public.offline_submissions enable row level security;
revoke all on public.offline_submissions from anon, authenticated;

alter table public.grievance_tasks enable row level security;
revoke all on public.grievance_tasks from anon, authenticated;

alter table public.task_transfers enable row level security;
revoke all on public.task_transfers from anon, authenticated;
