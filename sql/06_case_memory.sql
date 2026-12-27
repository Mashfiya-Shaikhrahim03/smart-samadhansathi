-- 06 Case Memory (RAG). Needs the extension "vector" (pgvector) which Supabase provides. Run after the dataset is loaded.
-- Case Memory (RAG): a vector search over the Mock Grievance History.
-- Adds an extension, one table and one function. Changes nothing that exists. Safe to run again.
create extension if not exists vector with schema extensions;

-- One 768-number "meaning fingerprint" per historical complaint (filled by scripts/build_case_memory.py)
create table if not exists public.case_memory (
  grievance_id text primary key,            -- same id as mock_grievance_history.grievance_id
  embedding    extensions.vector(768) not null,
  created_at   timestamptz not null default now()
);
alter table public.case_memory enable row level security;
revoke all on public.case_memory from anon, authenticated;   -- backend key only

-- Top-k most similar past cases, with how they were handled
create or replace function public.match_case_memory(
  query_embedding extensions.vector(768),
  match_count     int  default 3,
  only_department text default null)
returns table (grievance_id text, similarity double precision, subcategory text, locality text,
               complaint_text text, resolution_text text, status text, citizen_feedback text,
               priority text, submission_date text, resolution_date text,
               sensitive boolean, identity_hiding boolean, department_id text)
language sql stable set search_path = '' as $$
  select h.grievance_id,
         1 - (m.embedding operator(extensions.<=>) query_embedding),
         h.subcategory, h.broad_location_locality, h.complaint_text, h.resolution_text, h.status,
         h.citizen_feedback, h.priority, h.submission_date, h.resolution_date,
         h.sensitive, h.identity_hiding, h.department_id
  from public.case_memory m
  join public.mock_grievance_history h on h.grievance_id = m.grievance_id
  where only_department is null or h.department_id = only_department
  order by m.embedding operator(extensions.<=>) query_embedding
  limit least(greatest(match_count, 1), 10);
$$;
revoke execute on function public.match_case_memory(extensions.vector, int, text) from public, anon, authenticated;
grant  execute on function public.match_case_memory(extensions.vector, int, text) to service_role;