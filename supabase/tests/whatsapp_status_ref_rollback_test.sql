-- WhatsApp part 2 (migration 20261209_03): the owner's test message, and delivery statuses that find their message through OUR id
-- (biz_opaque_callback_data) when the Edge Function never stored Meta's id. Checked inside ONE transaction that always rolls back.
-- Run it in the Supabase SQL editor (after whatsapp_rollback_test.sql). It ends with an intentional error whose text is the
-- result: every line starts with OK or BAD.
do $t$
declare
  v_owner uuid; v_cat uuid; v_prod uuid; v_var uuid; v_bill uuid; v_cust uuid; v_inv uuid; v_msg uuid; v_test uuid;
  r jsonb; lg text := ''; s text; b boolean; n integer; v_req uuid := gen_random_uuid();
begin
  select id into v_owner from public.profiles where role = 'owner' limit 1;
  select id into v_cat from public.categories limit 1;
  insert into public.products(name, category_id, is_published) values ('ZZ wa ref test', v_cat, true) returning id into v_prod;
  insert into public.product_variants(product_id, label, mrp, selling_price, discount_percent) values (v_prod, '1 L', 100, 90, 0) returning id into v_var;
  perform set_config('request.jwt.claims', json_build_object('sub', v_owner, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  perform public.change_stock(v_var, 'in', 10, 'test', gen_random_uuid(), null, null, null);
  insert into public.customers(name, phone, village) values ('ZZ Farmer', '9000000000', 'Wathar') returning id into v_cust;
  perform public.create_staff('zz bill', 'password-123', 'ZZ Bill', '{"billing":true}'::jsonb);
  perform public.save_whatsapp_settings('{"business_phone":"+917774067302","phone_number_id":"123456789012345"}'::jsonb);
  perform set_config('role', 'postgres', true);
  select id into v_bill from public.profiles where full_name = 'ZZ Bill';
  perform public.whatsapp_record_connection('connected', 'test');

  ------------------------------------------------------------------ 1 owner's test message
  perform set_config('request.jwt.claims', json_build_object('sub', v_owner, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  begin perform public.whatsapp_begin_test('12345', v_req); lg := lg || 'BAD 1a bad number | ';
  exception when others then lg := lg || case when sqlerrm = 'invalid_whatsapp_number' then 'OK 1a bad number refused | ' else 'BAD 1a ' || sqlerrm || ' | ' end; end;
  r := public.whatsapp_begin_test('+91 98765 43210', v_req);
  v_test := (r ->> 'message_id')::uuid;
  lg := lg || case when not (r ->> 'duplicate')::boolean and r ->> 'to' = '+919876543210' and r ->> 'template_name' = 'hello_world' and r ->> 'phone_number_id' = '123456789012345'
        then 'OK 1b test message prepared | ' else 'BAD 1b ' || r::text || ' | ' end;
  r := public.whatsapp_begin_test('+919876543210', v_req);
  lg := lg || case when (r ->> 'duplicate')::boolean and (r ->> 'message_id')::uuid = v_test then 'OK 1c same request twice = one test message | ' else 'BAD 1c ' || r::text || ' | ' end;
  perform set_config('role', 'postgres', true);
  select (kind = 'test' and consent_basis = 'owner_test' and invoice_id is null and status = 'sending') into b from public.whatsapp_messages where id = v_test;
  lg := lg || case when b then 'OK 1d logged as a test, no invoice | ' else 'BAD 1d | ' end;
  r := public.whatsapp_mark_result(v_test, 'sent', 'wamid.TEST', null, null);
  lg := lg || case when r ->> 'status' = 'sent' then 'OK 1e result recorded like any other message | ' else 'BAD 1e ' || r::text || ' | ' end;
  perform set_config('request.jwt.claims', json_build_object('sub', v_bill, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  begin perform public.whatsapp_begin_test('+919876543210', gen_random_uuid()); lg := lg || 'BAD 1f staff sent a test | ';
  exception when others then lg := lg || case when sqlerrm like 'permission_denied%' then 'OK 1f staff cannot send tests | ' else 'BAD 1f ' || sqlerrm || ' | ' end; end;

  ------------------------------------------------------------------ 2 a status that arrives for a message whose Meta id we never stored
  perform set_config('role', 'postgres', true);
  perform set_config('request.jwt.claims', json_build_object('sub', v_owner, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  perform public.set_customer_whatsapp(v_cust, '+919876543210', true);
  r := public.create_invoice(gen_random_uuid(), v_cust, '', '', '', jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1)), '{"cash_amount":90}'::jsonb, '', null, null);
  v_inv := (r ->> 'invoice_id')::uuid;
  perform set_config('role', 'postgres', true);
  perform set_config('request.jwt.claims', json_build_object('sub', v_bill, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  r := public.whatsapp_begin_send(v_inv, '+919876543210', 'invoice', gen_random_uuid(), 'auto');
  v_msg := (r ->> 'message_id')::uuid;
  perform set_config('role', 'postgres', true);
  -- the function died after Meta accepted the message: the row still says "sending", no wa_message_id
  r := public.whatsapp_apply_status('wamid.R1', 'delivered', now(), null, null, 'not-a-uuid');
  lg := lg || case when not (r ->> 'matched')::boolean then 'OK 2a a garbage reference is harmless | ' else 'BAD 2a | ' end;
  r := public.whatsapp_apply_status('wamid.R1', 'delivered', now(), null, null, gen_random_uuid()::text);
  lg := lg || case when not (r ->> 'matched')::boolean then 'OK 2b an unknown reference matches nothing | ' else 'BAD 2b | ' end;
  r := public.whatsapp_apply_status('wamid.R1', 'delivered', now(), null, '{"x":1}'::jsonb, v_msg::text);
  select status into s from public.whatsapp_messages where id = v_msg;
  select (wa_message_id = 'wamid.R1') into b from public.whatsapp_messages where id = v_msg;
  lg := lg || case when s = 'delivered' and b then 'OK 2c status found its message through our own id, Meta id stored | ' else 'BAD 2c ' || coalesce(s, 'null') || ' | ' end;
  -- the (late) result of the send arrives afterwards: nothing goes backwards, no duplicate-id error
  r := public.whatsapp_mark_result(v_msg, 'sent', 'wamid.R1', null, null, 'x/y.pdf', 1000, 'Invoice.pdf');
  lg := lg || case when r ->> 'status' = 'delivered' then 'OK 2d the late "sent" does not undo "delivered" | ' else 'BAD 2d ' || r::text || ' | ' end;
  -- a reference cannot hijack a message that already has a Meta id
  r := public.whatsapp_apply_status('wamid.OTHER', 'read', now(), null, null, v_msg::text);
  select wa_message_id into s from public.whatsapp_messages where id = v_msg;
  lg := lg || case when s = 'wamid.R1' and not (r ->> 'matched')::boolean then 'OK 2e a message that has its Meta id is not re-pointed | ' else 'BAD 2e ' || coalesce(s, 'null') || ' | ' end;

  ------------------------------------------------------------------ 3 history shows invoice messages only
  perform set_config('request.jwt.claims', json_build_object('sub', v_bill, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  r := public.whatsapp_history(v_inv);
  lg := lg || case when jsonb_array_length(r) = 1 and r -> 0 ->> 'status' = 'delivered' and r -> 0 ->> 'kind' = 'invoice' then 'OK 3a history of the invoice | ' else 'BAD 3a ' || r::text || ' | ' end;

  perform set_config('role', 'postgres', true);
  raise exception E'RESULT\n%', replace(lg, ' | ', E'\n');
end $t$;
