-- Invoices (core): issued bills with a unique number, a snapshot of every line, payments and a full audit trail.
-- Part 1 of 4: tables, guards, row level security, settings, cancel. Payments are in part 2, reports in part 3.
--
-- Design
--  * An invoice sits on top of the existing sale engine: issuing one creates the sale (stock, customer ledger, payments)
--    exactly like before, then records the printable document in invoices / invoice_items / payment_records.
--  * Invoice numbers (MAS-2026-0001) come from a counter row that is locked inside the same transaction as the invoice,
--    so two people billing at once can never get the same number and there are no gaps.
--  * Issued invoices never change silently: amounts are frozen by a trigger; customer details and notes can be corrected
--    only with a reason, every correction / payment / cancellation is written to invoice_audit, which cannot be edited.
--  * GST is never applied by default: it only appears when the owner turns it on in invoice_settings.
--  * Nobody writes these tables directly. The browser only has SELECT (billing permission); everything else is a function.

-- ------------------------------------------------------------------ settings (one row)
create table if not exists public.invoice_settings (
  id smallint primary key default 1 check (id = 1),
  shop_name text not null default 'MAHALAXMI AGRO SERVICES' check (char_length(btrim(shop_name)) between 1 and 120),
  shop_phone text not null default '+91 7774067302' check (char_length(shop_phone) <= 30),
  shop_address text not null default 'Wathar Phata, Wathar Ni., Satara' check (char_length(shop_address) <= 300),
  gstin text not null default '' check (gstin = '' or gstin ~ '^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$'),
  gst_enabled boolean not null default false,
  price_includes_tax boolean not null default true,
  invoice_prefix text not null default 'MAS' check (invoice_prefix ~ '^[A-Z0-9]{2,8}$'),
  round_off boolean not null default true,
  payment_details text not null default '' check (char_length(payment_details) <= 500),
  terms text not null default '' check (char_length(terms) <= 600),
  thank_you text not null default 'Thank you for your business!' check (char_length(thank_you) <= 200),
  signature_label text not null default 'Authorized Signature' check (char_length(signature_label) <= 60),
  updated_by uuid references auth.users(id) on delete set null,
  updated_at timestamptz not null default now()
);
insert into public.invoice_settings (id) values (1) on conflict (id) do nothing;

create table if not exists public.invoice_counters (
  counter_key text primary key,
  last_no integer not null default 0
);

-- ------------------------------------------------------------------ invoices
create table if not exists public.invoices (
  id uuid primary key default gen_random_uuid(),
  invoice_no text not null unique,
  sale_id uuid not null unique references public.sales(id) on delete restrict,
  customer_id uuid references public.customers(id),
  customer_name text not null default '' check (char_length(customer_name) between 1 and 120),
  customer_phone text not null default '' check (customer_phone = '' or customer_phone ~ '^[6-9][0-9]{9}$'),
  customer_address text not null default '' check (char_length(customer_address) <= 300),
  invoice_date timestamptz not null default now(),
  shop_name text not null,
  shop_phone text not null default '',
  shop_address text not null default '',
  shop_gstin text not null default '',
  gst_enabled boolean not null default false,
  price_includes_tax boolean not null default true,
  subtotal numeric(12,2) not null check (subtotal >= 0),
  discount_total numeric(12,2) not null default 0 check (discount_total >= 0),
  taxable_total numeric(12,2) not null check (taxable_total >= 0),
  tax_total numeric(12,2) not null default 0 check (tax_total >= 0),
  round_off numeric(12,2) not null default 0,
  grand_total numeric(12,2) not null check (grand_total > 0),
  paid_amount numeric(12,2) not null default 0 check (paid_amount >= 0),
  balance_amount numeric(12,2) not null check (balance_amount >= 0),
  payment_status text not null check (payment_status in ('unpaid', 'partial', 'paid')),
  payment_method text not null default 'credit' check (payment_method in ('cash', 'online', 'mixed', 'credit')),
  status text not null default 'issued' check (status in ('issued', 'cancelled')),
  notes text not null default '' check (char_length(notes) <= 500),
  payment_details text not null default '',
  terms text not null default '',
  thank_you text not null default '',
  signature_label text not null default '',
  revision integer not null default 0,
  corrects_invoice_id uuid references public.invoices(id),
  replaced_by_invoice_id uuid references public.invoices(id),
  created_by uuid references public.profiles(id),
  created_by_name text not null default '',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  cancelled_at timestamptz,
  cancelled_by uuid references public.profiles(id),
  cancel_reason text check (cancel_reason is null or char_length(cancel_reason) <= 500),
  check (paid_amount <= grand_total),
  check (paid_amount + balance_amount = grand_total or status = 'cancelled')
);
create index if not exists invoices_date_idx on public.invoices (invoice_date desc);
create index if not exists invoices_customer_idx on public.invoices (customer_id, invoice_date);
create index if not exists invoices_open_idx on public.invoices (customer_id, invoice_date) where status = 'issued' and balance_amount > 0;

