-- 03 Database trigger that stops anyone but the backend from changing role or approval. Run after 02.
-- Follow-up to the migration already applied. Changes no existing rows. Safe to run again.
begin;

-- 1. The database itself sets the status of new accounts and blocks a wrong approval
create or replace function public.enforce_officer_approval()
returns trigger language plpgsql set search_path = '' as $$
begin
  if tg_op = 'INSERT' then
    new.approval_status := case when new.role = 'officer' then 'pending' else 'approved' end;
    return new;
  end if;

  -- Only the backend key (or you, in the Supabase dashboard) may change approval or role
  if (new.approval_status is distinct from old.approval_status or new.role is distinct from old.role)
     and current_user not in ('service_role', 'postgres', 'supabase_admin') then
    raise exception 'Only the admin backend can change approval or role';
  end if;

  if new.role = 'officer' and new.approval_status = 'approved' and not exists (
    select 1 from public.officer_directory d
    where upper(btrim(d.officer_id)) = upper(btrim(new.officer_id))
      and lower(btrim(d.full_name)) = lower(btrim(new.full_name))
      and d.department = new.department
  ) then
    raise exception 'Officer ID, name and department do not match the official directory';
  end if;
  return new;
end $$;

create or replace trigger enforce_officer_approval
  before insert or update of role, approval_status, officer_id, full_name, department
  on public.user_profiles
  for each row execute function public.enforce_officer_approval();

-- 2. Remove write permissions from browser-level keys (the backend key is not affected)
revoke insert, update, delete, truncate on public.user_profiles from anon, authenticated;
revoke all on public.officer_directory from anon, authenticated;

commit;