-- Invoices (part 3 of 4): reading. Invoice list and detail, payment dashboard, payment history.
-- Everything here needs the billing permission; nothing is readable by farmers (anon).

-- ------------------------------------------------------------------ invoices
create or replace function public.list_invoices(
  p_search text default '', p_from date default null, p_to date default null,
  p_customer uuid default null, p_status text default '', p_limit integer default 50, p_offset integer default 0)
returns table (id uuid, invoice_no text, invoice_date timestamptz, customer_id uuid, customer_name text, customer_phone text,
               grand_total numeric, paid_amount numeric, balance_amount numeric, payment_status text, payment_method text,
               status text, created_by_name text, items_count bigint, total_count bigint)
language plpgsql stable security definer set search_path = ''
as $$
declare v_q text := replace(replace(replace(coalesce(btrim(p_search), ''), '\', '\\'), '%', '\%'), '_', '\_');
begin
  if not app_private.has_perm('billing') then raise exception 'permission_denied: billing' using errcode = '42501'; end if;
  if p_status is not null and p_status not in ('', 'issued', 'cancelled', 'paid', 'partial', 'unpaid') then raise exception 'invalid_status'; end if;
  return query
  select i.id, i.invoice_no, i.invoice_date, i.customer_id, i.customer_name, i.customer_phone,
         i.grand_total, i.paid_amount, i.balance_amount, i.payment_status, i.payment_method, i.status, i.created_by_name,
         (select count(*) from public.invoice_items x where x.invoice_id = i.id),
         count(*) over ()
    from public.invoices i
   where (v_q = '' or i.invoice_no ilike '%' || v_q || '%' or i.customer_name ilike '%' || v_q || '%' or i.customer_phone ilike '%' || v_q || '%')
     and (p_from is null or (i.invoice_date at time zone 'Asia/Kolkata')::date >= p_from)
     and (p_to is null or (i.invoice_date at time zone 'Asia/Kolkata')::date <= p_to)
     and (p_customer is null or i.customer_id = p_customer)
     and (coalesce(p_status, '') = ''
          or (p_status in ('issued', 'cancelled') and i.status = p_status)
          or (p_status in ('paid', 'partial', 'unpaid') and i.status = 'issued' and i.payment_status = p_status))
   order by i.invoice_date desc, i.invoice_no desc
   limit least(greatest(coalesce(p_limit, 50), 1), 200) offset greatest(coalesce(p_offset, 0), 0);
end $$;

create or replace function public.get_invoice(p_invoice_id uuid)
returns jsonb language plpgsql stable security definer set search_path = ''
as $$
declare inv public.invoices; v_prev text; v_next text;
begin
  if not app_private.has_perm('billing') then raise exception 'permission_denied: billing' using errcode = '42501'; end if;
  select * into inv from public.invoices where id = p_invoice_id;
  if not found then raise exception 'invoice_not_found'; end if;
  select i.invoice_no into v_prev from public.invoices i where i.id = inv.corrects_invoice_id;
  select i.invoice_no into v_next from public.invoices i where i.id = inv.replaced_by_invoice_id;
  return jsonb_build_object(
    'invoice', to_jsonb(inv) || jsonb_build_object('corrects_invoice_no', v_prev, 'replaced_by_invoice_no', v_next),
    'items', coalesce((select jsonb_agg(to_jsonb(x) order by x.line_no) from public.invoice_items x where x.invoice_id = inv.id), '[]'::jsonb),
    'payments', coalesce((select jsonb_agg(to_jsonb(r) order by r.paid_at, r.id) from public.payment_records r where r.invoice_id = inv.id), '[]'::jsonb),
    'audit', coalesce((select jsonb_agg(to_jsonb(a) order by a.id) from public.invoice_audit a where a.invoice_id = inv.id), '[]'::jsonb));
end $$;

-- ------------------------------------------------------------------ payment dashboard
-- Cards for today / this month / outstanding are always for everything. The period, the daily series and the
-- split by payment type follow the date range and the payment-method filter ('' | cash | online | both).
-- Receipts on cancelled invoices are not counted.
create or replace function public.payment_summary(p_from date default null, p_to date default null, p_method text default '')
returns jsonb language plpgsql stable security definer set search_path = ''
as $$
declare
  v_today date := (now() at time zone 'Asia/Kolkata')::date;
  v_month date := date_trunc('month', (now() at time zone 'Asia/Kolkata'))::date;
  v_from date := coalesce(p_from, (now() at time zone 'Asia/Kolkata')::date - 29);
  v_to date := coalesce(p_to, (now() at time zone 'Asia/Kolkata')::date);
  v_t jsonb; v_m jsonb; v_r jsonb; v_daily jsonb; v_types jsonb; v_out numeric; v_outn bigint;
begin
  if not app_private.has_perm('billing') then raise exception 'permission_denied: billing' using errcode = '42501'; end if;
  if coalesce(p_method, '') not in ('', 'cash', 'online', 'both') then raise exception 'invalid_method'; end if;
  if v_from > v_to or v_to - v_from > 400 then raise exception 'invalid_range'; end if;

  select jsonb_build_object('cash', coalesce(sum(r.cash_amount), 0), 'online', coalesce(sum(r.online_amount), 0),
                            'total', coalesce(sum(r.total_amount), 0), 'count', count(*))
    into v_t from public.payment_records r join public.invoices i on i.id = r.invoice_id
   where r.status = 'active' and i.status = 'issued' and r.payment_date = v_today;
  select jsonb_build_object('cash', coalesce(sum(r.cash_amount), 0), 'online', coalesce(sum(r.online_amount), 0),
                            'total', coalesce(sum(r.total_amount), 0), 'count', count(*))
    into v_m from public.payment_records r join public.invoices i on i.id = r.invoice_id
   where r.status = 'active' and i.status = 'issued' and r.payment_date >= v_month and r.payment_date <= v_today;

  select jsonb_build_object('from', v_from, 'to', v_to, 'cash', coalesce(sum(r.cash_amount), 0), 'online', coalesce(sum(r.online_amount), 0),
                            'total', coalesce(sum(r.total_amount), 0), 'count', count(*))
    into v_r from public.payment_records r join public.invoices i on i.id = r.invoice_id
   where r.status = 'active' and i.status = 'issued' and r.payment_date between v_from and v_to
     and (coalesce(p_method, '') = '' or (p_method = 'cash' and r.online_amount = 0) or (p_method = 'online' and r.cash_amount = 0)
          or (p_method = 'both' and r.cash_amount > 0 and r.online_amount > 0));

  select coalesce(jsonb_agg(jsonb_build_object('date', d.day::date, 'cash', coalesce(x.cash, 0), 'online', coalesce(x.online, 0)) order by d.day), '[]'::jsonb)
    into v_daily
    from generate_series(v_from, v_to, interval '1 day') as d(day)
    left join (
      select r.payment_date as day, sum(r.cash_amount) as cash, sum(r.online_amount) as online
        from public.payment_records r join public.invoices i on i.id = r.invoice_id
       where r.status = 'active' and i.status = 'issued' and r.payment_date between v_from and v_to
         and (coalesce(p_method, '') = '' or (p_method = 'cash' and r.online_amount = 0) or (p_method = 'online' and r.cash_amount = 0)
              or (p_method = 'both' and r.cash_amount > 0 and r.online_amount > 0))
       group by r.payment_date) x on x.day = d.day::date;

  select coalesce(jsonb_agg(jsonb_build_object('type', t.type, 'amount', t.amount, 'count', t.n) order by t.amount desc), '[]'::jsonb)
    into v_types
    from (
      select 'cash'::text as type, sum(r.cash_amount) as amount, count(*) as n
        from public.payment_records r join public.invoices i on i.id = r.invoice_id
       where r.status = 'active' and i.status = 'issued' and r.payment_date between v_from and v_to and r.cash_amount > 0
         and (coalesce(p_method, '') = '' or (p_method = 'cash' and r.online_amount = 0) or (p_method = 'online' and r.cash_amount = 0)
              or (p_method = 'both' and r.cash_amount > 0 and r.online_amount > 0))
       having count(*) > 0
      union all
      select r.online_type, sum(r.online_amount), count(*)
        from public.payment_records r join public.invoices i on i.id = r.invoice_id
       where r.status = 'active' and i.status = 'issued' and r.payment_date between v_from and v_to and r.online_amount > 0
         and (coalesce(p_method, '') = '' or (p_method = 'cash' and r.online_amount = 0) or (p_method = 'online' and r.cash_amount = 0)
              or (p_method = 'both' and r.cash_amount > 0 and r.online_amount > 0))
       group by r.online_type) t;

  select coalesce(sum(i.balance_amount), 0), count(*) into v_out, v_outn
    from public.invoices i where i.status = 'issued' and i.balance_amount > 0;

  return jsonb_build_object('today', v_t, 'month', v_m, 'range', v_r, 'daily', v_daily, 'by_type', v_types,
                            'outstanding', v_out, 'outstanding_count', v_outn);
end $$;

-- ------------------------------------------------------------------ payment history
create or replace function public.list_payments(
  p_search text default '', p_from date default null, p_to date default null, p_method text default '',
  p_online_type text default '', p_status text default '', p_limit integer default 50, p_offset integer default 0)
returns table (id uuid, receipt_no text, invoice_id uuid, invoice_no text, invoice_status text, customer_name text, customer_phone text,
               cash_amount numeric, online_amount numeric, total_amount numeric, online_type text, utr text,
               payment_date date, paid_at timestamptz, received_by text, note text, status text, total_count bigint)
language plpgsql stable security definer set search_path = ''
as $$
declare v_q text := replace(replace(replace(coalesce(btrim(p_search), ''), '\', '\\'), '%', '\%'), '_', '\_');
begin
  if not app_private.has_perm('billing') then raise exception 'permission_denied: billing' using errcode = '42501'; end if;
  if coalesce(p_method, '') not in ('', 'cash', 'online', 'both') then raise exception 'invalid_method'; end if;
  if coalesce(p_status, '') not in ('', 'active', 'voided') then raise exception 'invalid_status'; end if;
  if coalesce(p_online_type, '') not in ('', 'upi', 'google_pay', 'phonepe', 'paytm', 'bank_transfer', 'other') then raise exception 'invalid_method'; end if;
  return query
  select r.id, r.receipt_no, r.invoice_id, i.invoice_no, i.status, i.customer_name, i.customer_phone,
         r.cash_amount, r.online_amount, r.total_amount, r.online_type, r.utr,
         r.payment_date, r.paid_at, r.created_by_name, r.note, r.status, count(*) over ()
    from public.payment_records r join public.invoices i on i.id = r.invoice_id
   where (v_q = '' or r.receipt_no ilike '%' || v_q || '%' or i.invoice_no ilike '%' || v_q || '%' or i.customer_name ilike '%' || v_q || '%'
          or i.customer_phone ilike '%' || v_q || '%' or r.utr ilike '%' || v_q || '%' or r.note ilike '%' || v_q || '%')
     and (p_from is null or r.payment_date >= p_from)
     and (p_to is null or r.payment_date <= p_to)
     and (coalesce(p_method, '') = '' or (p_method = 'cash' and r.online_amount = 0) or (p_method = 'online' and r.cash_amount = 0)
          or (p_method = 'both' and r.cash_amount > 0 and r.online_amount > 0))
     and (coalesce(p_online_type, '') = '' or r.online_type = p_online_type)
     and (coalesce(p_status, '') = '' or r.status = p_status)
   order by r.paid_at desc, r.receipt_no desc
   limit least(greatest(coalesce(p_limit, 50), 1), 200) offset greatest(coalesce(p_offset, 0), 0);
end $$;

create or replace function public.get_payment_record(p_record_id uuid)
returns jsonb language plpgsql stable security definer set search_path = ''
as $$
declare r public.payment_records; i public.invoices; v_corr text; v_by text;
begin
  if not app_private.has_perm('billing') then raise exception 'permission_denied: billing' using errcode = '42501'; end if;
  select * into r from public.payment_records where id = p_record_id;
  if not found then raise exception 'payment_not_found'; end if;
  select * into i from public.invoices where id = r.invoice_id;
  select x.receipt_no into v_corr from public.payment_records x where x.id = r.corrects_record_id;
  select x.receipt_no into v_by from public.payment_records x where x.corrects_record_id = r.id limit 1;
  return jsonb_build_object(
    'record', to_jsonb(r) || jsonb_build_object('corrects_receipt_no', v_corr, 'replaced_by_receipt_no', v_by),
    'invoice', jsonb_build_object('id', i.id, 'invoice_no', i.invoice_no, 'customer_name', i.customer_name, 'customer_phone', i.customer_phone,
                                  'grand_total', i.grand_total, 'paid_amount', i.paid_amount, 'balance_amount', i.balance_amount,
                                  'status', i.status, 'payment_status', i.payment_status),
    'audit', coalesce((select jsonb_agg(to_jsonb(a) order by a.id) from public.invoice_audit a
                        where a.invoice_id = r.invoice_id and a.action in ('payment', 'payment_voided', 'payment_corrected')
                          and p_record_id::text in (a.changes ->> 'record_id', a.changes ->> 'old_record_id', a.changes ->> 'new_record_id')), '[]'::jsonb));
end $$;

-- ------------------------------------------------------------------ grants
revoke all on function public.list_invoices(text, date, date, uuid, text, integer, integer) from public, anon;
revoke all on function public.get_invoice(uuid) from public, anon;
revoke all on function public.payment_summary(date, date, text) from public, anon;
revoke all on function public.list_payments(text, date, date, text, text, text, integer, integer) from public, anon;
revoke all on function public.get_payment_record(uuid) from public, anon;
grant execute on function public.list_invoices(text, date, date, uuid, text, integer, integer) to authenticated;
grant execute on function public.get_invoice(uuid) to authenticated;
grant execute on function public.payment_summary(date, date, text) to authenticated;
grant execute on function public.list_payments(text, date, date, text, text, text, integer, integer) to authenticated;
grant execute on function public.get_payment_record(uuid) to authenticated;
