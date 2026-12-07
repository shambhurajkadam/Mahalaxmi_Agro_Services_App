-- A product that is unpublished/archived/deleted becomes invisible to visitors, so Realtime
-- (which respects row security) would not tell their phones about it. This one-row table is
-- touched in those cases, and every open farmer screen listens to it.
create table if not exists public.catalog_signal (
  id smallint primary key default 1 check (id = 1),
  changed_at timestamptz not null default now()
);
insert into public.catalog_signal (id) values (1) on conflict do nothing;
alter table public.catalog_signal enable row level security;
drop policy if exists catalog_signal_read on public.catalog_signal;
create policy catalog_signal_read on public.catalog_signal for select to anon, authenticated using (true);
revoke all on public.catalog_signal from anon, authenticated;
grant select on public.catalog_signal to anon, authenticated;

create or replace function app_private.bump_catalog_signal()
returns trigger language plpgsql security definer set search_path = ''
as $$
begin
  update public.catalog_signal set changed_at = clock_timestamp() where id = 1;
  return null;
end $$;

drop trigger if exists products_signal_upd on public.products;
create trigger products_signal_upd after update on public.products
  for each row when (old.is_published is distinct from new.is_published or old.archived_at is distinct from new.archived_at)
  execute function app_private.bump_catalog_signal();
drop trigger if exists products_signal_del on public.products;
create trigger products_signal_del after delete on public.products
  for each row execute function app_private.bump_catalog_signal();

drop trigger if exists variants_signal_upd on public.product_variants;
create trigger variants_signal_upd after update on public.product_variants
  for each row when (old.is_active is distinct from new.is_active)
  execute function app_private.bump_catalog_signal();
drop trigger if exists variants_signal_del on public.product_variants;
create trigger variants_signal_del after delete on public.product_variants
  for each row execute function app_private.bump_catalog_signal();

drop trigger if exists categories_signal_upd on public.categories;
create trigger categories_signal_upd after update on public.categories
  for each row when (old.is_active is distinct from new.is_active)
  execute function app_private.bump_catalog_signal();
drop trigger if exists categories_signal_del on public.categories;
create trigger categories_signal_del after delete on public.categories
  for each row execute function app_private.bump_catalog_signal();

do $$ begin
  if not exists (select 1 from pg_publication_tables where pubname = 'supabase_realtime' and schemaname = 'public' and tablename = 'catalog_signal') then
    alter publication supabase_realtime add table public.catalog_signal;
  end if;
end $$;
