-- WhatsApp invoice sending through the official WhatsApp Business Platform (Cloud API).
--
-- What lives here:  the customer's WhatsApp number + consent, the shop's WhatsApp settings (ids only: the access token is an Edge
-- Function secret and never reaches the database or the app), a log of every sending attempt, the delivery-status events the
-- webhook receives, and the functions that decide who may send what.
--
-- Who may do what (nothing is trusted from the browser):
--   owner                     settings, test connection, everything below
--   staff with 'billing'      send / resend / retry an invoice or receipt, see the sending history
--   staff with 'customers' or 'billing'   edit a customer's WhatsApp number and consent
--   the Edge Functions (service role)     record the result of a send and the delivery statuses from Meta

-- ------------------------------------------------------------------ customers: number + consent
alter table public.customers
  add column if not exists whatsapp_number     text,
  add column if not exists whatsapp_consent    boolean not null default false,
  add column if not exists whatsapp_consent_at timestamptz,
  add column if not exists whatsapp_consent_by uuid;

alter table public.customers drop constraint if exists customers_whatsapp_number_chk;
alter table public.customers add constraint customers_whatsapp_number_chk
  check (whatsapp_number is null or whatsapp_number ~ '^\+[1-9][0-9]{7,14}$');
alter table public.customers drop constraint if exists customers_whatsapp_consent_chk;
alter table public.customers add constraint customers_whatsapp_consent_chk
  check (not whatsapp_consent or whatsapp_number is not null);

-- Who agreed and when is written here, never taken from the caller.
create or replace function app_private.customers_whatsapp_consent()
returns trigger language plpgsql security definer set search_path = ''
as $$
begin
  if not new.whatsapp_consent then
    new.whatsapp_consent_at := null;
    new.whatsapp_consent_by := null;
  elsif tg_op = 'INSERT' then
    new.whatsapp_consent_at := now();
    new.whatsapp_consent_by := (select auth.uid());
  elsif not old.whatsapp_consent or new.whatsapp_number is distinct from old.whatsapp_number then
    new.whatsapp_consent_at := now();
    new.whatsapp_consent_by := (select auth.uid());
  else
    new.whatsapp_consent_at := old.whatsapp_consent_at;
    new.whatsapp_consent_by := old.whatsapp_consent_by;
  end if;
  return new;
end $$;

drop trigger if exists customers_whatsapp_consent on public.customers;
create trigger customers_whatsapp_consent before insert or update on public.customers
  for each row execute function app_private.customers_whatsapp_consent();

-- ------------------------------------------------------------------ settings (ids only, no secrets)
create table if not exists public.whatsapp_settings (
  id                    smallint primary key default 1 check (id = 1),
  business_phone        text not null default '' check (business_phone = '' or business_phone ~ '^\+[1-9][0-9]{7,14}$'),
  phone_number_id       text not null default '' check (phone_number_id = '' or phone_number_id ~ '^[0-9]{5,25}$'),
  waba_id               text not null default '' check (waba_id = '' or waba_id ~ '^[0-9]{5,25}$'),
  api_version           text not null default 'v21.0' check (api_version ~ '^v[0-9]{2}\.[0-9]$'),
  invoice_template      text not null default 'invoice_pdf_en' check (invoice_template ~ '^[a-z0-9_]{1,100}$'),
  receipt_template      text not null default 'payment_receipt_en' check (receipt_template ~ '^[a-z0-9_]{1,100}$'),
  template_language     text not null default 'en' check (template_language ~ '^[a-z]{2,3}(_[A-Z]{2})?$'),
  auto_invoice          boolean not null default false,
  auto_receipt          boolean not null default false,
  connection_status     text not null default 'not_configured' check (connection_status in ('not_configured', 'connected', 'failed')),
  connection_detail     text not null default '',
  connection_checked_at timestamptz,
  updated_by            uuid,
  updated_at            timestamptz not null default now()
);
insert into public.whatsapp_settings (id) values (1) on conflict (id) do nothing;
alter table public.whatsapp_settings enable row level security;   -- no policy: only the functions below touch it
revoke all on public.whatsapp_settings from public, anon, authenticated;

