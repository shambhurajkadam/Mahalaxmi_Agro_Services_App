-- Shop location for the farmer "Find Our Shop" page (Google Maps).
-- One row (id = 1). Anyone may READ it (farmers have no login); only the owner may change it,
-- through save_shop_location(). Applied to the project as migration v5_15_shop_settings.

create table if not exists public.shop_settings (
  id          smallint primary key default 1 check (id = 1),
  address     text not null default '' check (char_length(address) <= 400),
  latitude    numeric check (latitude  between -90  and 90),
  longitude   numeric check (longitude between -180 and 180),
  place_id    text check (place_id is null or char_length(place_id) <= 300),
  updated_by  uuid references auth.users (id) on delete set null,
  updated_at  timestamptz not null default now(),
  check ((latitude is null) = (longitude is null))
);

alter table public.shop_settings enable row level security;

-- Read for everyone; there is no insert/update/delete policy, so direct writes are refused.
create policy shop_settings_public_read on public.shop_settings
  for select to anon, authenticated using (true);

revoke all on public.shop_settings from public, anon, authenticated;
grant select on public.shop_settings to anon, authenticated;

-- Start from the pin the owner may already have typed into the older `settings` table.
insert into public.shop_settings (id, address, latitude, longitude)
select 1,
       coalesce((select value #>> '{}' from public.settings where key = 'address_en'), ''),
       case when (select value #>> '{}' from public.settings where key = 'shop_lat') ~ '^-?[0-9]+(\.[0-9]+)?$'
             and (select value #>> '{}' from public.settings where key = 'shop_lng') ~ '^-?[0-9]+(\.[0-9]+)?$'
            then (select (value #>> '{}')::numeric from public.settings where key = 'shop_lat') end,
       case when (select value #>> '{}' from public.settings where key = 'shop_lat') ~ '^-?[0-9]+(\.[0-9]+)?$'
             and (select value #>> '{}' from public.settings where key = 'shop_lng') ~ '^-?[0-9]+(\.[0-9]+)?$'
            then (select (value #>> '{}')::numeric from public.settings where key = 'shop_lng') end
on conflict (id) do nothing;

-- Every change is recorded in the audit log (who, when, before, after).
create or replace trigger shop_settings_audit
  after insert or update on public.shop_settings
  for each row execute function app_private.audit_row();

create or replace function public.save_shop_location(
  p_address text, p_latitude numeric, p_longitude numeric, p_place_id text default null)
returns jsonb
language plpgsql security definer set search_path = ''
as $$
declare r public.shop_settings; v_lat numeric; v_lng numeric; v_addr text := left(btrim(coalesce(p_address, '')), 400);
begin
  if not app_private.is_owner() then raise exception 'permission_denied: owner only' using errcode = '42501'; end if;
  if (p_latitude is null) <> (p_longitude is null) then raise exception 'invalid_coordinates'; end if;
  if p_latitude is not null then
    if p_latitude < -90 or p_latitude > 90 or p_longitude < -180 or p_longitude > 180 then raise exception 'invalid_coordinates'; end if;
    v_lat := round(p_latitude, 6); v_lng := round(p_longitude, 6);
  end if;
  update public.shop_settings s set address = v_addr, latitude = v_lat, longitude = v_lng,
         place_id = nullif(left(btrim(coalesce(p_place_id, '')), 300), ''), updated_by = (select auth.uid()), updated_at = now()
   where s.id = 1 returning * into r;
  -- keep the older public `settings` keys in step so nothing else shows a stale pin
  insert into public.settings (key, value, is_public, updated_by)
  values ('shop_lat', to_jsonb(coalesce(v_lat::text, '')), true, (select auth.uid()))
  on conflict (key) do update set value = excluded.value, updated_by = excluded.updated_by, updated_at = now();
  insert into public.settings (key, value, is_public, updated_by)
  values ('shop_lng', to_jsonb(coalesce(v_lng::text, '')), true, (select auth.uid()))
  on conflict (key) do update set value = excluded.value, updated_by = excluded.updated_by, updated_at = now();
  return to_jsonb(r) - 'updated_by';
end $$;

revoke all on function public.save_shop_location(text, numeric, numeric, text) from public, anon;
grant execute on function public.save_shop_location(text, numeric, numeric, text) to authenticated;

-- Farmers' phones hear about a moved pin straight away.
alter publication supabase_realtime add table public.shop_settings;
