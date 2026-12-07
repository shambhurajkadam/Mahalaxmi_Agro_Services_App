-- Farmer photo gallery (public read of published photos) and three new staff permissions:
--   gallery       upload / edit / delete / publish gallery photos
--   discount      give a discount or change the rate on a bill
--   edit_invoice  correct the customer details or notes on an issued invoice (with a reason, audited)

-- ------------------------------------------------------------------ permissions
alter table public.staff
  add column if not exists can_gallery boolean not null default false,
  add column if not exists can_discount boolean not null default false,
  add column if not exists can_edit_invoice boolean not null default false;

create or replace function app_private.has_perm(perm text)
returns boolean language sql stable security definer set search_path = ''
as $$
  select app_private.is_owner() or exists (
    select 1 from public.profiles p join public.staff s on s.user_id = p.id
    where p.id = (select auth.uid()) and p.role = 'staff' and p.is_active
      and case perm
            when 'products'     then s.can_products
            when 'stock'        then s.can_stock
            when 'billing'      then s.can_billing
            when 'customers'    then s.can_customers
            when 'purchases'    then s.can_purchases
            when 'credit'       then s.can_credit
            when 'gallery'      then s.can_gallery
            when 'discount'     then s.can_discount
            when 'edit_invoice' then s.can_edit_invoice
            else false end)
$$;

create or replace function public.provision_staff(p_user_id uuid, p_full_name text, p_perms jsonb)
returns void language plpgsql security definer set search_path = ''
as $$
begin
  update public.profiles
     set role = 'staff', full_name = left(coalesce(p_full_name, ''), 120), is_active = true
   where id = p_user_id and role <> 'owner';
  if not found then raise exception 'user_not_found_or_owner'; end if;
  insert into public.staff (user_id, can_products, can_stock, can_billing, can_customers, can_purchases, can_credit,
                            can_gallery, can_discount, can_edit_invoice)
  values (p_user_id,
    coalesce((p_perms ->> 'products')::boolean, false),  coalesce((p_perms ->> 'stock')::boolean, false),
    coalesce((p_perms ->> 'billing')::boolean, false),   coalesce((p_perms ->> 'customers')::boolean, false),
    coalesce((p_perms ->> 'purchases')::boolean, false), coalesce((p_perms ->> 'credit')::boolean, false),
    coalesce((p_perms ->> 'gallery')::boolean, false),   coalesce((p_perms ->> 'discount')::boolean, false),
    coalesce((p_perms ->> 'edit_invoice')::boolean, false))
  on conflict (user_id) do update set
    can_products = excluded.can_products, can_stock = excluded.can_stock, can_billing = excluded.can_billing,
    can_customers = excluded.can_customers, can_purchases = excluded.can_purchases, can_credit = excluded.can_credit,
    can_gallery = excluded.can_gallery, can_discount = excluded.can_discount, can_edit_invoice = excluded.can_edit_invoice;
end $$;

create or replace function public.set_staff_permissions(p_user_id uuid, p_perms jsonb)
returns void language plpgsql security definer set search_path = ''
as $$
begin
  if not app_private.is_owner() then raise exception 'permission_denied: owner only' using errcode = '42501'; end if;
  update public.staff set
    can_products     = coalesce((p_perms ->> 'products')::boolean,     can_products),
    can_stock        = coalesce((p_perms ->> 'stock')::boolean,        can_stock),
    can_billing      = coalesce((p_perms ->> 'billing')::boolean,      can_billing),
    can_customers    = coalesce((p_perms ->> 'customers')::boolean,    can_customers),
    can_purchases    = coalesce((p_perms ->> 'purchases')::boolean,    can_purchases),
    can_credit       = coalesce((p_perms ->> 'credit')::boolean,       can_credit),
    can_gallery      = coalesce((p_perms ->> 'gallery')::boolean,      can_gallery),
    can_discount     = coalesce((p_perms ->> 'discount')::boolean,     can_discount),
    can_edit_invoice = coalesce((p_perms ->> 'edit_invoice')::boolean, can_edit_invoice)
  where user_id = p_user_id;
  if not found then raise exception 'staff_not_found'; end if;
end $$;

drop function if exists public.list_team();
create function public.list_team()
returns table(user_id uuid, full_name text, login_id text, role text, is_active boolean,
              can_products boolean, can_stock boolean, can_billing boolean, can_customers boolean,
              can_purchases boolean, can_credit boolean, can_gallery boolean, can_discount boolean, can_edit_invoice boolean)