-- ------------------------------------------------------------------ one row per sending attempt
create table if not exists public.whatsapp_messages (
  id                uuid primary key default gen_random_uuid(),
  request_id        uuid not null unique,                       -- the same request never sends twice
  kind              text not null check (kind in ('invoice', 'receipt', 'test')),
  source            text not null check (source in ('auto', 'manual', 'resend', 'retry')),
  invoice_id        uuid references public.invoices (id) on delete restrict,
  customer_id       uuid references public.customers (id) on delete set null,
  payment_record_id uuid references public.payment_records (id) on delete set null,
  to_number         text not null check (to_number ~ '^\+[1-9][0-9]{7,14}$'),
  consent_basis     text not null check (consent_basis in ('customer_consent', 'staff_confirmed')),
  template_name     text not null,
  template_language text not null,
  status            text not null default 'sending' check (status in ('pending', 'sending', 'sent', 'delivered', 'read', 'failed')),
  attempt           integer not null default 1,
  retry_of          uuid references public.whatsapp_messages (id) on delete set null,
  wa_message_id     text unique,
  error_code        text,
  error_text        text,
  invoice_revision  integer,
  amounts           jsonb not null default '{}'::jsonb,         -- what the customer was told (total / paid / balance)
  document_name     text,
  pdf_path          text,                                       -- the exact PDF that was sent (private storage)
  pdf_bytes         integer,
  sent_by           uuid,
  sent_by_name      text,
  created_at        timestamptz not null default now(),
  sent_at           timestamptz,
  delivered_at      timestamptz,
  read_at           timestamptz,
  failed_at         timestamptz,
  updated_at        timestamptz not null default now()
);
create index if not exists whatsapp_messages_invoice_idx on public.whatsapp_messages (invoice_id, created_at desc);
create index if not exists whatsapp_messages_customer_idx on public.whatsapp_messages (customer_id);
alter table public.whatsapp_messages enable row level security;
revoke all on public.whatsapp_messages from public, anon, authenticated;

-- every status Meta tells us about (a status can arrive before we have stored the message id: it waits with message_id null)
create table if not exists public.whatsapp_events (
  id            bigint generated always as identity primary key,
  message_id    uuid references public.whatsapp_messages (id) on delete cascade,
  wa_message_id text,
  event         text not null,
  occurred_at   timestamptz not null default now(),
  error         jsonb,
  payload       jsonb,
  created_at    timestamptz not null default now()
);
create index if not exists whatsapp_events_message_idx on public.whatsapp_events (message_id);
create index if not exists whatsapp_events_wa_idx on public.whatsapp_events (wa_message_id) where message_id is null;
alter table public.whatsapp_events enable row level security;
revoke all on public.whatsapp_events from public, anon, authenticated;

-- private copy of every PDF that was sent (only the Edge Function, with the service role, can write or read it)
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('whatsapp-invoices', 'whatsapp-invoices', false, 5242880, array['application/pdf'])
on conflict (id) do nothing;

-- ------------------------------------------------------------------ settings functions
create or replace function public.get_whatsapp_settings()
returns jsonb language plpgsql stable security definer set search_path = ''
as $$
declare s public.whatsapp_settings%rowtype;
begin
  if not app_private.is_owner() then raise exception 'permission_denied: owner only' using errcode = '42501'; end if;
  select * into s from public.whatsapp_settings where id = 1;
  return jsonb_build_object(
    'business_phone', s.business_phone, 'phone_number_id', s.phone_number_id, 'waba_id', s.waba_id, 'api_version', s.api_version,
    'invoice_template', s.invoice_template, 'receipt_template', s.receipt_template, 'template_language', s.template_language,
    'auto_invoice', s.auto_invoice, 'auto_receipt', s.auto_receipt, 'connection_status', s.connection_status,
    'connection_detail', s.connection_detail, 'connection_checked_at', s.connection_checked_at);
end $$;

-- what the billing screen needs to know (no ids): is it set up, and is automatic sending on
create or replace function public.get_whatsapp_status()
returns jsonb language plpgsql stable security definer set search_path = ''
as $$
declare s public.whatsapp_settings%rowtype;
begin
  if not (app_private.has_perm('billing') or app_private.has_perm('customers')) then
    raise exception 'permission_denied: billing' using errcode = '42501';
  end if;
  select * into s from public.whatsapp_settings where id = 1;
  return jsonb_build_object(
    'configured', s.phone_number_id <> '',
    'connected', s.connection_status = 'connected',
    'auto_invoice', s.auto_invoice and s.connection_status = 'connected',
    'auto_receipt', s.auto_receipt and s.connection_status = 'connected');
