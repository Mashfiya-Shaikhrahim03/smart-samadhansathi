-- 02 Officer approval: Officer ID + approval status, officer policy, official officer list. Run after 01.
alter table public.user_profiles
  add column if not exists officer_id text,
  add column if not exists approval_status text not null default 'pending'
  check (approval_status in ('pending','approved','rejected'));

update public.user_profiles set approval_status = 'approved' where role = 'citizen';

-- Only the backend may write profiles, so nobody can change their own role or approval
drop policy if exists "Users can insert own profile" on public.user_profiles;
drop policy if exists "Users can update own profile" on public.user_profiles;

drop policy if exists "Officers view department grievances" on public.grievances;
create policy "Officers view department grievances" on public.grievances
  for select to authenticated
  using (exists (
    select 1
    from public.user_profiles p
    join public.department_directory d on d.department_id = grievances.department_id
    where p.id = (select auth.uid())
      and p.role = 'officer'
      and p.approval_status = 'approved'
      and p.department in (d.department_id, d.department_name)
  ));

-- Trusted source: the official officer list. No access rules, so only you and the backend can use it.
create table if not exists public.officer_directory (
  officer_id text primary key,
  full_name text not null,
  department text not null
);
alter table public.officer_directory enable row level security;

-- One Officer ID can belong to only one approved account
create unique index if not exists one_approved_account_per_officer_id
  on public.user_profiles (officer_id) where approval_status = 'approved';

-- DEMO records for testing only. Delete them before using real data.
insert into public.officer_directory values
  ('DEMO-ELE-001', 'Demo Electricity Officer', 'Electricity Distribution Department'),
  ('DEMO-WAT-001', 'Demo Water Officer', 'Water Supply Department')
on conflict (officer_id) do nothing;