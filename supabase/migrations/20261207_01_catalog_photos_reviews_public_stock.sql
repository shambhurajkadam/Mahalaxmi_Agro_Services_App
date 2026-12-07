-- Mahalaxmi Agro Services: farmer-facing catalogue upgrade.
-- Adds: product photos, customer reviews + owner's initial rating, public stock status
-- (quantity hidden unless the owner switches it on), realtime for all of them, and
-- closes direct farmer access to the inventory table.
-- Safe to run once on top of the v2_* schema. Run in the Supabase SQL editor or apply as a migration.

-- ---------------------------------------------------------------------------
-- 1. New product columns
-- ---------------------------------------------------------------------------
alter table public.products
  add column if not exists subcategory text not null default '' check (char_length(subcategory) <= 80),
  add column if not exists owner_rating numeric(2,1) check (owner_rating is null or (owner_rating >= 0 and owner_rating <= 5)),
  add column if not exists owner_rating_count integer not null default 0 check (owner_rating_count >= 0 and owner_rating_count <= 1000000);

-- Only the owner may set the shop's own starting rating (staff with product rights cannot,
-- even by writing to the table directly). Server-side jobs (no signed-in user) are allowed.
create or replace function app_private.guard_owner_rating() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if (select auth.uid()) is null or app_private.is_owner() then return new; end if;
  if tg_op = 'INSERT' then
    if new.owner_rating is not null or new.owner_rating_count <> 0 then
      raise exception 'permission_denied: owner_rating' using errcode = '42501';
    end if;
  elsif new.owner_rating is distinct from old.owner_rating
     or new.owner_rating_count is distinct from old.owner_rating_count then
    raise exception 'permission_denied: owner_rating' using errcode = '42501';
  end if;
  return new;
end $$;

drop trigger if exists products_guard_owner_rating on public.products;
create trigger products_guard_owner_rating before insert or update on public.products
  for each row execute function app_private.guard_owner_rating();

-- ---------------------------------------------------------------------------
-- 2. Public stock status (what farmers may see)
-- ---------------------------------------------------------------------------
create table if not exists public.public_stock (
  variant_id uuid primary key references public.product_variants(id) on delete cascade,
  status text not null check (status in ('in', 'low', 'out')),
  quantity numeric(12,3),                -- filled only while the owner allows public quantities
  updated_at timestamptz not null default now()
);
alter table public.public_stock enable row level security;

drop policy if exists public_stock_read on public.public_stock;
create policy public_stock_read on public.public_stock for select to anon, authenticated using (
  (select app_private.is_team())
  or exists (
    select 1 from public.product_variants v join public.products p on p.id = v.product_id
    where v.id = public_stock.variant_id and v.is_active and p.is_published and p.archived_at is null)
);
revoke all on public.public_stock from anon, authenticated;
grant select on public.public_stock to anon, authenticated;

