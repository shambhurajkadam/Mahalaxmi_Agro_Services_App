-- Staff accounts (created by the owner with a Login ID + password), team list, shop settings.
-- Everything is checked inside the database: the app only passes values along.

-- ------------------------------------------------------------------ team list
-- Owner: full list with permissions. Staff: names only (so stock history can show who changed what).
create or replace function public.list_team()
returns table (
  user_id uuid, full_name text, login_id text, role text, is_active boolean,
  can_products boolean, can_stock boolean, can_billing boolean,
  can_customers boolean, can_purchases boolean, can_credit boolean
)
language plpgsql stable security definer set search_path = ''
as $$
begin
  if not app_private.is_team() then
    raise exception 'permission_denied' using errcode = '42501';
  end if;
  if app_private.is_owner() then
    return query
      select p.id, p.full_name,
             coalesce(u.raw_user_meta_data ->> 'login_id', split_part(u.email, '@', 1)),
             p.role, p.is_active,
             coalesce(s.can_products, false), coalesce(s.can_stock, false), coalesce(s.can_billing, false),
             coalesce(s.can_customers, false), coalesce(s.can_purchases, false), coalesce(s.can_credit, false)
        from public.profiles p
        join auth.users u on u.id = p.id
        left join public.staff s on s.user_id = p.id
       where p.role in ('owner', 'staff')
       order by (p.role = 'owner') desc, p.full_name;
  else
    return query
      select p.id, p.full_name, ''::text, p.role, p.is_active,
             false, false, false, false, false, false
        from public.profiles p
       where p.role in ('owner', 'staff')
       order by p.full_name;
  end if;
end $$;

-- ---------------------------------------------------------------- create staff
create or replace function public.create_staff(p_login_id text, p_password text, p_full_name text, p_perms jsonb)
returns uuid
language plpgsql security definer set search_path = ''
as $$
declare
  v_slug  text;
  v_email text;
  v_id    uuid := gen_random_uuid();
  v_name  text := btrim(coalesce(p_full_name, ''));
begin
  if not app_private.is_owner() then
    raise exception 'permission_denied: owner only' using errcode = '42501';
  end if;
  if position('@' in coalesce(p_login_id, '')) > 0 then
    raise exception 'invalid_login_id';
  end if;
  v_slug := btrim(regexp_replace(regexp_replace(lower(btrim(coalesce(p_login_id, ''))), '\s+', '.', 'g'),
                                 '[^a-z0-9._-]', '', 'g'), '.');
  if length(v_slug) < 3 or length(v_slug) > 40 then raise exception 'invalid_login_id'; end if;
  if length(coalesce(p_password, '')) < 8 or length(p_password) > 72 then raise exception 'weak_password'; end if;
  if length(v_name) < 2 or length(v_name) > 120 then raise exception 'invalid_name'; end if;
  v_email := v_slug || '@login.mahalaxmi-agro.app';
  if exists (select 1 from auth.users where lower(email) = v_email) then
    raise exception 'login_id_taken';
  end if;

  insert into auth.users (
    instance_id, id, aud, role, email, encrypted_password, email_confirmed_at,
    confirmation_token, recovery_token, email_change_token_new, email_change,
    raw_app_meta_data, raw_user_meta_data, created_at, updated_at)
  values (
    '00000000-0000-0000-0000-000000000000', v_id, 'authenticated', 'authenticated', v_email,
    extensions.crypt(p_password, extensions.gen_salt('bf')), now(),
    '', '', '', '',
    jsonb_build_object('provider', 'email', 'providers', jsonb_build_array('email'), 'staff_invite', 'true'),
    jsonb_build_object('login_id', btrim(p_login_id), 'full_name', v_name),
    now(), now());

  insert into auth.identities (id, user_id, provider_id, provider, identity_data, last_sign_in_at, created_at, updated_at)
  values (gen_random_uuid(), v_id, v_id::text, 'email',
          jsonb_build_object('sub', v_id::text, 'email', v_email, 'email_verified', true, 'phone_verified', false),
          now(), now(), now());

  -- the sign-up trigger has already created the profile (as a farmer); this makes it staff.
  perform public.provision_staff(v_id, v_name, coalesce(p_perms, '{}'::jsonb));
  update public.staff set created_by = (select auth.uid()) where user_id = v_id;
  return v_id;
end $$;