create table if not exists public.invoice_items (
  id uuid primary key default gen_random_uuid(),
  invoice_id uuid not null references public.invoices(id) on delete restrict,
  line_no integer not null check (line_no > 0),
  variant_id uuid references public.product_variants(id),
  product_name text not null,
  variant_label text not null default '',
  unit text not null default '',
  hsn_code text not null default '',
  quantity numeric(12,3) not null check (quantity > 0),
  rate numeric(12,2) not null check (rate >= 0),
  discount_amount numeric(12,2) not null default 0 check (discount_amount >= 0),
  tax_rate numeric(5,2) not null default 0 check (tax_rate >= 0),
  taxable_amount numeric(12,2) not null check (taxable_amount >= 0),
  tax_amount numeric(12,2) not null default 0 check (tax_amount >= 0),
  line_total numeric(12,2) not null check (line_total >= 0),
  unique (invoice_id, line_no)
);

-- The legacy payments table only knows cash / upi / bank_transfer: online payments by other means need a value too.
alter table public.payments drop constraint if exists payments_method_check;
alter table public.payments add constraint payments_method_check check (method in ('cash', 'upi', 'bank_transfer', 'other'));

-- One row per payment received against an invoice: the cash part and the online part of the same receipt sit together.
create table if not exists public.payment_records (
  id uuid primary key default gen_random_uuid(),
  receipt_no text not null unique,
  invoice_id uuid not null references public.invoices(id) on delete restrict,
  cash_amount numeric(12,2) not null default 0 check (cash_amount >= 0),
  online_amount numeric(12,2) not null default 0 check (online_amount >= 0),
  total_amount numeric(12,2) generated always as (cash_amount + online_amount) stored,
  online_type text check (online_type in ('upi', 'google_pay', 'phonepe', 'paytm', 'bank_transfer', 'other')),
  utr text not null default '' check (char_length(utr) <= 40),
  payment_date date not null,
  paid_at timestamptz not null default now(),
  cash_payment_id uuid references public.payments(id),
  online_payment_id uuid references public.payments(id),
  request_id uuid unique,
  note text not null default '' check (char_length(note) <= 500),
  status text not null default 'active' check (status in ('active', 'voided')),
  corrects_record_id uuid references public.payment_records(id),
  voided_at timestamptz,
  voided_by uuid references public.profiles(id),
  void_reason text check (void_reason is null or char_length(void_reason) <= 500),
  created_by uuid references public.profiles(id),
  created_by_name text not null default '',
  created_at timestamptz not null default now(),
  check (cash_amount + online_amount > 0),
  check ((online_amount > 0) = (online_type is not null)),
  check ((status = 'voided') = (voided_at is not null))
);
create index if not exists payment_records_invoice_idx on public.payment_records (invoice_id, paid_at);
create index if not exists payment_records_date_idx on public.payment_records (payment_date desc) where status = 'active';
create index if not exists payment_records_utr_idx on public.payment_records (utr) where utr <> '' and status = 'active';

