-- 05 Remembers which cluster / SLA alerts were already sent. Run after 04.
-- Remembers which cluster alerts were already sent, so the same cluster is never announced twice.
-- Creates one new table. Changes nothing that exists. Safe to run again.
create table if not exists public.cluster_alerts (
  id            bigint generated always as identity primary key,
  cluster_key   text   not null,            -- category | district | locality
  category_id   text,
  district      text,
  locality      text,
  grievance_ids integer[] not null,         -- complaints that were part of the alert
  people        integer not null,           -- different citizens when it was sent
  notified_at   timestamptz not null default now()
);
create index if not exists cluster_alerts_key_idx on public.cluster_alerts (cluster_key);

-- Only the backend (service role key) can read or write it. Browser keys get nothing.
alter table public.cluster_alerts enable row level security;
revoke all on public.cluster_alerts from anon, authenticated;