language plpgsql stable security definer set search_path = ''
as $$
begin
  if not app_private.is_team() then raise exception 'permission_denied' using errcode = '42501'; end if;
  if app_private.is_owner() then
    return query
      select p.id, p.full_name,
             coalesce(u.raw_user_meta_data ->> 'login_id', split_part(u.email, '@', 1)),
             p.role, p.is_active,
             coalesce(s.can_products, false), coalesce(s.can_stock, false), coalesce(s.can_billing, false),
             coalesce(s.can_customers, false), coalesce(s.can_purchases, false), coalesce(s.can_credit, false),
             coalesce(s.can_gallery, false), coalesce(s.can_discount, false), coalesce(s.can_edit_invoice, false)
        from public.profiles p
        join auth.users u on u.id = p.id
        left join public.staff s on s.user_id = p.id
       where p.role in ('owner', 'staff')
       order by (p.role = 'owner') desc, p.full_name;
  else
    return query
      select p.id, p.full_name, ''::text, p.role, p.is_active,
             false, false, false, false, false, false, false, false, false
        from public.profiles p
       where p.role in ('owner', 'staff')
       order by p.full_name;
  end if;
end $$;
revoke all on function public.list_team() from public, anon;
grant execute on function public.list_team() to authenticated;

-- ------------------------------------------------------------------ gallery tables
create table if not exists public.gallery_categories (
  id uuid primary key default gen_random_uuid(),
  slug text unique,
  name_en text not null check (char_length(btrim(name_en)) between 1 and 60),
  name_mr text not null check (char_length(btrim(name_mr)) between 1 and 60),
  name_hi text not null check (char_length(btrim(name_hi)) between 1 and 60),
  sort_order integer not null default 100,
  is_active boolean not null default true,
  is_default boolean not null default false,
  created_by uuid references auth.users(id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.gallery_images (
  id uuid primary key default gen_random_uuid(),
  category_id uuid not null references public.gallery_categories(id) on delete restrict,
  storage_path text not null unique,
  thumb_path text not null,
  title text not null default '' check (char_length(title) <= 120),
  description text not null default '' check (char_length(description) <= 1000),
  display_order integer not null default 0,
  is_published boolean not null default false,
  is_featured boolean not null default false,
  width integer, height integer, bytes integer,
  uploaded_by uuid references auth.users(id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists gallery_images_pub_idx on public.gallery_images (is_published, display_order, created_at desc);
create index if not exists gallery_images_cat_idx on public.gallery_images (category_id);

insert into public.gallery_categories (slug, name_en, name_mr, name_hi, sort_order, is_default) values
  ('shop-photos',   'Shop Photos',          'दुकानाचे फोटो',        'दुकान की तस्वीरें',      10, true),
  ('fertilizers',   'Fertilizers',          'खते',                  'उर्वरक',                  20, true),
  ('pesticides',    'Pesticides',           'कीटकनाशके',            'कीटनाशक',                 30, true),
  ('seeds',         'Seeds',                'बियाणे',               'बीज',                     40, true),
  ('agri-products', 'Agriculture Products', 'शेती उत्पादने',        'कृषि उत्पाद',             50, true),
  ('farming',       'Farming Activities',   'शेतीची कामे',          'खेती की गतिविधियाँ',      60, true),
  ('crops',         'Crop Photos',          'पिकांचे फोटो',         'फसलों की तस्वीरें',       70, true),
  ('new-arrivals',  'New Arrivals',         'नवीन आगमन',            'नया स्टॉक',               80, true),
  ('offers-events', 'Offers and Events',    'ऑफर्स आणि कार्यक्रम',  'ऑफर और कार्यक्रम',        90, true),
  ('other',         'Other Photos',         'इतर फोटो',             'अन्य तस्वीरें',          100, true)
on conflict (slug) do nothing;

create or replace function app_private.gallery_before_write()
returns trigger language plpgsql security definer set search_path = ''
as $$
begin
  new.updated_at := now();
  if tg_op = 'INSERT' and tg_table_name = 'gallery_images' then
    new.uploaded_by := (select auth.uid());
  end if;
  return new;
end $$;

drop trigger if exists gallery_images_write on public.gallery_images;
create trigger gallery_images_write before insert or update on public.gallery_images
  for each row execute function app_private.gallery_before_write();
drop trigger if exists gallery_categories_write on public.gallery_categories;
create trigger gallery_categories_write before insert or update on public.gallery_categories
  for each row execute function app_private.gallery_before_write();

drop trigger if exists gallery_images_audit on public.gallery_images;
create trigger gallery_images_audit after insert or update or delete on public.gallery_images
  for each row execute function app_private.audit_row();

-- A photo that is unpublished or deleted becomes invisible to visitors, so Realtime (which respects
-- row security) would not tell their phones. This one-row table is touched in those cases.
create table if not exists public.gallery_signal (
  id smallint primary key default 1 check (id = 1),
  changed_at timestamptz not null default now()
);
insert into public.gallery_signal (id) values (1) on conflict do nothing;

create or replace function app_private.bump_gallery_signal()
returns trigger language plpgsql security definer set search_path = ''
as $$
begin
  update public.gallery_signal set changed_at = clock_timestamp() where id = 1;
  return null;
end $$;

drop trigger if exists gallery_images_signal on public.gallery_images;
create trigger gallery_images_signal after insert or update or delete on public.gallery_images
  for each statement execute function app_private.bump_gallery_signal();
drop trigger if exists gallery_categories_signal on public.gallery_categories;
create trigger gallery_categories_signal after insert or update or delete on public.gallery_categories
  for each statement execute function app_private.bump_gallery_signal();

-- ------------------------------------------------------------------ row level security
alter table public.gallery_categories enable row level security;
alter table public.gallery_images enable row level security;
alter table public.gallery_signal enable row level security;

drop policy if exists gallery_signal_read on public.gallery_signal;
create policy gallery_signal_read on public.gallery_signal for select to anon, authenticated using (true);

drop policy if exists gallery_cat_read on public.gallery_categories;
create policy gallery_cat_read on public.gallery_categories for select to anon, authenticated
  using (is_active or (select app_private.has_perm('gallery')));
drop policy if exists gallery_cat_insert on public.gallery_categories;
create policy gallery_cat_insert on public.gallery_categories for insert to authenticated
  with check ((select app_private.is_owner()));
drop policy if exists gallery_cat_update on public.gallery_categories;
create policy gallery_cat_update on public.gallery_categories for update to authenticated
  using ((select app_private.is_owner())) with check ((select app_private.is_owner()));
drop policy if exists gallery_cat_delete on public.gallery_categories;
create policy gallery_cat_delete on public.gallery_categories for delete to authenticated
  using ((select app_private.is_owner()) and not is_default);

drop policy if exists gallery_img_read on public.gallery_images;
create policy gallery_img_read on public.gallery_images for select to anon, authenticated
  using ((is_published and exists (select 1 from public.gallery_categories c where c.id = category_id and c.is_active))
         or (select app_private.has_perm('gallery')));
drop policy if exists gallery_img_insert on public.gallery_images;
create policy gallery_img_insert on public.gallery_images for insert to authenticated
  with check ((select app_private.has_perm('gallery')));
drop policy if exists gallery_img_update on public.gallery_images;
create policy gallery_img_update on public.gallery_images for update to authenticated
  using ((select app_private.has_perm('gallery'))) with check ((select app_private.has_perm('gallery')));
drop policy if exists gallery_img_delete on public.gallery_images;
create policy gallery_img_delete on public.gallery_images for delete to authenticated
  using ((select app_private.has_perm('gallery')));

revoke all on public.gallery_categories, public.gallery_images, public.gallery_signal from anon, authenticated;
grant select on public.gallery_categories, public.gallery_images, public.gallery_signal to anon, authenticated;
grant insert, update, delete on public.gallery_categories, public.gallery_images to authenticated;

create or replace function public.reorder_gallery(p_ids uuid[])
returns void language plpgsql security definer set search_path = ''
as $$
begin
  if not app_private.has_perm('gallery') then raise exception 'permission_denied: gallery' using errcode = '42501'; end if;
  if p_ids is null or coalesce(array_length(p_ids, 1), 0) = 0 or array_length(p_ids, 1) > 2000 then
    raise exception 'invalid_order';
  end if;
  update public.gallery_images g set display_order = x.ord::int
    from unnest(p_ids) with ordinality as x(id, ord) where g.id = x.id;
end $$;
revoke all on function public.reorder_gallery(uuid[]) from public, anon;
grant execute on function public.reorder_gallery(uuid[]) to authenticated;

-- ------------------------------------------------------------------ realtime
do $$
declare t text;
begin
  foreach t in array array['gallery_images', 'gallery_categories', 'gallery_signal'] loop
    if not exists (select 1 from pg_publication_tables where pubname = 'supabase_realtime' and schemaname = 'public' and tablename = t) then
      execute format('alter publication supabase_realtime add table public.%I', t);
    end if;
  end loop;
end $$;

-- ------------------------------------------------------------------ storage: private bucket mas-gallery
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('mas-gallery', 'mas-gallery', false, 5242880, array['image/jpeg', 'image/png', 'image/webp'])
on conflict (id) do update set public = false, file_size_limit = excluded.file_size_limit,
  allowed_mime_types = excluded.allowed_mime_types;

drop policy if exists mas_gallery_read on storage.objects;
create policy mas_gallery_read on storage.objects for select to anon, authenticated
  using (bucket_id = 'mas-gallery' and (
    (select app_private.has_perm('gallery'))
    or exists (select 1 from public.gallery_images g join public.gallery_categories c on c.id = g.category_id
               where g.is_published and c.is_active and (g.storage_path = name or g.thumb_path = name))));
drop policy if exists mas_gallery_insert on storage.objects;
create policy mas_gallery_insert on storage.objects for insert to authenticated
  with check (bucket_id = 'mas-gallery' and (select app_private.has_perm('gallery')));
drop policy if exists mas_gallery_update on storage.objects;
create policy mas_gallery_update on storage.objects for update to authenticated
  using (bucket_id = 'mas-gallery' and (select app_private.has_perm('gallery')))
  with check (bucket_id = 'mas-gallery' and (select app_private.has_perm('gallery')));
drop policy if exists mas_gallery_delete on storage.objects;
create policy mas_gallery_delete on storage.objects for delete to authenticated
  using (bucket_id = 'mas-gallery' and (select app_private.has_perm('gallery')));