create table if not exists public.invoice_audit (
  id bigint generated always as identity primary key,
  invoice_id uuid not null references public.invoices(id) on delete restrict,
  action text not null check (action in ('issued', 'edited', 'payment', 'payment_voided', 'payment_corrected', 'cancelled', 'corrected')),
  reason text not null default '' check (char_length(reason) <= 500),
  changes jsonb not null default '{}'::jsonb,
  actor_id uuid,
  actor_name text not null default '',
  created_at timestamptz not null default now()
);
create index if not exists invoice_audit_invoice_idx on public.invoice_audit (invoice_id, created_at);

-- ------------------------------------------------------------------ guards
create or replace function app_private.guard_invoices()
returns trigger language plpgsql set search_path = ''
as $$
declare v_diff jsonb;
begin
  if tg_op = 'DELETE' then raise exception 'immutable_record: invoices cannot be deleted' using errcode = '42501'; end if;
  if old.status = 'cancelled' then
    -- a cancelled invoice is frozen; only the link to the invoice that replaced it may be added once
    select coalesce(jsonb_object_agg(n.key, true), '{}'::jsonb) into v_diff
      from jsonb_each(to_jsonb(new)) n join jsonb_each(to_jsonb(old)) o using (key)
     where n.value is distinct from o.value and n.key not in ('updated_at', 'replaced_by_invoice_id');
    if v_diff <> '{}'::jsonb or old.replaced_by_invoice_id is not null then
      raise exception 'immutable_record: cancelled invoice' using errcode = '42501';
    end if;
    return new;
  end if;
  select coalesce(jsonb_object_agg(n.key, true), '{}'::jsonb) into v_diff
    from jsonb_each(to_jsonb(new)) n join jsonb_each(to_jsonb(old)) o using (key)
   where n.value is distinct from o.value
     and n.key not in ('updated_at', 'revision', 'customer_name', 'customer_phone', 'customer_address', 'notes',
                       'paid_amount', 'balance_amount', 'payment_status', 'payment_method',
                       'status', 'cancelled_at', 'cancelled_by', 'cancel_reason', 'replaced_by_invoice_id');
  if v_diff <> '{}'::jsonb then
    raise exception 'immutable_record: invoice numbers and amounts cannot change' using errcode = '42501';
  end if;
  return new;
end $$;

-- A payment record is never edited or deleted. The only change allowed is to void it once (with the reason).
create or replace function app_private.guard_payment_records()
returns trigger language plpgsql set search_path = ''
as $$
declare v_diff jsonb;
begin
  if tg_op = 'DELETE' then raise exception 'immutable_record: payments cannot be deleted' using errcode = '42501'; end if;
  if old.status <> 'active' then raise exception 'immutable_record: voided payment' using errcode = '42501'; end if;
  select coalesce(jsonb_object_agg(n.key, true), '{}'::jsonb) into v_diff
    from jsonb_each(to_jsonb(new)) n join jsonb_each(to_jsonb(old)) o using (key)
   where n.value is distinct from o.value and n.key not in ('status', 'voided_at', 'voided_by', 'void_reason', 'total_amount');  -- total_amount is generated: still empty in a BEFORE trigger
  if v_diff <> '{}'::jsonb or new.status <> 'voided' then
    raise exception 'immutable_record: payments cannot be changed' using errcode = '42501';
  end if;
  return new;
end $$;

drop trigger if exists invoices_guard on public.invoices;
create trigger invoices_guard before update or delete on public.invoices
  for each row execute function app_private.guard_invoices();
drop trigger if exists invoices_audit on public.invoices;
create trigger invoices_audit after insert or update or delete on public.invoices
  for each row execute function app_private.audit_row();

drop trigger if exists invoice_items_immutable on public.invoice_items;
create trigger invoice_items_immutable before update or delete on public.invoice_items
  for each row execute function app_private.block_mutation();
drop trigger if exists payment_records_guard on public.payment_records;
create trigger payment_records_guard before update or delete on public.payment_records
  for each row execute function app_private.guard_payment_records();
