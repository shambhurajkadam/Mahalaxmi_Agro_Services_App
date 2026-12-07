-- Billing support:
--  1. create_sale: selling on credit now needs the 'credit' permission (owner always has it).
--  2. list_customers(): customers with the amount each one owes, for the Customers and Billing screens.

create or replace function public.create_sale(
  p_idempotency_key uuid, p_customer_id uuid, p_items jsonb,
  p_payments jsonb default '[]'::jsonb, p_note text default ''::text, p_aadhaar_last4 text default null::text)
returns jsonb
language plpgsql
security definer
set search_path to ''
as $function$
declare
  v_uid uuid := (select auth.uid());
  v_existing record; vr record; alloc record; pay record;
  v_lines jsonb := '[]'::jsonb; v_line jsonb;
  v_unit numeric; v_gross numeric; v_lt numeric; v_gst numeric;
  v_sub numeric := 0; v_gst_tot numeric := 0; v_disc numeric := 0; v_sum numeric := 0;
  v_total numeric; v_round numeric; v_paid numeric := 0; v_credit numeric;
  v_sale_id uuid; v_inv_no text; v_item_id uuid; v_cost numeric; v_pay_id uuid; v_cust_name text;
begin
  if not app_private.has_perm('billing') then raise exception 'permission_denied: billing' using errcode = '42501'; end if;
  if p_idempotency_key is null then raise exception 'idempotency_key_required'; end if;

  select s.id, s.invoice_no, s.total, s.paid_amount into v_existing from public.sales s where s.idempotency_key = p_idempotency_key;
  if found then
    return jsonb_build_object('sale_id', v_existing.id, 'invoice_no', v_existing.invoice_no,
      'total', v_existing.total, 'paid', v_existing.paid_amount, 'duplicate', true);
  end if;

  if p_items is null or jsonb_typeof(p_items) <> 'array' or jsonb_array_length(p_items) not between 1 and 100 then raise exception 'invalid_items'; end if;
  if p_payments is null then p_payments := '[]'::jsonb; end if;
  if jsonb_typeof(p_payments) <> 'array' or jsonb_array_length(p_payments) > 10 then raise exception 'invalid_payments'; end if;
  if p_aadhaar_last4 is not null and p_aadhaar_last4 !~ '^[0-9]{4}$' then raise exception 'invalid_aadhaar'; end if;
  if p_customer_id is not null then
    select c.name into v_cust_name from public.customers c where c.id = p_customer_id and c.is_active;
    if not found then raise exception 'customer_not_found'; end if;
  end if;

  -- Pass 1: price every line from the database (sorted so stock locks are always taken in the same order).
  for pay in
    select x.variant_id, x.quantity, coalesce(x.discount_amount, 0) as discount_amount
    from jsonb_to_recordset(p_items) as x(variant_id uuid, quantity numeric, discount_amount numeric)
    order by x.variant_id
  loop
    if pay.variant_id is null or pay.quantity is null or pay.quantity <= 0 or pay.quantity > 100000
       or pay.quantity <> round(pay.quantity, 3) or pay.discount_amount < 0 then raise exception 'invalid_item'; end if;
    select v.id, v.label, v.mrp, v.selling_price, v.discount_percent, p.name, p.hsn_code, p.gst_rate
      into vr
    from public.product_variants v join public.products p on p.id = v.product_id
    where v.id = pay.variant_id and v.is_active and p.archived_at is null;
    if not found then raise exception 'item_not_available'; end if;
    v_unit  := round(vr.selling_price * (1 - vr.discount_percent / 100), 2);
    v_gross := round(v_unit * pay.quantity, 2);
    if pay.discount_amount > v_gross then raise exception 'discount_too_large'; end if;
    v_lt  := v_gross - pay.discount_amount;
    v_gst := round(v_lt * vr.gst_rate / (100 + vr.gst_rate), 2);
    v_sum := v_sum + v_lt; v_gst_tot := v_gst_tot + v_gst; v_sub := v_sub + (v_lt - v_gst);
    v_disc := v_disc + (round(vr.selling_price * pay.quantity, 2) - v_lt);
    v_lines := v_lines || jsonb_build_object('variant_id', vr.id, 'product_name', vr.name, 'label', vr.label,
      'hsn', vr.hsn_code, 'qty', pay.quantity, 'mrp', vr.mrp, 'unit_price', v_unit, 'discount', pay.discount_amount,
      'gst_rate', vr.gst_rate, 'gst', v_gst, 'line_total', v_lt);
  end loop;

  v_total := round(v_sum);
  v_round := v_total - v_sum;
  if v_total <= 0 then raise exception 'invalid_total'; end if;

  for pay in
    select x.method, x.amount from jsonb_to_recordset(p_payments) as x(method text, amount numeric)
  loop
    if pay.method is null or pay.method not in ('cash', 'upi', 'bank_transfer')
       or pay.amount is null or pay.amount <= 0 or pay.amount <> round(pay.amount, 2) then raise exception 'invalid_payment'; end if;
    v_paid := v_paid + pay.amount;
  end loop;
  if v_paid > v_total then raise exception 'overpayment'; end if;
  v_credit := v_total - v_paid;
  if v_credit > 0 and p_customer_id is null then raise exception 'customer_required_for_credit'; end if;
  -- NEW: an unpaid balance is a loan to the customer, so it needs the credit permission.
  if v_credit > 0 and not app_private.has_perm('credit') then raise exception 'permission_denied: credit' using errcode = '42501'; end if;

  insert into public.sales (idempotency_key, customer_id, subtotal, discount_total, gst_total, round_off, total, paid_amount, note, aadhaar_last4, created_by)
  values (p_idempotency_key, p_customer_id, v_sub, v_disc, v_gst_tot, v_round, v_total, v_paid, left(coalesce(p_note, ''), 500), p_aadhaar_last4, v_uid)
  on conflict (idempotency_key) do nothing
  returning id, invoice_no into v_sale_id, v_inv_no;

  if v_sale_id is null then
    select s.id, s.invoice_no, s.total, s.paid_amount into v_existing from public.sales s where s.idempotency_key = p_idempotency_key;
    return jsonb_build_object('sale_id', v_existing.id, 'invoice_no', v_existing.invoice_no,
      'total', v_existing.total, 'paid', v_existing.paid_amount, 'duplicate', true);
  end if;

  -- Pass 2: record items and deduct stock (all-or-nothing: any shortage cancels the whole bill).
  for v_line in select e from jsonb_array_elements(v_lines) e loop
    insert into public.sale_items (sale_id, variant_id, product_name, variant_label, hsn_code, quantity, mrp, unit_price, discount_amount, gst_rate, gst_amount, line_total)
    values (v_sale_id, (v_line ->> 'variant_id')::uuid, v_line ->> 'product_name', v_line ->> 'label', v_line ->> 'hsn',
            (v_line ->> 'qty')::numeric, (v_line ->> 'mrp')::numeric, (v_line ->> 'unit_price')::numeric,
            (v_line ->> 'discount')::numeric, (v_line ->> 'gst_rate')::numeric, (v_line ->> 'gst')::numeric, (v_line ->> 'line_total')::numeric)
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

  if p_customer_id is not null then
    insert into public.customer_ledger (customer_id, entry_type, amount, sale_id, note, created_by)
    values (p_customer_id, 'sale', v_total, v_sale_id, v_inv_no, v_uid);
  end if;
  for pay in
    select x.method, x.amount, coalesce(x.reference, '') as reference
    from jsonb_to_recordset(p_payments) as x(method text, amount numeric, reference text)
  loop
    insert into public.payments (party_type, customer_id, sale_id, amount, method, reference, created_by)
    values ('customer', p_customer_id, v_sale_id, pay.amount, pay.method, left(pay.reference, 100), v_uid)
    returning id into v_pay_id;
    if p_customer_id is not null then
      insert into public.customer_ledger (customer_id, entry_type, amount, sale_id, payment_id, note, created_by)
      values (p_customer_id, 'payment', -pay.amount, v_sale_id, v_pay_id, v_inv_no, v_uid);
    end if;
  end loop;

  perform app_private.notify('owner', 'new_sale', 'New sale ' || v_inv_no,
    'Rs ' || trim_scale(v_total)::text || coalesce(' - ' || v_cust_name, ''), '/sales/' || v_sale_id);
  if v_credit > 0 then
    perform app_private.notify('owner', 'pending_credit', 'Credit sale ' || v_inv_no,
      v_cust_name || ' owes Rs ' || trim_scale(v_credit)::text, '/customers/' || p_customer_id);
  end if;

  return jsonb_build_object('sale_id', v_sale_id, 'invoice_no', v_inv_no, 'total', v_total,
    'paid', v_paid, 'credit', v_credit, 'duplicate', false);