end $$;

create or replace function public.save_whatsapp_settings(p_data jsonb)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare
  s public.whatsapp_settings%rowtype;
  n public.whatsapp_settings%rowtype;
  v_ids_changed boolean;
begin
  if not app_private.is_owner() then raise exception 'permission_denied: owner only' using errcode = '42501'; end if;
  if p_data is null or jsonb_typeof(p_data) <> 'object' then raise exception 'invalid_whatsapp_settings: data'; end if;
  select * into s from public.whatsapp_settings where id = 1 for update;
  n := s;
  n.business_phone    := coalesce(btrim(p_data ->> 'business_phone'), s.business_phone);
  n.phone_number_id   := coalesce(btrim(p_data ->> 'phone_number_id'), s.phone_number_id);
  n.waba_id           := coalesce(btrim(p_data ->> 'waba_id'), s.waba_id);
  n.api_version       := coalesce(nullif(btrim(p_data ->> 'api_version'), ''), s.api_version);
  n.invoice_template  := coalesce(nullif(btrim(p_data ->> 'invoice_template'), ''), s.invoice_template);
  n.receipt_template  := coalesce(nullif(btrim(p_data ->> 'receipt_template'), ''), s.receipt_template);
  n.template_language := coalesce(nullif(btrim(p_data ->> 'template_language'), ''), s.template_language);
  n.auto_invoice      := coalesce((p_data ->> 'auto_invoice')::boolean, s.auto_invoice);
  n.auto_receipt      := coalesce((p_data ->> 'auto_receipt')::boolean, s.auto_receipt);
  if n.business_phone <> '' and n.business_phone !~ '^\+[1-9][0-9]{7,14}$' then raise exception 'invalid_whatsapp_settings: business_phone'; end if;
  if n.phone_number_id <> '' and n.phone_number_id !~ '^[0-9]{5,25}$' then raise exception 'invalid_whatsapp_settings: phone_number_id'; end if;
  if n.waba_id <> '' and n.waba_id !~ '^[0-9]{5,25}$' then raise exception 'invalid_whatsapp_settings: waba_id'; end if;
  if n.api_version !~ '^v[0-9]{2}\.[0-9]$' then raise exception 'invalid_whatsapp_settings: api_version'; end if;
  if n.invoice_template !~ '^[a-z0-9_]{1,100}$' or n.receipt_template !~ '^[a-z0-9_]{1,100}$' then raise exception 'invalid_whatsapp_settings: template'; end if;
  if n.template_language !~ '^[a-z]{2,3}(_[A-Z]{2})?$' then raise exception 'invalid_whatsapp_settings: language'; end if;
  -- a different phone number id / version / template means the old connection test no longer counts
  v_ids_changed := n.phone_number_id is distinct from s.phone_number_id or n.api_version is distinct from s.api_version
                   or n.invoice_template is distinct from s.invoice_template or n.receipt_template is distinct from s.receipt_template
                   or n.template_language is distinct from s.template_language;
  if v_ids_changed then
    n.connection_status := case when n.phone_number_id = '' then 'not_configured' else 'failed' end;
    n.connection_detail := '';
    n.connection_checked_at := null;
    if p_data ->> 'auto_invoice' is null then n.auto_invoice := false; end if;
    if p_data ->> 'auto_receipt' is null then n.auto_receipt := false; end if;
  end if;
  if (n.auto_invoice or n.auto_receipt) and n.connection_status <> 'connected' then raise exception 'whatsapp_not_connected'; end if;
  update public.whatsapp_settings set
    business_phone = n.business_phone, phone_number_id = n.phone_number_id, waba_id = n.waba_id, api_version = n.api_version,
    invoice_template = n.invoice_template, receipt_template = n.receipt_template, template_language = n.template_language,
    auto_invoice = n.auto_invoice, auto_receipt = n.auto_receipt, connection_status = n.connection_status,
    connection_detail = n.connection_detail, connection_checked_at = n.connection_checked_at,
    updated_by = (select auth.uid()), updated_at = now()
  where id = 1;
  return public.get_whatsapp_settings();
