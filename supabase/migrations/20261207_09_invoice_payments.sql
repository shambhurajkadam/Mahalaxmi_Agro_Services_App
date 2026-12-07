-- Invoices (part 2 of 4): payments. Cash, online or both; UTR; several payments per invoice; voiding and correcting.
--
--  * A payment object looks like {cash_amount, online_amount, online_type, utr, payment_date, note}.
--  * Every receipt gets a number (RCP-2026-00001). Payments are never edited or deleted: a mistake is voided (reason kept,
--    the customer's account is put back) and, when needed, replaced by a new receipt that points at the old one.
--  * The paid amount, balance and status of an invoice are always recomputed from the active receipts.
--  * The same UTR cannot be recorded twice. Two people cannot update the same invoice at once (row lock).

-- ------------------------------------------------------------------ helpers
-- Checks one payment object and returns it cleaned up: {cash, online, type, utr, date, note}.
create or replace function app_private.parse_payment(p jsonb, p_min_date date)
returns jsonb language plpgsql stable set search_path = ''
as $$
declare
  v_cash numeric; v_online numeric; v_type text; v_utr text; v_date date; v_note text;
  v_today date := (now() at time zone 'Asia/Kolkata')::date;
begin
  if p is null or jsonb_typeof(p) <> 'object' then p := '{}'::jsonb; end if;
  begin
    v_cash := coalesce(nullif(btrim(p ->> 'cash_amount'), '')::numeric, 0);
    v_online := coalesce(nullif(btrim(p ->> 'online_amount'), '')::numeric, 0);
  exception when others then raise exception 'invalid_payment'; end;
  if v_cash < 0 or v_online < 0 or v_cash <> round(v_cash, 2) or v_online <> round(v_online, 2)
     or v_cash > 100000000 or v_online > 100000000 then raise exception 'invalid_payment'; end if;

  v_type := null; v_utr := '';
  if v_online > 0 then
    v_type := lower(btrim(coalesce(p ->> 'online_type', '')));
    if v_type = '' then raise exception 'online_type_required'; end if;
    if v_type not in ('upi', 'google_pay', 'phonepe', 'paytm', 'bank_transfer', 'other') then raise exception 'invalid_payment'; end if;
    v_utr := upper(btrim(coalesce(p ->> 'utr', '')));
    if v_utr = '' then raise exception 'utr_required'; end if;
    if v_utr !~ '^[A-Z0-9][A-Z0-9/-]{5,34}$' then raise exception 'invalid_utr'; end if;
  end if;

  begin
    v_date := coalesce(nullif(btrim(p ->> 'payment_date'), '')::date, v_today);
  exception when others then raise exception 'invalid_payment_date'; end;
  if v_date > v_today or (p_min_date is not null and v_date < p_min_date) or v_date < date '2020-01-01' then
    raise exception 'invalid_payment_date';
  end if;
  v_note := left(btrim(coalesce(p ->> 'note', '')), 500);
  return jsonb_build_object('cash', v_cash, 'online', v_online, 'type', v_type, 'utr', v_utr, 'date', v_date, 'note', v_note);
end $$;

-- A UTR is unique to one bank transaction: refuse it when an active receipt already carries it.
create or replace function app_private.assert_new_utr(p_utr text)
returns void language plpgsql security definer set search_path = ''
as $$
begin
  perform pg_advisory_xact_lock(hashtextextended('utr:' || p_utr, 11));
  if exists (select 1 from public.payment_records r where r.utr = p_utr and r.status = 'active') then
    raise exception 'duplicate_utr';
  end if;
end $$;

create or replace function app_private.pay_ts(p_date date)
returns timestamptz language sql stable set search_path = ''
as $$
  select case when p_date = (now() at time zone 'Asia/Kolkata')::date then now()
              else (p_date::timestamp + time '12:00') at time zone 'Asia/Kolkata' end
$$;

-- Writes the cash and/or online lines to the older payments table and the customer's account.
create or replace function app_private.write_payment_rows(
  p_customer uuid, p_sale uuid, p_invoice_no text, p_pay jsonb, out o_cash uuid, out o_online uuid)
language plpgsql security definer set search_path = ''
as $$
declare
  v_uid uuid := (select auth.uid());
  v_cash numeric := (p_pay ->> 'cash')::numeric;
  v_online numeric := (p_pay ->> 'online')::numeric;
  v_at timestamptz := app_private.pay_ts((p_pay ->> 'date')::date);
  v_note text := coalesce(p_pay ->> 'note', '');
begin
  if v_cash > 0 then
    insert into public.payments (party_type, customer_id, sale_id, amount, method, reference, note, paid_at, created_by)
    values ('customer', p_customer, p_sale, v_cash, 'cash', '', v_note, v_at, v_uid) returning id into o_cash;
    if p_customer is not null then
      insert into public.customer_ledger (customer_id, entry_type, amount, sale_id, payment_id, note, created_by)
      values (p_customer, 'payment', -v_cash, p_sale, o_cash, left('Cash ' || coalesce(p_invoice_no, ''), 500), v_uid);
    end if;
  end if;
  if v_online > 0 then
    insert into public.payments (party_type, customer_id, sale_id, amount, method, reference, note, paid_at, created_by)
    values ('customer', p_customer, p_sale, v_online,
            case p_pay ->> 'type' when 'bank_transfer' then 'bank_transfer' when 'other' then 'other' else 'upi' end,
            p_pay ->> 'utr', v_note, v_at, v_uid) returning id into o_online;
    if p_customer is not null then
      insert into public.customer_ledger (customer_id, entry_type, amount, sale_id, payment_id, note, created_by)
      values (p_customer, 'payment', -v_online, p_sale, o_online, left('Online ' || coalesce(p_invoice_no, ''), 500), v_uid);
    end if;
  end if;
end $$;

-- One receipt for one invoice. p_cash / p_online default to the full amounts of the payment object.
create or replace function app_private.write_payment_record(
  p_invoice uuid, p_pay jsonb, p_cash_pid uuid, p_online_pid uuid, p_request uuid, p_corrects uuid,
  p_cash numeric default null, p_online numeric default null)
returns uuid language plpgsql security definer set search_path = ''
as $$
declare v_cash numeric := coalesce(p_cash, (p_pay ->> 'cash')::numeric); v_online numeric := coalesce(p_online, (p_pay ->> 'online')::numeric); v_id uuid;
begin
  insert into public.payment_records (receipt_no, invoice_id, cash_amount, online_amount, online_type, utr, payment_date, paid_at,
      cash_payment_id, online_payment_id, request_id, note, corrects_record_id, created_by, created_by_name)
  values (app_private.next_receipt_no(), p_invoice, v_cash, v_online,
      case when v_online > 0 then p_pay ->> 'type' end, case when v_online > 0 then p_pay ->> 'utr' else '' end,
      (p_pay ->> 'date')::date, app_private.pay_ts((p_pay ->> 'date')::date),
      case when v_cash > 0 then p_cash_pid end, case when v_online > 0 then p_online_pid end,
      p_request, coalesce(p_pay ->> 'note', ''), p_corrects, (select auth.uid()), app_private.actor_name())
  returning id into v_id;
  return v_id;
end $$;

-- ------------------------------------------------------------------ issue an invoice
create or replace function public.create_invoice(
  p_idempotency_key uuid,
  p_customer_id uuid,
  p_customer_name text,
  p_customer_phone text,
  p_customer_address text,
  p_items jsonb,
  p_payment jsonb default '{}'::jsonb,
  p_notes text default '',
  p_aadhaar_last4 text default null,
  p_corrects_invoice_id uuid default null)
returns jsonb
language plpgsql security definer set search_path = ''
as $function$
declare
  v_uid uuid := (select auth.uid());
  st public.invoice_settings;
  v_old public.invoices;
  v_existing record; vr record; alloc record; el record;
  v_lines jsonb := '[]'::jsonb; v_line jsonb;
  v_vid uuid; v_qty numeric; v_dsc numeric;
  v_rate numeric; v_gross numeric; v_net numeric; v_rt numeric; v_taxable numeric; v_tax numeric; v_amt numeric;
  v_sub numeric := 0; v_disc numeric := 0; v_taxable_tot numeric := 0; v_tax_tot numeric := 0; v_sum numeric := 0;
  v_total numeric; v_round numeric; v_paid numeric := 0; v_credit numeric;
  v_sale_id uuid; v_inv_no text; v_inv_id uuid; v_item_id uuid; v_cost numeric; v_pay_id uuid;
  v_cname text; v_cphone text; v_caddr text; v_name text; v_phone text; v_addr text;
  v_pay jsonb; v_cash numeric; v_online numeric; v_cp uuid; v_op uuid; v_status text; v_note text := left(btrim(coalesce(p_notes, '')), 500);
begin
  if not app_private.has_perm('billing') then raise exception 'permission_denied: billing' using errcode = '42501'; end if;
  if p_idempotency_key is null then raise exception 'idempotency_key_required'; end if;
  -- two taps on Save with the same key must give one invoice
  perform pg_advisory_xact_lock(hashtextextended(p_idempotency_key::text, 7));

  select i.id, i.invoice_no, i.grand_total, i.paid_amount, i.balance_amount into v_existing
    from public.invoices i join public.sales s on s.id = i.sale_id where s.idempotency_key = p_idempotency_key;
  if found then
    return jsonb_build_object('invoice_id', v_existing.id, 'invoice_no', v_existing.invoice_no,
      'total', v_existing.grand_total, 'paid', v_existing.paid_amount, 'credit', v_existing.balance_amount, 'duplicate', true);
  end if;

  if p_items is null or jsonb_typeof(p_items) <> 'array' or jsonb_array_length(p_items) not between 1 and 100 then raise exception 'invalid_items'; end if;
  if p_aadhaar_last4 is not null and p_aadhaar_last4 !~ '^[0-9]{4}$' then raise exception 'invalid_aadhaar'; end if;
  if nullif(btrim(coalesce(p_customer_phone, '')), '') is not null and btrim(p_customer_phone) !~ '^[6-9][0-9]{9}$' then raise exception 'invalid_phone'; end if;
  if char_length(btrim(coalesce(p_customer_name, ''))) > 120 or char_length(btrim(coalesce(p_customer_address, ''))) > 300 then raise exception 'text_too_long'; end if;

  select * into st from public.invoice_settings where id = 1;

  if p_customer_id is not null then
    select cu.name, cu.phone, nullif(btrim(concat_ws(', ', nullif(cu.address, ''), nullif(cu.village, ''))), '')
      into v_cname, v_cphone, v_caddr
      from public.customers cu where cu.id = p_customer_id and cu.is_active;
    if not found then raise exception 'customer_not_found'; end if;
  end if;
  v_name := left(coalesce(nullif(btrim(coalesce(p_customer_name, '')), ''), v_cname, 'Walk-in customer'), 120);
  v_phone := coalesce(nullif(btrim(coalesce(p_customer_phone, '')), ''), case when v_cphone ~ '^[6-9][0-9]{9}$' then v_cphone end, '');
  v_addr := left(coalesce(nullif(btrim(coalesce(p_customer_address, '')), ''), v_caddr, ''), 300);

  -- a correction replaces an earlier invoice: owner only, and the old one is cancelled in the same transaction
  if p_corrects_invoice_id is not null then
    if not app_private.is_owner() then raise exception 'permission_denied: owner only' using errcode = '42501'; end if;
    select * into v_old from public.invoices where id = p_corrects_invoice_id for update;
    if not found then raise exception 'invoice_not_found'; end if;
    if v_old.status <> 'issued' then raise exception 'already_cancelled'; end if;
  end if;

  -- Pass 1: price every line from the database. The bill keeps the order the person typed it in.
  for el in select t.item, t.ord from jsonb_array_elements(p_items) with ordinality as t(item, ord) order by t.ord loop
    if jsonb_typeof(el.item) <> 'object' then raise exception 'invalid_item'; end if;
    v_vid := (el.item ->> 'variant_id')::uuid;
    v_qty := (el.item ->> 'quantity')::numeric;
    v_dsc := coalesce((el.item ->> 'discount_amount')::numeric, 0);
    if v_vid is null or v_qty is null or v_qty <= 0 or v_qty > 100000 or v_qty <> round(v_qty, 3)
       or v_dsc < 0 or v_dsc <> round(v_dsc, 2) then raise exception 'invalid_item'; end if;
    select v.id, v.label, v.unit, v.mrp, v.selling_price, v.discount_percent, p.name, p.hsn_code, p.gst_rate
      into vr
      from public.product_variants v join public.products p on p.id = v.product_id
     where v.id = v_vid and v.is_active and p.archived_at is null;
    if not found then raise exception 'item_not_available'; end if;
    v_rate := round(vr.selling_price * (1 - vr.discount_percent / 100), 2);
    v_gross := round(v_rate * v_qty, 2);
    if v_dsc > v_gross then raise exception 'discount_too_large'; end if;
    if v_dsc > 0 and not app_private.has_perm('discount') then raise exception 'permission_denied: discount' using errcode = '42501'; end if;
    v_net := v_gross - v_dsc;
    v_rt := case when st.gst_enabled then vr.gst_rate else 0 end;
    if v_rt > 0 and st.price_includes_tax then
      v_taxable := round(v_net * 100 / (100 + v_rt), 2); v_tax := v_net - v_taxable; v_amt := v_net;
    elsif v_rt > 0 then
      v_taxable := v_net; v_tax := round(v_net * v_rt / 100, 2); v_amt := v_net + v_tax;
    else
      v_taxable := v_net; v_tax := 0; v_amt := v_net;
    end if;
    v_sub := v_sub + v_gross; v_disc := v_disc + v_dsc;
    v_taxable_tot := v_taxable_tot + v_taxable; v_tax_tot := v_tax_tot + v_tax; v_sum := v_sum + v_amt;
    v_lines := v_lines || jsonb_build_object('ord', el.ord, 'variant_id', vr.id, 'product_name', vr.name, 'label', vr.label,
      'unit', vr.unit, 'hsn', vr.hsn_code, 'qty', v_qty, 'mrp', vr.mrp, 'rate', v_rate, 'discount', v_dsc,
      'tax_rate', v_rt, 'taxable', v_taxable, 'tax', v_tax, 'line_total', v_amt);
  end loop;

  v_total := case when st.round_off then round(v_sum) else v_sum end;
  v_round := v_total - v_sum;
  if v_total <= 0 then raise exception 'invalid_total'; end if;

  v_pay := app_private.parse_payment(p_payment, null);
  v_cash := (v_pay ->> 'cash')::numeric; v_online := (v_pay ->> 'online')::numeric;
  v_paid := v_cash + v_online;
  if v_paid > v_total then raise exception 'overpayment'; end if;
  v_credit := v_total - v_paid;
  if v_credit > 0 and p_customer_id is null then raise exception 'customer_required_for_credit'; end if;
  if v_credit > 0 and not app_private.has_perm('credit') then raise exception 'permission_denied: credit' using errcode = '42501'; end if;

  if v_online > 0 then perform app_private.assert_new_utr(v_pay ->> 'utr'); end if;

  -- all checks passed: now it is safe to cancel the old invoice and take the next number
  if p_corrects_invoice_id is not null then
    perform app_private.cancel_invoice_core(p_corrects_invoice_id, 'Corrected: replaced by a new invoice', 'corrected');
  end if;
  v_inv_no := app_private.next_invoice_no(st.invoice_prefix);

  insert into public.sales (invoice_no, idempotency_key, customer_id, subtotal, discount_total, gst_total, round_off, total, paid_amount, note, aadhaar_last4, created_by)
  values (v_inv_no, p_idempotency_key, p_customer_id, v_taxable_tot, v_disc, v_tax_tot, v_round, v_total, v_paid, v_note, p_aadhaar_last4, v_uid)
  returning id into v_sale_id;

  -- Pass 2: stock. Variants are taken in a fixed order so two people billing at once cannot lock each other.
  for v_line in select e.value from jsonb_array_elements(v_lines) e order by e.value ->> 'variant_id', (e.value ->> 'ord')::int loop
    insert into public.sale_items (sale_id, variant_id, product_name, variant_label, hsn_code, quantity, mrp, unit_price, discount_amount, gst_rate, gst_amount, line_total)
    values (v_sale_id, (v_line ->> 'variant_id')::uuid, v_line ->> 'product_name', v_line ->> 'label', v_line ->> 'hsn',
            (v_line ->> 'qty')::numeric, (v_line ->> 'mrp')::numeric, (v_line ->> 'rate')::numeric,
            (v_line ->> 'discount')::numeric, (v_line ->> 'tax_rate')::numeric, (v_line ->> 'tax')::numeric, (v_line ->> 'line_total')::numeric)
    returning id into v_item_id;

    select pc.purchase_price into v_cost from public.product_costs pc where pc.variant_id = (v_line ->> 'variant_id')::uuid;
    if v_cost is not null then insert into public.sale_item_costs (sale_item_id, unit_cost) values (v_item_id, v_cost); end if;

    for alloc in
      select * from app_private.consume_stock((v_line ->> 'variant_id')::uuid, (v_line ->> 'qty')::numeric,
                                               'sale', true, 'sale', v_sale_id, v_inv_no, null)
    loop
      if alloc.o_batch_id is not null then
        insert into public.sale_item_batches (sale_item_id, batch_id, quantity) values (v_item_id, alloc.o_batch_id, alloc.o_qty)
        on conflict (sale_item_id, batch_id) do update set quantity = public.sale_item_batches.quantity + excluded.quantity;
      end if;
    end loop;
  end loop;

  v_status := case when v_paid <= 0 then 'unpaid' when v_paid >= v_total then 'paid' else 'partial' end;

  insert into public.invoices (invoice_no, sale_id, customer_id, customer_name, customer_phone, customer_address,
      shop_name, shop_phone, shop_address, shop_gstin, gst_enabled, price_includes_tax,
      subtotal, discount_total, taxable_total, tax_total, round_off, grand_total, paid_amount, balance_amount,
      payment_status, payment_method, notes, payment_details, terms, thank_you, signature_label,
      corrects_invoice_id, created_by, created_by_name)
  values (v_inv_no, v_sale_id, p_customer_id, v_name, v_phone, v_addr,
      st.shop_name, st.shop_phone, st.shop_address, st.gstin, st.gst_enabled, st.price_includes_tax,
      v_sub, v_disc, v_taxable_tot, v_tax_tot, v_round, v_total, v_paid, v_credit,
      v_status, case when v_paid <= 0 then 'credit' when v_cash > 0 and v_online > 0 then 'mixed' when v_cash > 0 then 'cash' else 'online' end,
      v_note, st.payment_details, st.terms, st.thank_you, st.signature_label,
      p_corrects_invoice_id, v_uid, app_private.actor_name())
  returning id into v_inv_id;

  insert into public.invoice_items (invoice_id, line_no, variant_id, product_name, variant_label, unit, hsn_code,
                                    quantity, rate, discount_amount, tax_rate, taxable_amount, tax_amount, line_total)
  select v_inv_id, (row_number() over (order by (e.value ->> 'ord')::int))::int, (e.value ->> 'variant_id')::uuid,
         e.value ->> 'product_name', e.value ->> 'label', e.value ->> 'unit', coalesce(e.value ->> 'hsn', ''),
         (e.value ->> 'qty')::numeric, (e.value ->> 'rate')::numeric, (e.value ->> 'discount')::numeric,
         (e.value ->> 'tax_rate')::numeric, (e.value ->> 'taxable')::numeric, (e.value ->> 'tax')::numeric,
         (e.value ->> 'line_total')::numeric
    from jsonb_array_elements(v_lines) e;

  if p_customer_id is not null then
    insert into public.customer_ledger (customer_id, entry_type, amount, sale_id, note, created_by)
    values (p_customer_id, 'sale', v_total, v_sale_id, v_inv_no, v_uid);
  end if;
  if v_paid > 0 then
    select w.o_cash, w.o_online into v_cp, v_op from app_private.write_payment_rows(p_customer_id, v_sale_id, v_inv_no, v_pay) w;
    perform app_private.write_payment_record(v_inv_id, v_pay, v_cp, v_op, null, null);
  end if;

  perform app_private.invoice_log(v_inv_id, 'issued',
    case when p_corrects_invoice_id is not null then 'Replaces ' || v_old.invoice_no else '' end,
    jsonb_build_object('grand_total', v_total, 'paid', v_paid, 'cash', v_cash, 'online', v_online, 'items', jsonb_array_length(v_lines)));
  if p_corrects_invoice_id is not null then
    update public.invoices set replaced_by_invoice_id = v_inv_id where id = p_corrects_invoice_id;
  end if;

  perform app_private.notify('owner', 'new_sale', 'New invoice ' || v_inv_no,
    'Rs ' || trim_scale(v_total)::text || ' - ' || v_name, '/admin/invoices/' || v_inv_id);
  if v_credit > 0 then
    perform app_private.notify('owner', 'pending_credit', 'Credit invoice ' || v_inv_no,
      v_name || ' owes Rs ' || trim_scale(v_credit)::text, '/admin/customers');
  end if;

  return jsonb_build_object('invoice_id', v_inv_id, 'invoice_no', v_inv_no, 'total', v_total,
    'paid', v_paid, 'credit', v_credit, 'duplicate', false);
end $function$;

-- ------------------------------------------------------------------ correct details (never amounts)
create or replace function public.update_invoice_details(p_invoice_id uuid, p_changes jsonb, p_reason text)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare
  inv public.invoices; k text; v_new text; v_old text; v_diff jsonb := '{}'::jsonb;
  v_name text; v_phone text; v_addr text; v_notes text;
begin
  if not app_private.has_perm('edit_invoice') then raise exception 'permission_denied: edit_invoice' using errcode = '42501'; end if;
  if char_length(btrim(coalesce(p_reason, ''))) < 3 then raise exception 'reason_required'; end if;
  if p_changes is null or jsonb_typeof(p_changes) <> 'object' then raise exception 'invalid_field'; end if;
  select * into inv from public.invoices where id = p_invoice_id for update;
  if not found then raise exception 'invoice_not_found'; end if;
  if inv.status <> 'issued' then raise exception 'invoice_cancelled'; end if;

  v_name := inv.customer_name; v_phone := inv.customer_phone; v_addr := inv.customer_address; v_notes := inv.notes;
  for k in select jsonb_object_keys(p_changes) loop
    v_new := btrim(coalesce(p_changes ->> k, ''));
    if k = 'customer_name' then
      if char_length(v_new) not between 1 and 120 then raise exception 'invalid_name'; end if;
      v_name := v_new;
    elsif k = 'customer_phone' then
      if v_new <> '' and v_new !~ '^[6-9][0-9]{9}$' then raise exception 'invalid_phone'; end if;
      v_phone := v_new;
    elsif k = 'customer_address' then
      if char_length(v_new) > 300 then raise exception 'text_too_long'; end if;
      v_addr := v_new;
    elsif k = 'notes' then
      if char_length(v_new) > 500 then raise exception 'text_too_long'; end if;
      v_notes := v_new;
    else
      raise exception 'invalid_field';
    end if;
  end loop;

  if v_name is distinct from inv.customer_name then v_diff := v_diff || jsonb_build_object('customer_name', jsonb_build_object('old', inv.customer_name, 'new', v_name)); end if;
  if v_phone is distinct from inv.customer_phone then v_diff := v_diff || jsonb_build_object('customer_phone', jsonb_build_object('old', inv.customer_phone, 'new', v_phone)); end if;
  if v_addr is distinct from inv.customer_address then v_diff := v_diff || jsonb_build_object('customer_address', jsonb_build_object('old', inv.customer_address, 'new', v_addr)); end if;
  if v_notes is distinct from inv.notes then v_diff := v_diff || jsonb_build_object('notes', jsonb_build_object('old', inv.notes, 'new', v_notes)); end if;
  if v_diff = '{}'::jsonb then raise exception 'no_changes'; end if;

  update public.invoices set customer_name = v_name, customer_phone = v_phone, customer_address = v_addr, notes = v_notes,
         revision = revision + 1, updated_at = now()
   where id = p_invoice_id;
  perform app_private.invoice_log(p_invoice_id, 'edited', p_reason, v_diff);
  return jsonb_build_object('invoice_id', p_invoice_id, 'revision', inv.revision + 1);
end $$;


-- ------------------------------------------------------------------ receive money against one invoice
create or replace function public.record_invoice_payment(p_invoice_id uuid, p_payment jsonb, p_request_id uuid default null)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare inv public.invoices; v_pay jsonb; v_cash numeric; v_online numeric; v_cp uuid; v_op uuid; v_rid uuid; v_rno text; v_after numeric; v_ex record;
begin
  if not app_private.has_perm('credit') then raise exception 'permission_denied: credit' using errcode = '42501'; end if;
  if p_request_id is not null then
    select r.id, r.receipt_no, r.invoice_id into v_ex from public.payment_records r where r.request_id = p_request_id;
    if found then return jsonb_build_object('record_id', v_ex.id, 'receipt_no', v_ex.receipt_no, 'duplicate', true); end if;
  end if;
  -- the row lock makes two people paying the same invoice at the same moment wait for each other
  select * into inv from public.invoices where id = p_invoice_id for update;
  if not found then raise exception 'invoice_not_found'; end if;
  if inv.status <> 'issued' then raise exception 'invoice_cancelled'; end if;
  v_pay := app_private.parse_payment(p_payment, (inv.invoice_date at time zone 'Asia/Kolkata')::date);
  v_cash := (v_pay ->> 'cash')::numeric; v_online := (v_pay ->> 'online')::numeric;
  if v_cash + v_online <= 0 then raise exception 'payment_required'; end if;
  if v_cash + v_online > inv.balance_amount then raise exception 'exceeds_balance'; end if;
  if v_online > 0 then perform app_private.assert_new_utr(v_pay ->> 'utr'); end if;

  select w.o_cash, w.o_online into v_cp, v_op from app_private.write_payment_rows(inv.customer_id, inv.sale_id, inv.invoice_no, v_pay) w;
  v_rid := app_private.write_payment_record(p_invoice_id, v_pay, v_cp, v_op, p_request_id, null);
  select receipt_no into v_rno from public.payment_records where id = v_rid;
  perform app_private.refresh_invoice_payment(p_invoice_id);
  perform app_private.invoice_log(p_invoice_id, 'payment', v_pay ->> 'note',
    jsonb_build_object('record_id', v_rid, 'receipt_no', v_rno, 'cash', v_cash, 'online', v_online,
                       'online_type', v_pay ->> 'type', 'utr', v_pay ->> 'utr'));
  select balance_amount into v_after from public.invoices where id = p_invoice_id;
  perform app_private.notify('owner', 'payment', 'Payment received',
    inv.customer_name || ' paid Rs ' || trim_scale(v_cash + v_online)::text || ' on ' || inv.invoice_no, '/admin/invoices/' || p_invoice_id);
  return jsonb_build_object('record_id', v_rid, 'receipt_no', v_rno, 'balance_after', v_after, 'duplicate', false);
end $$;

-- A payment taken against the customer's account (Customers screen) is applied to the oldest unpaid invoices first.
create or replace function public.receive_customer_payment(p_customer_id uuid, p_payment jsonb, p_request_id uuid default null)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare
  v_pay jsonb; v_cash numeric; v_online numeric; v_total numeric; v_due numeric; v_name text;
  v_cp uuid; v_op uuid; v_rc numeric; v_ro numeric; v_take numeric; v_tc numeric; v_to numeric; v_first boolean := true;
  inv record; v_ex record; v_rid uuid; v_bal numeric;
begin
  if not app_private.has_perm('credit') then raise exception 'permission_denied: credit' using errcode = '42501'; end if;
  if p_request_id is not null then
    select r.id, r.receipt_no into v_ex from public.payment_records r where r.request_id = p_request_id;
    if found then return jsonb_build_object('record_id', v_ex.id, 'receipt_no', v_ex.receipt_no, 'duplicate', true); end if;
  end if;
  select c.name into v_name from public.customers c where c.id = p_customer_id for update;
  if not found then raise exception 'customer_not_found'; end if;
  v_pay := app_private.parse_payment(p_payment, null);
  v_cash := (v_pay ->> 'cash')::numeric; v_online := (v_pay ->> 'online')::numeric; v_total := v_cash + v_online;
  if v_total <= 0 then raise exception 'payment_required'; end if;
  select coalesce(sum(i.balance_amount), 0) into v_due from public.invoices i
   where i.customer_id = p_customer_id and i.status = 'issued' and i.balance_amount > 0;
  if v_total > v_due then raise exception 'exceeds_outstanding'; end if;
  if v_online > 0 then perform app_private.assert_new_utr(v_pay ->> 'utr'); end if;

  select w.o_cash, w.o_online into v_cp, v_op from app_private.write_payment_rows(p_customer_id, null, null, v_pay) w;
  v_rc := v_cash; v_ro := v_online;
  for inv in
    select i.id, i.invoice_no, i.balance_amount from public.invoices i
     where i.customer_id = p_customer_id and i.status = 'issued' and i.balance_amount > 0
     order by i.invoice_date, i.invoice_no for update
  loop
    exit when v_rc + v_ro <= 0;
    v_take := least(inv.balance_amount, v_rc + v_ro);
    v_tc := least(v_rc, v_take); v_to := v_take - v_tc;
    v_rid := app_private.write_payment_record(inv.id, v_pay, v_cp, v_op, case when v_first then p_request_id end, null, v_tc, v_to);
    v_first := false;
    v_rc := v_rc - v_tc; v_ro := v_ro - v_to;
    perform app_private.refresh_invoice_payment(inv.id);
    perform app_private.invoice_log(inv.id, 'payment', v_pay ->> 'note',
      jsonb_build_object('record_id', v_rid, 'cash', v_tc, 'online', v_to, 'online_type', v_pay ->> 'type',
                         'utr', v_pay ->> 'utr', 'applied_from_account', true));
  end loop;
  select coalesce(sum(l.amount), 0) into v_bal from public.customer_ledger l where l.customer_id = p_customer_id;
  perform app_private.notify('owner', 'payment', 'Payment received',
    v_name || ' paid Rs ' || trim_scale(v_total)::text, '/admin/customers');
  return jsonb_build_object('balance_after', v_bal, 'duplicate', false);
end $$;

-- The older Customers screen call keeps working: it becomes a cash or online payment.
create or replace function public.record_customer_payment(
  p_customer_id uuid, p_amount numeric, p_method text,
  p_reference text default ''::text, p_note text default ''::text, p_request_id uuid default null::uuid)
returns jsonb language plpgsql security definer set search_path = ''
as $function$
begin
  if p_method is null or p_method not in ('cash', 'upi', 'bank_transfer') then raise exception 'invalid_method'; end if;
  if p_amount is null or p_amount <= 0 or p_amount <> round(p_amount, 2) then raise exception 'invalid_amount'; end if;
  return public.receive_customer_payment(p_customer_id,
    case when p_method = 'cash' then jsonb_build_object('cash_amount', p_amount, 'note', coalesce(p_note, ''))
         else jsonb_build_object('online_amount', p_amount, 'online_type', p_method, 'utr', coalesce(p_reference, ''), 'note', coalesce(p_note, '')) end,
    p_request_id);
end $function$;

-- ------------------------------------------------------------------ void and correct (owner only)
create or replace function app_private.void_payment_core(p_record uuid, p_reason text)
returns public.payment_records language plpgsql security definer set search_path = ''
as $$
declare r public.payment_records; inv public.invoices; v_inv uuid;
begin
  if char_length(btrim(coalesce(p_reason, ''))) < 3 then raise exception 'reason_required'; end if;
  select r0.invoice_id into v_inv from public.payment_records r0 where r0.id = p_record;
  if not found then raise exception 'payment_not_found'; end if;
  select * into inv from public.invoices where id = v_inv for update;
  select * into r from public.payment_records where id = p_record for update;
  if r.status <> 'active' then raise exception 'payment_voided'; end if;
  if inv.status <> 'issued' then raise exception 'invoice_cancelled'; end if;
  update public.payment_records set status = 'voided', voided_at = now(), voided_by = (select auth.uid()),
         void_reason = left(btrim(p_reason), 500) where id = p_record returning * into r;
  if inv.customer_id is not null then
    insert into public.customer_ledger (customer_id, entry_type, amount, sale_id, payment_id, note, created_by)
    values (inv.customer_id, 'adjustment', r.total_amount, inv.sale_id, coalesce(r.online_payment_id, r.cash_payment_id),
            left('Payment ' || r.receipt_no || ' voided: ' || btrim(p_reason), 500), (select auth.uid()));
  end if;
  perform app_private.refresh_invoice_payment(inv.id);
  perform app_private.invoice_log(inv.id, 'payment_voided', p_reason,
    jsonb_build_object('record_id', r.id, 'receipt_no', r.receipt_no, 'cash', r.cash_amount, 'online', r.online_amount, 'utr', r.utr));
  return r;
end $$;

create or replace function public.void_payment_record(p_record_id uuid, p_reason text)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare r public.payment_records;
begin
  if not app_private.is_owner() then raise exception 'permission_denied: owner only' using errcode = '42501'; end if;
  r := app_private.void_payment_core(p_record_id, p_reason);
  return jsonb_build_object('record_id', r.id, 'receipt_no', r.receipt_no, 'status', r.status);
end $$;

-- Replace a wrong payment by a right one in a single step: the old receipt is voided, the new one points back at it.
create or replace function public.correct_payment_record(p_record_id uuid, p_payment jsonb, p_reason text)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare
  old public.payment_records; inv public.invoices; v_pay jsonb; v_cash numeric; v_online numeric;
  v_cp uuid; v_op uuid; v_rid uuid; v_rno text;
begin
  if not app_private.is_owner() then raise exception 'permission_denied: owner only' using errcode = '42501'; end if;
  old := app_private.void_payment_core(p_record_id, p_reason);
  select * into inv from public.invoices where id = old.invoice_id;
  v_pay := app_private.parse_payment(p_payment, (inv.invoice_date at time zone 'Asia/Kolkata')::date);
  v_cash := (v_pay ->> 'cash')::numeric; v_online := (v_pay ->> 'online')::numeric;
  if v_cash + v_online <= 0 then raise exception 'payment_required'; end if;
  if v_cash + v_online > inv.balance_amount then raise exception 'exceeds_balance'; end if;
  if v_online > 0 then perform app_private.assert_new_utr(v_pay ->> 'utr'); end if;
  select w.o_cash, w.o_online into v_cp, v_op from app_private.write_payment_rows(inv.customer_id, inv.sale_id, inv.invoice_no, v_pay) w;
  v_rid := app_private.write_payment_record(inv.id, v_pay, v_cp, v_op, null, old.id);
  select receipt_no into v_rno from public.payment_records where id = v_rid;
  perform app_private.refresh_invoice_payment(inv.id);
  perform app_private.invoice_log(inv.id, 'payment_corrected', p_reason,
    jsonb_build_object('old_record_id', old.id, 'old_receipt_no', old.receipt_no, 'new_record_id', v_rid, 'new_receipt_no', v_rno,
                       'old', jsonb_build_object('cash', old.cash_amount, 'online', old.online_amount, 'utr', old.utr),
                       'new', jsonb_build_object('cash', v_cash, 'online', v_online, 'utr', v_pay ->> 'utr')));
  return jsonb_build_object('record_id', v_rid, 'receipt_no', v_rno, 'status', 'active');
end $$;

-- ------------------------------------------------------------------ grants
revoke all on function public.create_invoice(uuid, uuid, text, text, text, jsonb, jsonb, text, text, uuid) from public, anon;
revoke all on function public.update_invoice_details(uuid, jsonb, text) from public, anon;
revoke all on function public.record_invoice_payment(uuid, jsonb, uuid) from public, anon;
revoke all on function public.receive_customer_payment(uuid, jsonb, uuid) from public, anon;
revoke all on function public.record_customer_payment(uuid, numeric, text, text, text, uuid) from public, anon;
revoke all on function public.void_payment_record(uuid, text) from public, anon;
revoke all on function public.correct_payment_record(uuid, jsonb, text) from public, anon;
grant execute on function public.create_invoice(uuid, uuid, text, text, text, jsonb, jsonb, text, text, uuid) to authenticated;
grant execute on function public.update_invoice_details(uuid, jsonb, text) to authenticated;
grant execute on function public.record_invoice_payment(uuid, jsonb, uuid) to authenticated;
grant execute on function public.receive_customer_payment(uuid, jsonb, uuid) to authenticated;
grant execute on function public.record_customer_payment(uuid, numeric, text, text, text, uuid) to authenticated;
grant execute on function public.void_payment_record(uuid, text) to authenticated;
grant execute on function public.correct_payment_record(uuid, jsonb, text) to authenticated;
revoke all on function app_private.parse_payment(jsonb, date), app_private.assert_new_utr(text), app_private.pay_ts(date),
  app_private.write_payment_rows(uuid, uuid, text, jsonb), app_private.write_payment_record(uuid, jsonb, uuid, uuid, uuid, uuid, numeric, numeric),
  app_private.void_payment_core(uuid, text) from public, anon, authenticated;