-- ------------------------------------------------------------- reset password
create or replace function public.reset_staff_password(p_user_id uuid, p_password text)
returns void
language plpgsql security definer set search_path = ''
as $$
begin
  if not app_private.is_owner() then
    raise exception 'permission_denied: owner only' using errcode = '42501';
  end if;
  if length(coalesce(p_password, '')) < 8 or length(p_password) > 72 then raise exception 'weak_password'; end if;
  if not exists (select 1 from public.profiles where id = p_user_id and role = 'staff') then
    raise exception 'staff_not_found';
  end if;
  update auth.users
     set encrypted_password = extensions.crypt(p_password, extensions.gen_salt('bf')), updated_at = now()
   where id = p_user_id;
  -- sign the person out everywhere
  delete from auth.sessions where user_id = p_user_id;
end $$;

-- ----------------------------------------------------- activate / deactivate
-- (set_user_active already exists; this also ends the person's open sessions when switching off)
create or replace function public.set_staff_active(p_user_id uuid, p_active boolean)
returns void
language plpgsql security definer set search_path = ''
as $$
begin
  if not app_private.is_owner() then
    raise exception 'permission_denied: owner only' using errcode = '42501';
  end if;
  update public.profiles set is_active = p_active where id = p_user_id and role = 'staff';
  if not found then raise exception 'staff_not_found'; end if;
  if not p_active then delete from auth.sessions where user_id = p_user_id; end if;
end $$;

-- -------------------------------------------------------------- shop settings
create or replace function public.save_settings(p jsonb)
returns void
language plpgsql security definer set search_path = ''
as $$
declare
  k text; v jsonb; t text; n numeric;
  public_text text[] := array['shop_name_en','shop_name_mr','phone','whatsapp_number','address_en','address_mr','opening_hours'];
  private_text text[] := array['gstin','license_fertilizer','license_pesticide','license_seed'];
begin
  if not app_private.is_owner() then
    raise exception 'permission_denied: owner only' using errcode = '42501';
  end if;
  if jsonb_typeof(p) <> 'object' then raise exception 'invalid_settings'; end if;
  for k, v in select * from jsonb_each(p) loop
    if k = any (public_text) or k = any (private_text) then
      t := left(btrim(coalesce(p ->> k, '')), 300);
      insert into public.settings (key, value, is_public, updated_by)
      values (k, to_jsonb(t), k = any (public_text), (select auth.uid()))
      on conflict (key) do update set value = excluded.value, updated_by = excluded.updated_by, updated_at = now();
    elsif k in ('shop_lat', 'shop_lng') then
      t := btrim(coalesce(p ->> k, ''));
      if t <> '' then
        begin n := t::numeric; exception when others then raise exception 'invalid_coordinates'; end;
        if (k = 'shop_lat' and abs(n) > 90) or (k = 'shop_lng' and abs(n) > 180) then
          raise exception 'invalid_coordinates';
        end if;
        t := n::text;
      end if;
      insert into public.settings (key, value, is_public, updated_by)
      values (k, to_jsonb(t), true, (select auth.uid()))
      on conflict (key) do update set value = excluded.value, updated_by = excluded.updated_by, updated_at = now();
    elsif k = 'show_public_stock_quantity' then
      if jsonb_typeof(v) <> 'boolean' then raise exception 'invalid_settings'; end if;
      insert into public.settings (key, value, is_public, updated_by)
      values (k, v, false, (select auth.uid()))
      on conflict (key) do update set value = excluded.value, updated_by = excluded.updated_by, updated_at = now();
    elsif k = 'expiry_alert_days' then
      begin n := (p ->> k)::numeric; exception when others then raise exception 'invalid_settings'; end;
      if n < 1 or n > 365 or n <> trunc(n) then raise exception 'invalid_settings'; end if;
      insert into public.settings (key, value, is_public, updated_by)
      values (k, to_jsonb(n::int), false, (select auth.uid()))
      on conflict (key) do update set value = excluded.value, updated_by = excluded.updated_by, updated_at = now();
    else
      raise exception 'unknown_setting: %', k;
    end if;
  end loop;
end $$;

-- Only signed-in users may call these (each one checks the role itself); never anonymous visitors.
revoke all on function public.list_team() from public, anon;
revoke all on function public.create_staff(text, text, text, jsonb) from public, anon;
revoke all on function public.reset_staff_password(uuid, text) from public, anon;
revoke all on function public.set_staff_active(uuid, boolean) from public, anon;
revoke all on function public.save_settings(jsonb) from public, anon;
grant execute on function public.list_team() to authenticated;
grant execute on function public.create_staff(text, text, text, jsonb) to authenticated;
grant execute on function public.reset_staff_password(uuid, text) to authenticated;
grant execute on function public.set_staff_active(uuid, boolean) to authenticated;
grant execute on function public.save_settings(jsonb) to authenticated;