create or replace function app_private.refresh_public_stock(p_variant uuid default null) returns void
language plpgsql security definer set search_path = '' as $$
declare v_show boolean;
begin
  v_show := coalesce((select (s.value #>> '{}') = 'true' from public.settings s
                      where s.key = 'show_public_stock_quantity'), false);
  insert into public.public_stock as ps (variant_id, status, quantity)
  select v.id,
         case when i.quantity <= 0 then 'out' when i.quantity <= v.min_stock then 'low' else 'in' end,
         case when v_show then i.quantity end
  from public.product_variants v join public.inventory i on i.variant_id = v.id
  where p_variant is null or v.id = p_variant
  on conflict (variant_id) do update
    set status = excluded.status, quantity = excluded.quantity, updated_at = now()
    where (ps.status, ps.quantity) is distinct from (excluded.status, excluded.quantity);
end $$;

create or replace function app_private.trg_inventory_public_stock() returns trigger
language plpgsql security definer set search_path = '' as $$
begin perform app_private.refresh_public_stock(new.variant_id); return null; end $$;
create or replace function app_private.trg_variant_public_stock() returns trigger
language plpgsql security definer set search_path = '' as $$
begin perform app_private.refresh_public_stock(new.id); return null; end $$;
create or replace function app_private.trg_settings_public_stock() returns trigger
language plpgsql security definer set search_path = '' as $$
begin perform app_private.refresh_public_stock(null); return null; end $$;

drop trigger if exists inventory_public_stock on public.inventory;
create trigger inventory_public_stock after insert or update of quantity on public.inventory
  for each row execute function app_private.trg_inventory_public_stock();
drop trigger if exists product_variants_public_stock on public.product_variants;
create trigger product_variants_public_stock after update of min_stock, is_active on public.product_variants
  for each row execute function app_private.trg_variant_public_stock();
drop trigger if exists settings_public_stock on public.settings;
create trigger settings_public_stock after insert or update of value on public.settings
  for each row when (new.key = 'show_public_stock_quantity')
  execute function app_private.trg_settings_public_stock();

insert into public.settings (key, value, is_public)
values ('show_public_stock_quantity', 'false'::jsonb, false)
on conflict (key) do nothing;

select app_private.refresh_public_stock(null);

-- Farmers never read the inventory table itself any more; they read public_stock.
drop policy if exists inventory_read on public.inventory;
create policy inventory_read on public.inventory for select to authenticated using ((select app_private.is_team()));
revoke select on public.inventory from anon;

-- ---------------------------------------------------------------------------
-- 3. Product photos (several per product; the first one is the main photo)
-- ---------------------------------------------------------------------------
create table if not exists public.product_images (
  id uuid primary key default gen_random_uuid(),
  product_id uuid not null references public.products(id) on delete cascade,
  path text not null check (path ~ '^products/[A-Za-z0-9._-]+$'),
  sort_order integer not null default 0,
  created_by uuid default auth.uid(),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (path)
);
create index if not exists product_images_product_idx on public.product_images (product_id, sort_order);
alter table public.product_images enable row level security;

drop policy if exists product_images_read on public.product_images;
create policy product_images_read on public.product_images for select to anon, authenticated using (
  (select app_private.is_team())
  or exists (select 1 from public.products p
             where p.id = product_images.product_id and p.is_published and p.archived_at is null)
);
drop policy if exists product_images_insert on public.product_images;
create policy product_images_insert on public.product_images for insert to authenticated
  with check ((select app_private.has_perm('products')));
drop policy if exists product_images_update on public.product_images;
create policy product_images_update on public.product_images for update to authenticated
  using ((select app_private.has_perm('products'))) with check ((select app_private.has_perm('products')));
drop policy if exists product_images_delete on public.product_images;
create policy product_images_delete on public.product_images for delete to authenticated
  using ((select app_private.has_perm('products')));
revoke all on public.product_images from anon, authenticated;
grant select on public.product_images to anon;
grant select, insert, update, delete on public.product_images to authenticated;

create or replace function app_private.guard_product_images() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if (select count(*) from public.product_images where product_id = new.product_id and path <> new.path) >= 8 then
    raise exception 'too_many_images';
  end if;
  return new;
end $$;
drop trigger if exists product_images_guard on public.product_images;
create trigger product_images_guard before insert on public.product_images
  for each row execute function app_private.guard_product_images();

-- products.image_path always mirrors the first photo, so the catalogue keeps working unchanged.
create or replace function app_private.sync_product_image() returns trigger
language plpgsql security definer set search_path = '' as $$
declare v_pid uuid := coalesce(new.product_id, old.product_id); v_path text;
begin
  select i.path into v_path from public.product_images i
  where i.product_id = v_pid order by i.sort_order, i.created_at, i.id limit 1;
  update public.products set image_path = v_path where id = v_pid and image_path is distinct from v_path;
  return null;
end $$;
drop trigger if exists product_images_sync on public.product_images;
create trigger product_images_sync after insert or update of sort_order, path or delete on public.product_images
  for each row execute function app_private.sync_product_image();
drop trigger if exists product_images_touch on public.product_images;
create trigger product_images_touch before update on public.product_images
  for each row execute function app_private.touch_updated_at();
drop trigger if exists product_images_audit on public.product_images;
create trigger product_images_audit after insert or update or delete on public.product_images
  for each row execute function app_private.audit_row();

-- ---------------------------------------------------------------------------
-- 4. Customer reviews (the owner's starting rating lives on products and is shown separately)
-- ---------------------------------------------------------------------------
create table if not exists public.product_reviews (
  id uuid primary key default gen_random_uuid(),
  product_id uuid not null references public.products(id) on delete cascade,
  reviewer_name text not null check (char_length(btrim(reviewer_name)) between 2 and 60),
  rating smallint not null check (rating between 1 and 5),
  comment text not null default '' check (char_length(comment) <= 1000),
  verified_purchase boolean not null default false,
  status text not null default 'published' check (status in ('published', 'hidden')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists product_reviews_product_idx on public.product_reviews (product_id, created_at desc);

-- Reviewer phone numbers stay in a team-only table (used to stop one person reviewing a product twice).
create table if not exists public.product_review_contacts (
  review_id uuid primary key references public.product_reviews(id) on delete cascade,
  product_id uuid not null references public.products(id) on delete cascade,
  phone text not null check (phone ~ '^[6-9][0-9]{9}$'),
  created_at timestamptz not null default now(),
  unique (product_id, phone)
);
alter table public.product_review_contacts enable row level security;
drop policy if exists review_contacts_read on public.product_review_contacts;
create policy review_contacts_read on public.product_review_contacts for select to authenticated
  using ((select app_private.is_team()));
revoke all on public.product_review_contacts from anon, authenticated;
grant select on public.product_review_contacts to authenticated;

alter table public.product_reviews enable row level security;
drop policy if exists product_reviews_read on public.product_reviews;
create policy product_reviews_read on public.product_reviews for select to anon, authenticated using (
  (select app_private.is_team())
  or (status = 'published' and exists (select 1 from public.products p
        where p.id = product_reviews.product_id and p.is_published and p.archived_at is null))
);
drop policy if exists product_reviews_moderate on public.product_reviews;
create policy product_reviews_moderate on public.product_reviews for update to authenticated
  using ((select app_private.has_perm('products'))) with check ((select app_private.has_perm('products')));
drop policy if exists product_reviews_delete on public.product_reviews;
create policy product_reviews_delete on public.product_reviews for delete to authenticated
  using ((select app_private.is_owner()));
revoke all on public.product_reviews from anon, authenticated;
grant select on public.product_reviews to anon, authenticated;
grant update (status) on public.product_reviews to authenticated;   -- moderation only; text cannot be edited
grant delete on public.product_reviews to authenticated;

drop trigger if exists product_reviews_touch on public.product_reviews;
create trigger product_reviews_touch before update on public.product_reviews
  for each row execute function app_private.touch_updated_at();
drop trigger if exists product_reviews_audit on public.product_reviews;
create trigger product_reviews_audit after update or delete on public.product_reviews
  for each row execute function app_private.audit_row();

create or replace view public.product_rating_summary with (security_invoker = true) as
  select r.product_id, count(*)::int as review_count, round(avg(r.rating)::numeric, 1) as avg_rating
  from public.product_reviews r where r.status = 'published' group by r.product_id;
revoke all on public.product_rating_summary from anon, authenticated;
grant select on public.product_rating_summary to anon, authenticated;

-- ---------------------------------------------------------------------------
-- 5. The farmer catalogue view now reads public stock instead of the inventory table
-- ---------------------------------------------------------------------------
create or replace view public.catalog_view with (security_invoker = true) as
 select v.id as variant_id, p.id as product_id, p.name, p.name_mr, p.name_hi,
        p.description, p.description_mr, p.description_hi, p.usage_info, p.image_path,
        p.gst_rate, p.is_featured, p.offer_text, p.created_at,
        c.id as category_id, c.name_en as category_en, c.name_mr as category_mr, c.name_hi as category_hi,
        b.name as brand, v.label, v.unit, v.mrp, v.selling_price, v.discount_percent,
        round(v.selling_price * (1::numeric - v.discount_percent / 100::numeric), 2) as final_price,
        ps.quantity,
        ps.status as stock_status,
        ps.updated_at as stock_updated_at,
        p.subcategory, p.owner_rating, p.owner_rating_count,
        rs.avg_rating, coalesce(rs.review_count, 0) as review_count,
        v.sku, p.updated_at as product_updated_at
 from public.product_variants v
   join public.products p on p.id = v.product_id
   join public.categories c on c.id = p.category_id
   left join public.brands b on b.id = p.brand_id
   join public.public_stock ps on ps.variant_id = v.id
   left join public.product_rating_summary rs on rs.product_id = p.id
 where p.is_published and p.archived_at is null and v.is_active and c.is_active;
revoke all on public.catalog_view from anon, authenticated;
grant select on public.catalog_view to anon, authenticated;

-- ---------------------------------------------------------------------------
-- 6. Realtime: every change farmers care about is broadcast
-- ---------------------------------------------------------------------------
do $$
declare t text;
begin
  foreach t in array array['public_stock', 'product_images', 'product_reviews', 'brands'] loop
    if not exists (select 1 from pg_publication_tables
                   where pubname = 'supabase_realtime' and schemaname = 'public' and tablename = t) then
      execute format('alter publication supabase_realtime add table public.%I', t);
    end if;
  end loop;
end $$;

-- ---------------------------------------------------------------------------
-- 7. Categories: the 13 shop categories (the owner can add more in the app)
-- ---------------------------------------------------------------------------
update public.categories set name_en = 'Drip Irrigation' where name_en = 'Drip Irrigation Products';
update public.categories set is_active = false
where name_en = 'Farming Accessories'
  and not exists (select 1 from public.products p where p.category_id = categories.id);