end $$;

-- the Edge Function records the result of "Test connection" (service role only)
create or replace function public.whatsapp_record_connection(p_status text, p_detail text default '')
returns void language plpgsql security definer set search_path = ''
as $$
begin
  if p_status not in ('connected', 'failed') then raise exception 'invalid_status'; end if;
  update public.whatsapp_settings set
    connection_status = p_status, connection_detail = left(coalesce(p_detail, ''), 300), connection_checked_at = now(),
    auto_invoice = auto_invoice and p_status = 'connected', auto_receipt = auto_receipt and p_status = 'connected'
  where id = 1;
end $$;

-- ------------------------------------------------------------------ customers: number + consent
create or replace function public.set_customer_whatsapp(p_customer_id uuid, p_number text, p_consent boolean)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare v_num text := nullif(regexp_replace(coalesce(p_number, ''), '[^0-9+]', '', 'g'), ''); c public.customers%rowtype;
begin
  if not (app_private.has_perm('customers') or app_private.has_perm('billing')) then
    raise exception 'permission_denied: customers' using errcode = '42501';
  end if;
  if v_num is not null and v_num !~ '^\+[1-9][0-9]{7,14}$' then raise exception 'invalid_whatsapp_number'; end if;
  if coalesce(p_consent, false) and v_num is null then raise exception 'invalid_whatsapp_number'; end if;
  update public.customers set whatsapp_number = v_num, whatsapp_consent = coalesce(p_consent, false)
   where id = p_customer_id and is_active returning * into c;
  if not found then raise exception 'customer_not_found'; end if;
  return jsonb_build_object('whatsapp_number', c.whatsapp_number, 'whatsapp_consent', c.whatsapp_consent);
end $$;

-- the customer list now carries the WhatsApp number and consent
drop function if exists public.list_customers(text);
create function public.list_customers(p_search text default ''::text)
returns table (id uuid, customer_code text, name text, phone text, village text, balance numeric,
               whatsapp_number text, whatsapp_consent boolean)
