-- save_product_with_bill, checked inside ONE transaction that always rolls back (nothing is kept).
-- Run it in the Supabase SQL editor. It ends with an intentional error whose text is the result.
-- Expected: stock=50 cost=120 purchases=1 total=6000 status=confirmed suppliers=1 ledger=6000 moves=purchase:50
--           dup has "duplicate": true, bad-bill-error=bill_price_required
do $$
declare
  v_owner uuid; v_cat uuid; v_res jsonb; v_dup jsonb; v_pid uuid := gen_random_uuid(); v_rid uuid := gen_random_uuid();
  v_vid uuid; v_stock numeric; v_ledger numeric; v_cost numeric; v_pu int; v_sup int; v_moves text; v_total numeric; v_status text; v_err text;
  body jsonb;
begin
  select id into v_owner from public.profiles where role = 'owner' limit 1;
  select id into v_cat from public.categories order by sort_order limit 1;
  perform set_config('request.jwt.claims', json_build_object('sub', v_owner, 'role', 'authenticated')::text, true);
  perform set_config('request.jwt.claim.sub', v_owner::text, true);
  set local role authenticated;

  body := jsonb_build_object('product_id', v_pid, 'request_id', v_rid, 'name', 'ZZ rollback test', 'category_id', v_cat, 'pack_size', '1 L',
            'selling_price', '450', 'mrp', '500', 'quantity', '50', 'purchase_price', '120', 'unit', 'piece', 'images', '[]'::jsonb, 'publish', false,
            'supplier_name', 'ZZ Test Supplier', 'bill_no', 'ZZ-1', 'bill_date', '2026-12-01', 'gst_rate', '0', 'min_stock', '0');
  v_res := public.save_product_with_bill(body);
  v_dup := public.save_product_with_bill(body);

  -- a refusal must leave nothing behind: a bill without a price
  begin
    perform public.save_product_with_bill(body || jsonb_build_object('product_id', gen_random_uuid(), 'request_id', gen_random_uuid(), 'pack_size', '2 L', 'purchase_price', ''));
    v_err := 'NO ERROR (bad)';
  exception when others then v_err := sqlerrm;
  end;

  reset role;
  v_vid := (v_res ->> 'variant_id')::uuid;
  select quantity into v_stock from public.inventory where variant_id = v_vid;
  select purchase_price into v_cost from public.product_costs where variant_id = v_vid;
  select count(*), max(total), max(status) into v_pu, v_total, v_status from public.purchases where invoice_no = 'ZZ-1';
  select count(*) into v_sup from public.suppliers where name = 'ZZ Test Supplier';
  select coalesce(sum(amount), 0) into v_ledger from public.supplier_ledger l join public.suppliers s on s.id = l.supplier_id where s.name = 'ZZ Test Supplier';
  select string_agg(movement_type || ':' || quantity_change, ',') into v_moves from public.stock_movements where variant_id = v_vid;
  raise exception 'RESULT res=% | dup=% | stock=% | cost=% | purchases=% total=% status=% | suppliers=% | ledger=% | moves=% | bad-bill-error=%',
    v_res, v_dup, v_stock, v_cost, v_pu, v_total, v_status, v_sup, v_ledger, v_moves, v_err;
end $$;