drop trigger if exists payment_records_audit on public.payment_records;
create trigger payment_records_audit after insert or update on public.payment_records
  for each row execute function app_private.audit_row();
drop trigger if exists invoice_audit_immutable on public.invoice_audit;
create trigger invoice_audit_immutable before update or delete on public.invoice_audit
  for each row execute function app_private.block_mutation();
drop trigger if exists invoice_settings_audit on public.invoice_settings;
create trigger invoice_settings_audit after insert or update on public.invoice_settings
  for each row execute function app_private.audit_row();

-- ------------------------------------------------------------------ row level security
alter table public.invoice_settings enable row level security;
alter table public.invoice_counters enable row level security;
alter table public.invoices enable row level security;
alter table public.invoice_items enable row level security;
alter table public.payment_records enable row level security;
alter table public.invoice_audit enable row level security;

drop policy if exists invoice_settings_read on public.invoice_settings;
create policy invoice_settings_read on public.invoice_settings for select to authenticated
  using ((select app_private.has_perm('billing')));
drop policy if exists invoices_read on public.invoices;
create policy invoices_read on public.invoices for select to authenticated
  using ((select app_private.has_perm('billing')));
drop policy if exists invoice_items_read on public.invoice_items;
create policy invoice_items_read on public.invoice_items for select to authenticated
  using ((select app_private.has_perm('billing')));
drop policy if exists payment_records_read on public.payment_records;
create policy payment_records_read on public.payment_records for select to authenticated
  using ((select app_private.has_perm('billing')));
drop policy if exists invoice_audit_read on public.invoice_audit;
create policy invoice_audit_read on public.invoice_audit for select to authenticated
  using ((select app_private.has_perm('billing')));

revoke all on public.invoice_settings, public.invoice_counters, public.invoices, public.invoice_items,
              public.payment_records, public.invoice_audit from public, anon, authenticated;
grant select on public.invoice_settings, public.invoices, public.invoice_items,
                public.payment_records, public.invoice_audit to authenticated;

-- ------------------------------------------------------------------ helpers
-- The row lock taken here is held until the surrounding transaction ends, which is what makes numbers unique and gapless.
create or replace function app_private.next_counter(p_key text)
returns integer language plpgsql security definer set search_path = ''
as $$
declare v_no int;
begin
  insert into public.invoice_counters as c (counter_key, last_no) values (p_key, 1)
  on conflict (counter_key) do update set last_no = c.last_no + 1
  returning c.last_no into v_no;
  return v_no;
end $$;

create or replace function app_private.next_invoice_no(p_prefix text)
returns text language plpgsql security definer set search_path = ''
as $$
declare v_key text := p_prefix || '-' || extract(year from (now() at time zone 'Asia/Kolkata'))::int;
begin
  return v_key || '-' || lpad(app_private.next_counter(v_key)::text, 4, '0');
end $$;

create or replace function app_private.next_receipt_no()
returns text language plpgsql security definer set search_path = ''
as $$
declare v_key text := 'RCP-' || extract(year from (now() at time zone 'Asia/Kolkata'))::int;
begin
  return v_key || '-' || lpad(app_private.next_counter(v_key)::text, 5, '0');
end $$;

create or replace function app_private.invoice_log(p_invoice uuid, p_action text, p_reason text, p_changes jsonb)
returns void language sql security definer set search_path = ''
as $$
  insert into public.invoice_audit (invoice_id, action, reason, changes, actor_id, actor_name)
  values (p_invoice, p_action, left(coalesce(p_reason, ''), 500), coalesce(p_changes, '{}'::jsonb),
          (select auth.uid()), app_private.actor_name())
$$;

