-- Add a product together with the supplier's purchase bill that brought its stock (Product form -> "Purchase bill").
-- One transaction: product + pack (save_product, without stock) -> supplier (found by name, or created)
-- -> a purchase bill -> confirm_purchase (adds the stock and batch, sets the purchase price, books the supplier's account).
-- Needs both the products and the purchases permission. The same request_id sent twice brings the stock in once.
create or replace function public.save_product_with_bill(p jsonb)
returns jsonb
language plpgsql
security definer
set search_path to ''
as $function$
declare
  v_today date := (now() at time zone 'Asia/Kolkata')::date;
  v_supplier text; v_sid uuid; v_bill text; v_date date;
  v_qty numeric; v_cost numeric; v_batch text; v_mfg date; v_exp date;
  v_req uuid; v_note text; v_res jsonb; v_vid uuid; v_pu uuid; v_conf jsonb; v_dup uuid;
begin
  if not app_private.has_perm('products') then
    raise exception 'permission_denied: products' using errcode = '42501';
  end if;
  if not app_private.has_perm('purchases') then
    raise exception 'permission_denied: purchases' using errcode = '42501';
  end if;
  if p is null or jsonb_typeof(p) <> 'object' then raise exception 'invalid_input'; end if;

  v_supplier := btrim(coalesce(p ->> 'supplier_name', ''));
  if char_length(v_supplier) not between 1 and 120 then raise exception 'supplier_required'; end if;
  v_bill := nullif(btrim(coalesce(p ->> 'bill_no', '')), '');
  if v_bill is not null and char_length(v_bill) > 60 then raise exception 'invalid_bill_no'; end if;
  v_date := coalesce(nullif(p ->> 'bill_date', '')::date, v_today);
  if v_date > v_today then raise exception 'bill_date_in_future'; end if;
  v_qty := nullif(p ->> 'quantity', '')::numeric;
  if v_qty is null or v_qty <= 0 or v_qty > 999999999 then raise exception 'bill_quantity_required'; end if;
  v_cost := nullif(p ->> 'purchase_price', '')::numeric;
  if v_cost is null or v_cost <= 0 or v_cost > 99999999 then raise exception 'bill_price_required'; end if;
  v_batch := nullif(btrim(p ->> 'batch_no'), '');
  v_mfg := nullif(p ->> 'mfg_date', '')::date;
  v_exp := nullif(p ->> 'expiry_date', '')::date;
  if v_mfg is not null and v_exp is not null and v_mfg > v_exp then raise exception 'mfg_after_expiry'; end if;
  if v_mfg is not null and v_batch is null and v_exp is null then
    v_batch := 'MFG-' || to_char(v_mfg, 'YYMMDD');
  end if;

  -- the same save sent twice (a slow phone pressing again) must not bring the stock in twice
  v_req := nullif(p ->> 'request_id', '')::uuid;
  v_note := case when v_req is null then '' else 'product-form:' || v_req::text end;
  if v_req is not null then
    select id into v_dup from public.purchases where note = v_note limit 1;
    if found then
      return jsonb_build_object('duplicate', true, 'purchase_id', v_dup, 'removed_paths', '[]'::jsonb);
    end if;
  end if;

  -- the product itself; its stock comes in through the bill below, not through the opening-stock path
  v_res := public.save_product(
    p - 'quantity' - 'adjust_stock' - 'stock_note' - 'batch_no' - 'mfg_date' - 'expiry_date'
      - 'supplier_name' - 'bill_no' - 'bill_date');
  v_vid := (v_res ->> 'variant_id')::uuid;

  select id into v_sid from public.suppliers
   where is_active and lower(btrim(name)) = lower(v_supplier) order by created_at limit 1;
  if v_sid is null then
    insert into public.suppliers (name) values (v_supplier) returning id into v_sid;
  end if;

  insert into public.purchases (supplier_id, kind, invoice_no, purchase_date, status, note, created_by)
  values (v_sid, 'purchase', v_bill, v_date, 'draft', v_note, (select auth.uid()))
  returning id into v_pu;
  insert into public.purchase_items (purchase_id, variant_id, quantity, unit_cost, gst_rate, batch_no, mfg_date, expiry_date)
  values (v_pu, v_vid, v_qty, v_cost, 0, v_batch, v_mfg, v_exp);

  v_conf := public.confirm_purchase(v_pu);
  return v_res || jsonb_build_object('purchase_id', v_pu, 'supplier_id', v_sid, 'bill_total', v_conf -> 'total');
end
$function$;

revoke all on function public.save_product_with_bill(jsonb) from public, anon;
grant execute on function public.save_product_with_bill(jsonb) to authenticated;