end $function$;

revoke all on function public.create_sale(uuid, uuid, jsonb, jsonb, text, text) from public, anon;
grant execute on function public.create_sale(uuid, uuid, jsonb, jsonb, text, text) to authenticated;

-- Customers with what each one owes (sum of the customer ledger).
create or replace function public.list_customers(p_search text default '')
returns table (id uuid, customer_code text, name text, phone text, village text, balance numeric)
language plpgsql
stable
security definer
set search_path to ''
as $function$
declare v_q text := replace(replace(replace(coalesce(trim(p_search), ''), '\', '\\'), '%', '\%'), '_', '\_');
begin
  if not (app_private.has_perm('customers') or app_private.has_perm('billing') or app_private.has_perm('credit')) then
    raise exception 'permission_denied: customers' using errcode = '42501';
  end if;
  return query
  select c.id, c.customer_code, c.name, c.phone, c.village,
         coalesce((select sum(l.amount) from public.customer_ledger l where l.customer_id = c.id), 0)::numeric
  from public.customers c
  where c.is_active
    and (v_q = '' or c.name ilike '%' || v_q || '%' or coalesce(c.phone, '') ilike '%' || v_q || '%' or coalesce(c.village, '') ilike '%' || v_q || '%')
  order by c.name
  limit 500;
end $function$;

revoke all on function public.list_customers(text) from public, anon;
grant execute on function public.list_customers(text) to authenticated;