-- Recompute paid / balance / status / method of an invoice from its ACTIVE payment records.
create or replace function app_private.refresh_invoice_payment(p_invoice uuid)
returns void language plpgsql security definer set search_path = ''
as $$
declare inv public.invoices; v_cash numeric; v_online numeric; v_paid numeric;
begin
  select * into inv from public.invoices where id = p_invoice for update;
  select coalesce(sum(r.cash_amount), 0), coalesce(sum(r.online_amount), 0) into v_cash, v_online
    from public.payment_records r where r.invoice_id = p_invoice and r.status = 'active';
  v_paid := v_cash + v_online;
  update public.invoices set
    paid_amount = v_paid,
    balance_amount = grand_total - v_paid,
    payment_status = case when v_paid <= 0 then 'unpaid' when v_paid >= grand_total then 'paid' else 'partial' end,
    payment_method = case when v_paid <= 0 then 'credit' when v_cash > 0 and v_online > 0 then 'mixed'
                          when v_cash > 0 then 'cash' else 'online' end,
    updated_at = now()
  where id = p_invoice;
end $$;

-- ------------------------------------------------------------------ settings RPCs
create or replace function public.get_invoice_settings()
returns jsonb language plpgsql stable security definer set search_path = ''
as $$
declare r public.invoice_settings;
begin
  if not app_private.has_perm('billing') then raise exception 'permission_denied: billing' using errcode = '42501'; end if;
  select * into r from public.invoice_settings where id = 1;
  return to_jsonb(r) - 'updated_by';
end $$;

create or replace function public.save_invoice_settings(p_data jsonb)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare r public.invoice_settings;
begin
  if not app_private.is_owner() then raise exception 'permission_denied: owner only' using errcode = '42501'; end if;
  if p_data is null or jsonb_typeof(p_data) <> 'object' then raise exception 'invalid_settings'; end if;
  update public.invoice_settings s set
    shop_name = coalesce(nullif(btrim(p_data ->> 'shop_name'), ''), s.shop_name),
    shop_phone = coalesce(btrim(p_data ->> 'shop_phone'), s.shop_phone),
    shop_address = coalesce(btrim(p_data ->> 'shop_address'), s.shop_address),
    gstin = coalesce(upper(btrim(p_data ->> 'gstin')), s.gstin),
    gst_enabled = coalesce((p_data ->> 'gst_enabled')::boolean, s.gst_enabled),
    price_includes_tax = coalesce((p_data ->> 'price_includes_tax')::boolean, s.price_includes_tax),
    invoice_prefix = coalesce(upper(nullif(btrim(p_data ->> 'invoice_prefix'), '')), s.invoice_prefix),
    round_off = coalesce((p_data ->> 'round_off')::boolean, s.round_off),
    payment_details = coalesce(btrim(p_data ->> 'payment_details'), s.payment_details),
    terms = coalesce(btrim(p_data ->> 'terms'), s.terms),
    thank_you = coalesce(btrim(p_data ->> 'thank_you'), s.thank_you),
    signature_label = coalesce(nullif(btrim(p_data ->> 'signature_label'), ''), s.signature_label),
    updated_by = (select auth.uid()), updated_at = now()
  where s.id = 1
  returning * into r;
  return to_jsonb(r) - 'updated_by';
end $$;

-- ------------------------------------------------------------------ cancel a sale (shared by cancel_sale and cancel_invoice)
create or replace function app_private.cancel_sale_core(p_sale_id uuid, p_reason text)
returns void language plpgsql security definer set search_path = ''
as $$
declare s record; it record; bt record; v_left numeric;
begin
  if char_length(btrim(coalesce(p_reason, ''))) < 3 then raise exception 'reason_required'; end if;
  select * into s from public.sales where id = p_sale_id for update;
  if not found then raise exception 'sale_not_found'; end if;
  if s.status <> 'completed' then raise exception 'already_cancelled'; end if;

  for it in select * from public.sale_items where sale_id = p_sale_id order by variant_id loop
    v_left := it.quantity;
    for bt in select * from public.sale_item_batches where sale_item_id = it.id loop
      update public.batches set quantity_remaining = quantity_remaining + bt.quantity where id = bt.batch_id;
      perform app_private.move_stock(it.variant_id, 'sale_return', bt.quantity, bt.batch_id, 'sale_cancel', p_sale_id, 'Cancelled ' || s.invoice_no, null);
      v_left := v_left - bt.quantity;
    end loop;
    if v_left > 0 then
      perform app_private.move_stock(it.variant_id, 'sale_return', v_left, null, 'sale_cancel', p_sale_id, 'Cancelled ' || s.invoice_no, null);
    end if;
  end loop;

  if s.customer_id is not null then
    insert into public.customer_ledger (customer_id, entry_type, amount, sale_id, note, created_by)
    values (s.customer_id, 'sale_cancel', -s.total, p_sale_id, left(p_reason, 500), (select auth.uid()));
  end if;
  update public.sales set status = 'cancelled', cancelled_at = now(), cancelled_by = (select auth.uid()),
         cancel_reason = left(p_reason, 500) where id = p_sale_id;
