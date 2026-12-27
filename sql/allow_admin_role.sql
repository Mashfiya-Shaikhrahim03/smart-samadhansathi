-- 04 Allows a third account type, 'admin', in user_profiles.role. Safe to run again.
alter table public.user_profiles drop constraint if exists user_profiles_role_check;
alter table public.user_profiles add constraint user_profiles_role_check
  check (role = any (array['citizen', 'officer', 'admin']));