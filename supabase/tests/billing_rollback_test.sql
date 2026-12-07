-- LEGACY (before migration 20261207_12): this test calls create_sale, which no role may call any more.
-- Use payments_rollback_test.sql, which covers the invoice-based billing rules.
-- Billing rules, checked inside ONE transaction that always rolls back (nothing is left in the database).
-- Run it in the Supabase SQL editor. It ends with an intentional error whose text is the result:
--   a  owner sale: total=180 dup=false stock=8
--   f  same key again: dup=true stock=8              (pressing save twice bills once)
--   b  staff cash ok; credit refused: permission_denied: credit; billing staff can list customers
--   c/d credit-permission staff: credit sale ok, balance=90; payment 40 -> balance=50; overpay refused
--   e  oversell refused: insufficient_unexpired_stock (stock unchanged)
--   h  stock-only staff: bill refused (permission_denied: billing), customers refused
--   g  owner cancels a bill: stock comes back
do $t$
declare
  v_owner uuid; v_cat uuid; v_prod uuid; v_var uuid; v_bill uuid; v_credit uuid; v_stockonly uuid; v_cust uuid; v_sale uuid;
  r jsonb; lg text := ''; q numeric; k uuid := gen_random_uuid(); bal numeric;
begin
  select id into v_owner from public.profiles where role = 'owner' limit 1;
  select id into v_cat from public.categories limit 1;
  insert into public.products(name, category_id, is_published) values ('ZZ rollback test', v_cat, true) returning id into v_prod;
  insert into public.product_variants(product_id, label, mrp, selling_price, discount_percent) values (v_prod, '1 L', 100, 90, 0) returning id into v_var;
  perform set_config('request.jwt.claims', json_build_object('sub', v_owner, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  perform public.change_stock(v_var, 'in', 10, 'test', gen_random_uuid(), null, null, null);
  insert into public.customers(name, phone, village) values ('ZZ Farmer', '9000000000', 'Wathar') returning id into v_cust;
  perform public.create_staff('zz bill', 'password-123', 'ZZ Bill', '{"billing":true}'::jsonb);
  perform public.create_staff('zz credit', 'password-123', 'ZZ Credit', '{"billing":true,"credit":true}'::jsonb);
  perform public.create_staff('zz stock', 'password-123', 'ZZ Stock', '{"stock":true}'::jsonb);
  perform set_config('role', 'postgres', true);
  select id into v_bill from public.profiles where full_name = 'ZZ Bill';
  select id into v_credit from public.profiles where full_name = 'ZZ Credit';
  select id into v_stockonly from public.profiles where full_name = 'ZZ Stock';

  perform set_config('request.jwt.claims', json_build_object('sub', v_owner, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  r := public.create_sale(k, null, jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 2)), '[{"method":"cash","amount":180}]'::jsonb, '', null);
  select quantity into q from public.inventory where variant_id = v_var;
  lg := lg || format('a owner sale: total=%s dup=%s stock=%s | ', r->>'total', r->>'duplicate', q);
  r := public.create_sale(k, null, jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 2)), '[{"method":"cash","amount":180}]'::jsonb, '', null);
  select quantity into q from public.inventory where variant_id = v_var;
  lg := lg || format('f same key again: dup=%s stock=%s | ', r->>'duplicate', q);
  v_sale := (r->>'sale_id')::uuid;

  perform set_config('role', 'postgres', true);
  perform set_config('request.jwt.claims', json_build_object('sub', v_bill, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  r := public.create_sale(gen_random_uuid(), null, jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1)), '[{"method":"upi","amount":90}]'::jsonb, '', null);
  lg := lg || format('b staff cash ok total=%s | ', r->>'total');
  begin
    perform public.create_sale(gen_random_uuid(), v_cust, jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1)), '[]'::jsonb, '', null);
    lg := lg || 'b BAD: credit allowed without permission | ';
  exception when others then lg := lg || 'b credit refused: ' || sqlerrm || ' | '; end;
  begin
    perform public.list_customers('');
    lg := lg || 'b billing staff can list customers | ';
  exception when others then lg := lg || 'b BAD list refused: ' || sqlerrm || ' | '; end;

  perform set_config('role', 'postgres', true);
  perform set_config('request.jwt.claims', json_build_object('sub', v_credit, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  r := public.create_sale(gen_random_uuid(), v_cust, jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1)), '[]'::jsonb, '', null);
  select balance into bal from public.list_customers('zz') where id = v_cust;
  lg := lg || format('c credit sale ok credit=%s balance=%s | ', r->>'credit', bal);
  r := public.record_customer_payment(v_cust, 40, 'cash', '', 'part', gen_random_uuid());
  select balance into bal from public.list_customers('Wathar') where id = v_cust;
  lg := lg || format('d payment 40 -> balance=%s | ', bal);
  begin
    perform public.record_customer_payment(v_cust, 500, 'cash', '', '', gen_random_uuid());
    lg := lg || 'd BAD: overpay allowed | ';
  exception when others then lg := lg || 'd overpay refused: ' || sqlerrm || ' | '; end;

  begin
    perform public.create_sale(gen_random_uuid(), null, jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 100)), '[{"method":"cash","amount":9000}]'::jsonb, '', null);
    lg := lg || 'e BAD: oversell allowed | ';
  exception when others then lg := lg || 'e oversell refused: ' || sqlerrm || ' | '; end;
  select quantity into q from public.inventory where variant_id = v_var;
  lg := lg || format('stock now=%s | ', q);

  perform set_config('role', 'postgres', true);
  perform set_config('request.jwt.claims', json_build_object('sub', v_stockonly, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  begin
    perform public.create_sale(gen_random_uuid(), null, jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1)), '[{"method":"cash","amount":90}]'::jsonb, '', null);
    lg := lg || 'h BAD: stock-only staff billed | ';
  exception when others then lg := lg || 'h bill refused: ' || sqlerrm || ' | '; end;
  begin
    perform * from public.list_customers('');
    lg := lg || 'h BAD: stock-only staff lists customers | ';
  exception when others then lg := lg || 'h customers refused: ' || sqlerrm || ' | '; end;

  perform set_config('role', 'postgres', true);
  perform set_config('request.jwt.claims', json_build_object('sub', v_owner, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  begin
    perform public.cancel_sale(v_sale, 'test cancel');
    select quantity into q from public.inventory where variant_id = v_var;
    lg := lg || format('g cancel ok stock=%s | ', q);
  exception when others then lg := lg || 'g cancel: ' || sqlerrm || ' | '; end;

  perform set_config('role', 'postgres', true);
  raise exception 'ROLLBACK_RESULT: %', lg;
end $t$;