language plpgsql stable security definer set search_path to ''
as $function$
declare v_q text := replace(replace(replace(coalesce(trim(p_search), ''), '\', '\\'), '%', '\%'), '_', '\_');
begin
  if not (app_private.has_perm('customers') or app_private.has_perm('billing') or app_private.has_perm('credit')) then
    raise exception 'permission_denied: customers' using errcode = '42501';
  end if;
  return query
  select c.id, c.customer_code, c.name, c.phone, c.village,
         coalesce((select sum(l.amount) from public.customer_ledger l where l.customer_id = c.id), 0)::numeric,
         c.whatsapp_number, c.whatsapp_consent
  from public.customers c
  where c.is_active
    and (v_q = '' or c.name ilike '%' || v_q || '%' or coalesce(c.phone, '') ilike '%' || v_q || '%' or coalesce(c.village, '') ilike '%' || v_q || '%')
  order by c.name
  limit 500;
end $function$;

-- ------------------------------------------------------------------ sending
-- Step 1 of a send (called by the Edge Function with the caller's own token): checks the permission, the number, the consent
-- and the duplicate rules, writes the log row (status 'sending') and returns exactly what the message may say.
create or replace function public.whatsapp_begin_send(
  p_invoice_id uuid, p_to text, p_kind text, p_request_id uuid, p_source text,
  p_force boolean default false, p_payment_record_id uuid default null, p_consent_confirmed boolean default false)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare
  s public.whatsapp_settings%rowtype;
  inv public.invoices%rowtype;
  cust public.customers%rowtype;
  rec public.payment_records%rowtype;
  v_existing public.whatsapp_messages%rowtype;
  v_to text := regexp_replace(coalesce(p_to, ''), '[^0-9+]', '', 'g');
  v_basis text; v_attempt integer; v_retry uuid; v_id uuid; v_tpl text; v_params jsonb;
begin
  if not app_private.has_perm('billing') then raise exception 'permission_denied: billing' using errcode = '42501'; end if;
  if p_request_id is null then raise exception 'request_id_required'; end if;
  if p_kind not in ('invoice', 'receipt') then raise exception 'invalid_kind'; end if;
  if p_source not in ('auto', 'manual', 'resend', 'retry') then raise exception 'invalid_source'; end if;

  -- the same request again: report what happened, send nothing
  select * into v_existing from public.whatsapp_messages where request_id = p_request_id;
  if found then
    if v_existing.invoice_id is distinct from p_invoice_id then raise exception 'request_id_conflict'; end if;
    return jsonb_build_object('duplicate', true, 'message_id', v_existing.id, 'status', v_existing.status,
                              'wa_message_id', v_existing.wa_message_id);
  end if;

  select * into s from public.whatsapp_settings where id = 1;
  if s.phone_number_id = '' then raise exception 'whatsapp_not_configured'; end if;
  select * into inv from public.invoices where id = p_invoice_id;
  if not found then raise exception 'invoice_not_found'; end if;
  if inv.status = 'cancelled' then raise exception 'invoice_cancelled'; end if;
  if v_to !~ '^\+[1-9][0-9]{7,14}$' then raise exception 'invalid_whatsapp_number'; end if;

  -- consent: the customer's registered number with the box ticked, or the staff member confirms the customer agreed
  if inv.customer_id is not null then select * into cust from public.customers where id = inv.customer_id; end if;
  if cust.id is not null and cust.whatsapp_consent and cust.whatsapp_number = v_to then
    v_basis := 'customer_consent';
  elsif coalesce(p_consent_confirmed, false) then
    v_basis := 'staff_confirmed';
  else
    raise exception 'consent_required';
  end if;

  if p_kind = 'receipt' then
    select * into rec from public.payment_records
     where invoice_id = inv.id and status = 'active' and (p_payment_record_id is null or id = p_payment_record_id)
     order by paid_at desc limit 1;
    if not found then raise exception 'payment_not_found'; end if;
  end if;

  if exists (select 1 from public.whatsapp_messages m
              where m.invoice_id = inv.id and m.kind = p_kind and m.payment_record_id is not distinct from rec.id
                and m.status = 'sending' and m.created_at > now() - interval '2 minutes') then
    raise exception 'send_in_progress';
  end if;
  if not coalesce(p_force, false) and exists (select 1 from public.whatsapp_messages m
              where m.invoice_id = inv.id and m.kind = p_kind and m.payment_record_id is not distinct from rec.id
                and m.status in ('sent', 'delivered', 'read')) then
    raise exception 'already_sent';
  end if;

  select count(*) + 1, (array_agg(m.id order by m.created_at desc) filter (where m.status = 'failed'))[1]
    into v_attempt, v_retry
    from public.whatsapp_messages m
   where m.invoice_id = inv.id and m.kind = p_kind and m.payment_record_id is not distinct from rec.id;
  if p_source <> 'retry' then v_retry := null; end if;

  v_tpl := case p_kind when 'invoice' then s.invoice_template else s.receipt_template end;
  insert into public.whatsapp_messages (request_id, kind, source, invoice_id, customer_id, payment_record_id, to_number, consent_basis,
                                        template_name, template_language, status, attempt, retry_of, invoice_revision, amounts,
                                        sent_by, sent_by_name)
  values (p_request_id, p_kind, p_source, inv.id, inv.customer_id, rec.id, v_to, v_basis, v_tpl, s.template_language, 'sending',
          v_attempt, v_retry, inv.revision,
          jsonb_build_object('total', inv.grand_total, 'paid', inv.paid_amount, 'balance', inv.balance_amount),
          (select auth.uid()), app_private.actor_name())
  returning id into v_id;

  v_params := jsonb_build_object(
    'invoice_no', inv.invoice_no,
    'date', to_char(inv.invoice_date at time zone 'Asia/Kolkata', 'DD Mon YYYY'),
    'total', inv.grand_total, 'paid', inv.paid_amount, 'balance', inv.balance_amount,
    'receipt_no', rec.receipt_no, 'payment_amount', rec.total_amount);
  return jsonb_build_object('duplicate', false, 'message_id', v_id, 'kind', p_kind, 'to', v_to, 'phone_number_id', s.phone_number_id,
                            'api_version', s.api_version, 'template_name', v_tpl, 'template_language', s.template_language,
                            'attempt', v_attempt, 'params', v_params);
end $$;

-- applies one status to one message; never goes backwards (read > delivered > sent > sending); failed never overrides delivered
create or replace function app_private.wa_apply(p_id uuid, p_status text, p_at timestamptz, p_error jsonb)
returns void language plpgsql security definer set search_path = ''
as $$
declare m public.whatsapp_messages%rowtype; r_new integer; r_old integer;
begin
  select * into m from public.whatsapp_messages where id = p_id for update;
  if not found then return; end if;
  if p_status = 'failed' then
    if m.status in ('delivered', 'read') then return; end if;
    update public.whatsapp_messages set status = 'failed', failed_at = coalesce(failed_at, p_at),
           error_code = coalesce(nullif(p_error ->> 'code', ''), error_code),
           error_text = left(coalesce(nullif(p_error ->> 'text', ''), error_text), 500), updated_at = now()
     where id = p_id;
    return;
  end if;
  r_new := case p_status when 'sent' then 2 when 'delivered' then 3 when 'read' then 4 else 0 end;
  r_old := case m.status when 'sending' then 1 when 'sent' then 2 when 'delivered' then 3 when 'read' then 4 else 0 end;
  if r_new = 0 or r_new <= r_old then return; end if;
  update public.whatsapp_messages set status = p_status,
         sent_at = case when r_new >= 2 then coalesce(sent_at, p_at) else sent_at end,
         delivered_at = case when r_new >= 3 then coalesce(delivered_at, p_at) else delivered_at end,
         read_at = case when r_new >= 4 then coalesce(read_at, p_at) else read_at end,
         updated_at = now()
   where id = p_id;
end $$;

-- Step 2 (service role): the result of the call to Meta
create or replace function public.whatsapp_mark_result(
  p_message_id uuid, p_status text, p_wa_message_id text default null, p_error_code text default null, p_error_text text default null,
  p_pdf_path text default null, p_pdf_bytes integer default null, p_document_name text default null)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare m public.whatsapp_messages%rowtype; ev record;
begin
  if p_status not in ('sent', 'failed') then raise exception 'invalid_status'; end if;
  select * into m from public.whatsapp_messages where id = p_message_id for update;
  if not found then raise exception 'message_not_found'; end if;
  update public.whatsapp_messages set
    pdf_path = coalesce(p_pdf_path, pdf_path), pdf_bytes = coalesce(p_pdf_bytes, pdf_bytes),
    document_name = coalesce(left(p_document_name, 120), document_name), updated_at = now()
  where id = p_message_id;
  if p_status = 'sent' then
    update public.whatsapp_messages set wa_message_id = p_wa_message_id,
           status = case when status in ('delivered', 'read') then status else 'sent' end,
           sent_at = coalesce(sent_at, now()), error_code = null, error_text = null, updated_at = now()
     where id = p_message_id;
    insert into public.whatsapp_events (message_id, wa_message_id, event) values (p_message_id, p_wa_message_id, 'accepted');
    -- statuses Meta sent before we had stored the message id
    for ev in select * from public.whatsapp_events where message_id is null and wa_message_id = p_wa_message_id order by occurred_at, id loop
      update public.whatsapp_events set message_id = p_message_id where id = ev.id;
      perform app_private.wa_apply(p_message_id, ev.event, ev.occurred_at, ev.error);
    end loop;
  else
    update public.whatsapp_messages set status = 'failed', failed_at = now(), error_code = left(p_error_code, 60),
           error_text = left(p_error_text, 500), updated_at = now()
     where id = p_message_id;
    insert into public.whatsapp_events (message_id, event, error)
    values (p_message_id, 'failed', jsonb_build_object('code', p_error_code, 'text', p_error_text));
  end if;
  select * into m from public.whatsapp_messages where id = p_message_id;
  return jsonb_build_object('status', m.status, 'wa_message_id', m.wa_message_id);
end $$;

-- Step 3 (service role, from the webhook): one delivery status from Meta
create or replace function public.whatsapp_apply_status(
  p_wa_message_id text, p_status text, p_occurred_at timestamptz default null, p_error jsonb default null, p_payload jsonb default null)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare v_id uuid; v_at timestamptz := coalesce(p_occurred_at, now());
begin
  if coalesce(p_wa_message_id, '') = '' then return jsonb_build_object('matched', false); end if;
  select id into v_id from public.whatsapp_messages where wa_message_id = p_wa_message_id;
  insert into public.whatsapp_events (message_id, wa_message_id, event, occurred_at, error, payload)
  values (v_id, p_wa_message_id, left(coalesce(p_status, ''), 30), v_at, p_error, p_payload);
  if v_id is not null and p_status in ('sent', 'delivered', 'read', 'failed') then
    perform app_private.wa_apply(v_id, p_status, v_at, p_error);
  end if;
  delete from public.whatsapp_events where message_id is null and created_at < now() - interval '7 days';
  return jsonb_build_object('matched', v_id is not null);
end $$;

-- sending history of one invoice (a send that never got an answer for 3 minutes is shown as failed so it can be retried)
create or replace function public.whatsapp_history(p_invoice_id uuid)
returns jsonb language plpgsql stable security definer set search_path = ''
as $$
begin
  if not app_private.has_perm('billing') then raise exception 'permission_denied: billing' using errcode = '42501'; end if;
  return coalesce((
    select jsonb_agg(t.item order by t.created desc) from (
      select m.created_at as created, jsonb_build_object(
        'id', m.id, 'kind', m.kind, 'source', m.source, 'to', m.to_number,
        'status', case when m.status = 'sending' and m.created_at < now() - interval '3 minutes' then 'failed' else m.status end,
        'stale', m.status = 'sending' and m.created_at < now() - interval '3 minutes',
        'attempt', m.attempt, 'wa_message_id', m.wa_message_id, 'error_code', m.error_code, 'error_text', m.error_text,
        'created_at', m.created_at, 'sent_at', m.sent_at, 'delivered_at', m.delivered_at, 'read_at', m.read_at, 'failed_at', m.failed_at,
        'sent_by_name', m.sent_by_name, 'consent_basis', m.consent_basis, 'payment_record_id', m.payment_record_id,
        'receipt_no', pr.receipt_no) as item
      from public.whatsapp_messages m left join public.payment_records pr on pr.id = m.payment_record_id
      where m.invoice_id = p_invoice_id
      order by m.created_at desc limit 50) t), '[]'::jsonb);
end $$;

-- ------------------------------------------------------------------ who can call what
revoke all on function public.get_whatsapp_settings() from public, anon;
revoke all on function public.get_whatsapp_status() from public, anon;
revoke all on function public.save_whatsapp_settings(jsonb) from public, anon;
revoke all on function public.set_customer_whatsapp(uuid, text, boolean) from public, anon;
revoke all on function public.list_customers(text) from public, anon;
revoke all on function public.whatsapp_begin_send(uuid, text, text, uuid, text, boolean, uuid, boolean) from public, anon;
revoke all on function public.whatsapp_history(uuid) from public, anon;
grant execute on function public.get_whatsapp_settings() to authenticated;
grant execute on function public.get_whatsapp_status() to authenticated;
grant execute on function public.save_whatsapp_settings(jsonb) to authenticated;
grant execute on function public.set_customer_whatsapp(uuid, text, boolean) to authenticated;
grant execute on function public.list_customers(text) to authenticated;
grant execute on function public.whatsapp_begin_send(uuid, text, text, uuid, text, boolean, uuid, boolean) to authenticated;
grant execute on function public.whatsapp_history(uuid) to authenticated;

-- only the Edge Functions (service role) may record results and statuses
revoke all on function public.whatsapp_record_connection(text, text) from public, anon, authenticated;
revoke all on function public.whatsapp_mark_result(uuid, text, text, text, text, text, integer, text) from public, anon, authenticated;
revoke all on function public.whatsapp_apply_status(text, text, timestamptz, jsonb, jsonb) from public, anon, authenticated;
revoke all on function app_private.wa_apply(uuid, text, timestamptz, jsonb) from public, anon, authenticated;
grant execute on function public.whatsapp_record_connection(text, text) to service_role;
grant execute on function public.whatsapp_mark_result(uuid, text, text, text, text, text, integer, text) to service_role;
grant execute on function public.whatsapp_apply_status(text, text, timestamptz, jsonb, jsonb) to service_role;