end $$;

create or replace function app_private.cancel_invoice_core(p_invoice_id uuid, p_reason text, p_action text)
returns void language plpgsql security definer set search_path = ''
as $$
declare inv public.invoices;
begin
  select * into inv from public.invoices where id = p_invoice_id for update;
  if not found then raise exception 'invoice_not_found'; end if;
  if inv.status <> 'issued' then raise exception 'already_cancelled'; end if;
  perform app_private.cancel_sale_core(inv.sale_id, p_reason);
  update public.invoices set status = 'cancelled', cancelled_at = now(), cancelled_by = (select auth.uid()),
         cancel_reason = left(p_reason, 500), revision = revision + 1, updated_at = now()
   where id = p_invoice_id;
  perform app_private.invoice_log(p_invoice_id, p_action, p_reason,
    jsonb_build_object('status', jsonb_build_object('old', 'issued', 'new', 'cancelled')));
end $$;

-- The older entry point keeps working: it cancels through the invoice when the sale has one.
create or replace function public.cancel_sale(p_sale_id uuid, p_reason text)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare v_inv uuid;
begin
  if not app_private.is_owner() then raise exception 'permission_denied: owner only' using errcode = '42501'; end if;
  select i.id into v_inv from public.invoices i where i.sale_id = p_sale_id;
  if found then
    perform app_private.cancel_invoice_core(v_inv, p_reason, 'cancelled');
  else
    perform app_private.cancel_sale_core(p_sale_id, p_reason);
  end if;
  return jsonb_build_object('sale_id', p_sale_id, 'status', 'cancelled');
end $$;

create or replace function public.cancel_invoice(p_invoice_id uuid, p_reason text)
returns jsonb language plpgsql security definer set search_path = ''
as $$
begin
  if not app_private.is_owner() then raise exception 'permission_denied: owner only' using errcode = '42501'; end if;
  perform app_private.cancel_invoice_core(p_invoice_id, p_reason, 'cancelled');
  return jsonb_build_object('invoice_id', p_invoice_id, 'status', 'cancelled');
end $$;

-- ------------------------------------------------------------------ grants
revoke all on function public.get_invoice_settings() from public, anon;
revoke all on function public.save_invoice_settings(jsonb) from public, anon;
revoke all on function public.cancel_sale(uuid, text) from public, anon;
revoke all on function public.cancel_invoice(uuid, text) from public, anon;
grant execute on function public.get_invoice_settings() to authenticated;
grant execute on function public.save_invoice_settings(jsonb) to authenticated;
grant execute on function public.cancel_sale(uuid, text) to authenticated;
grant execute on function public.cancel_invoice(uuid, text) to authenticated;
revoke all on function app_private.next_counter(text), app_private.next_invoice_no(text), app_private.next_receipt_no(),
  app_private.invoice_log(uuid, text, text, jsonb), app_private.refresh_invoice_payment(uuid),
  app_private.cancel_sale_core(uuid, text), app_private.cancel_invoice_core(uuid, text, text),
  app_private.guard_payment_records(), app_private.guard_invoices() from public, anon, authenticated;
