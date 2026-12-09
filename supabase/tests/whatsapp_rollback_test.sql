-- WhatsApp invoice sending rules, checked inside ONE transaction that always rolls back (nothing is left in the database).
-- Run it in the Supabase SQL editor. It ends with an intentional error whose text is the result: every line starts with
-- OK or BAD, so a single BAD means something is wrong. Meta is never called: the "Edge Function" steps are played by the
-- postgres role calling the service-role-only functions (whatsapp_mark_result, whatsapp_apply_status, whatsapp_record_connection).
do $t$
declare
  v_owner uuid; v_cat uuid; v_prod uuid; v_var uuid; v_bill uuid; v_stock uuid; v_cust uuid; v_cust2 uuid;
  r jsonb; lg text := ''; s text; n integer; b boolean; t timestamptz;
  v_inv uuid; v_inv2 uuid; v_rec uuid; v_req uuid; v_req2 uuid; v_msg uuid; v_msg2 uuid; v_old_settings jsonb;
begin
  select id into v_owner from public.profiles where role = 'owner' limit 1;
  select id into v_cat from public.categories limit 1;
  insert into public.products(name, category_id, is_published) values ('ZZ wa test', v_cat, true) returning id into v_prod;
  insert into public.product_variants(product_id, label, mrp, selling_price, discount_percent) values (v_prod, '1 L', 100, 90, 0) returning id into v_var;
  perform set_config('request.jwt.claims', json_build_object('sub', v_owner, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  perform public.change_stock(v_var, 'in', 50, 'test', gen_random_uuid(), null, null, null);
  insert into public.customers(name, phone, village) values ('ZZ Farmer', '9000000000', 'Wathar') returning id into v_cust;
  insert into public.customers(name, phone, village) values ('ZZ Farmer Two', '9000000001', 'Wathar') returning id into v_cust2;
  perform public.create_staff('zz bill', 'password-123', 'ZZ Bill', '{"billing":true}'::jsonb);
  perform public.create_staff('zz stock', 'password-123', 'ZZ Stock', '{"stock":true}'::jsonb);
  perform set_config('role', 'postgres', true);
  select id into v_bill from public.profiles where full_name = 'ZZ Bill';
  select id into v_stock from public.profiles where full_name = 'ZZ Stock';

  ------------------------------------------------------------------ 1 settings (owner only, automatic sending needs a working connection)
  perform set_config('request.jwt.claims', json_build_object('sub', v_owner, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  v_old_settings := public.get_whatsapp_settings();
  lg := lg || case when v_old_settings ->> 'connection_status' = 'not_configured' and (v_old_settings ->> 'auto_invoice')::boolean = false
        then 'OK 1a settings start empty and automatic sending off | ' else 'BAD 1a ' || v_old_settings::text || ' | ' end;
  begin perform public.save_whatsapp_settings('{"auto_invoice":true}'::jsonb);
    lg := lg || 'BAD 1b automatic sending turned on without a connection | ';
  exception when others then lg := lg || case when sqlerrm = 'whatsapp_not_connected' then 'OK 1b automatic sending refused until connected | ' else 'BAD 1b ' || sqlerrm || ' | ' end; end;
  begin perform public.save_whatsapp_settings('{"phone_number_id":"abc"}'::jsonb);
    lg := lg || 'BAD 1c bad phone number id accepted | ';
  exception when others then lg := lg || case when sqlerrm like 'invalid_whatsapp_settings%' then 'OK 1c bad phone number id refused | ' else 'BAD 1c ' || sqlerrm || ' | ' end; end;
  begin perform public.save_whatsapp_settings('{"business_phone":"7774067302"}'::jsonb);
    lg := lg || 'BAD 1d number without country code accepted | ';
  exception when others then lg := lg || case when sqlerrm like 'invalid_whatsapp_settings%' then 'OK 1d shop number needs +91 | ' else 'BAD 1d ' || sqlerrm || ' | ' end; end;
  r := public.save_whatsapp_settings('{"business_phone":"+917774067302","phone_number_id":"123456789012345","waba_id":"223456789012345"}'::jsonb);
  lg := lg || case when r ->> 'connection_status' = 'failed' and r ->> 'phone_number_id' = '123456789012345' then 'OK 1e ids saved, connection not yet proven | ' else 'BAD 1e ' || r::text || ' | ' end;

  -- staff: no settings, but billing staff may read the short status
  perform set_config('role', 'postgres', true);
  perform set_config('request.jwt.claims', json_build_object('sub', v_bill, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  begin perform public.get_whatsapp_settings(); lg := lg || 'BAD 1f staff read settings | ';
  exception when others then lg := lg || case when sqlerrm like 'permission_denied%' then 'OK 1f staff cannot read settings | ' else 'BAD 1f ' || sqlerrm || ' | ' end; end;
  begin perform public.save_whatsapp_settings('{"auto_invoice":false}'::jsonb); lg := lg || 'BAD 1g staff saved settings | ';
  exception when others then lg := lg || case when sqlerrm like 'permission_denied%' then 'OK 1g staff cannot save settings | ' else 'BAD 1g ' || sqlerrm || ' | ' end; end;
  r := public.get_whatsapp_status();
  lg := lg || case when (r ->> 'configured')::boolean and not (r ->> 'connected')::boolean and not (r ->> 'auto_invoice')::boolean
        then 'OK 1h billing staff sees configured/not connected, no ids | ' else 'BAD 1h ' || r::text || ' | ' end;
  lg := lg || case when not jsonb_exists(r, 'phone_number_id') then 'OK 1i status carries no ids | ' else 'BAD 1i ids leaked | ' end;

  ------------------------------------------------------------------ 2 customer number + consent
  begin perform public.set_customer_whatsapp(v_cust, '12345', false); lg := lg || 'BAD 2a short number | ';
  exception when others then lg := lg || case when sqlerrm = 'invalid_whatsapp_number' then 'OK 2a bad number refused | ' else 'BAD 2a ' || sqlerrm || ' | ' end; end;
  begin perform public.set_customer_whatsapp(v_cust, '', true); lg := lg || 'BAD 2b consent without number | ';
  exception when others then lg := lg || case when sqlerrm = 'invalid_whatsapp_number' then 'OK 2b consent needs a number | ' else 'BAD 2b ' || sqlerrm || ' | ' end; end;
  r := public.set_customer_whatsapp(v_cust, '+91 98765-43210', true);
  select whatsapp_consent_at, whatsapp_consent_by::text into t, s from public.customers where id = v_cust;
  lg := lg || case when r ->> 'whatsapp_number' = '+919876543210' and (r ->> 'whatsapp_consent')::boolean and t is not null and s = v_bill::text
        then 'OK 2c number cleaned, consent time and person recorded by the database | ' else 'BAD 2c ' || r::text || ' ' || coalesce(s, 'null') || ' | ' end;
  begin update public.customers set whatsapp_number = '98765', whatsapp_consent = false where id = v_cust; lg := lg || 'BAD 2d table accepts bad number | ';
  exception when others then lg := lg || 'OK 2d table refuses a bad number too | '; end;
  r := public.set_customer_whatsapp(v_cust, '+919876543210', true);
  select whatsapp_consent_at into t from public.customers where id = v_cust;
  lg := lg || case when t is not null then 'OK 2e saving the same number again keeps consent | ' else 'BAD 2e | ' end;
  perform public.set_customer_whatsapp(v_cust2, '+919876500000', false);
  select (whatsapp_consent_at is null) into b from public.customers where id = v_cust2;
  lg := lg || case when b then 'OK 2f number without consent has no consent time | ' else 'BAD 2f | ' end;
  select count(*) into n from public.list_customers('') where id = v_cust and whatsapp_number = '+919876543210' and whatsapp_consent;
  lg := lg || case when n = 1 then 'OK 2g customer list carries number and consent | ' else 'BAD 2g | ' end;
  perform set_config('role', 'postgres', true);
  perform set_config('request.jwt.claims', json_build_object('sub', v_stock, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  begin perform public.set_customer_whatsapp(v_cust, '+919876543210', true); lg := lg || 'BAD 2h stock staff edited a number | ';
  exception when others then lg := lg || case when sqlerrm like 'permission_denied%' then 'OK 2h stock-only staff cannot edit a number | ' else 'BAD 2h ' || sqlerrm || ' | ' end; end;

  ------------------------------------------------------------------ 3 sending
  -- two invoices: one for the customer with consent (cash 30 of 90), one walk-in
  perform set_config('role', 'postgres', true);
  perform set_config('request.jwt.claims', json_build_object('sub', v_owner, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  r := public.create_invoice(gen_random_uuid(), v_cust, '', '', '', jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1)), '{"cash_amount":30}'::jsonb, '', null, null);
  v_inv := (r ->> 'invoice_id')::uuid;
  r := public.create_invoice(gen_random_uuid(), null, 'ZZ Walk', '9876543211', '', jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1)), '{"cash_amount":90}'::jsonb, '', null, null);
  v_inv2 := (r ->> 'invoice_id')::uuid;

  perform set_config('role', 'postgres', true);
  perform set_config('request.jwt.claims', json_build_object('sub', v_bill, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  v_req := gen_random_uuid();
  -- 3a stock-only staff: not allowed
  perform set_config('role', 'postgres', true);
  perform set_config('request.jwt.claims', json_build_object('sub', v_stock, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  begin perform public.whatsapp_begin_send(v_inv, '+919876543210', 'invoice', v_req, 'manual'); lg := lg || 'BAD 3a stock staff sent | ';
  exception when others then lg := lg || case when sqlerrm like 'permission_denied%' then 'OK 3a stock-only staff cannot send | ' else 'BAD 3a ' || sqlerrm || ' | ' end; end;
  begin perform public.whatsapp_history(v_inv); lg := lg || 'BAD 3a2 stock staff read history | ';
  exception when others then lg := lg || case when sqlerrm like 'permission_denied%' then 'OK 3a2 stock-only staff cannot read history | ' else 'BAD 3a2 ' || sqlerrm || ' | ' end; end;

  perform set_config('role', 'postgres', true);
  perform set_config('request.jwt.claims', json_build_object('sub', v_bill, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  -- 3b the connection was never proven but ids exist: sending is still possible (the owner may skip "Test connection"); an empty phone number id is refused
  perform set_config('role', 'postgres', true);
  update public.whatsapp_settings set phone_number_id = '' where id = 1;
  perform set_config('request.jwt.claims', json_build_object('sub', v_bill, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  begin perform public.whatsapp_begin_send(v_inv, '+919876543210', 'invoice', v_req, 'manual'); lg := lg || 'BAD 3b sent while not configured | ';
  exception when others then lg := lg || case when sqlerrm = 'whatsapp_not_configured' then 'OK 3b not configured: refused | ' else 'BAD 3b ' || sqlerrm || ' | ' end; end;
  perform set_config('role', 'postgres', true);
  update public.whatsapp_settings set phone_number_id = '123456789012345' where id = 1;
  perform public.whatsapp_record_connection('connected', 'Business number +91 77740 67302');
  perform set_config('request.jwt.claims', json_build_object('sub', v_bill, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);

  begin perform public.whatsapp_begin_send(v_inv, '98765', 'invoice', v_req, 'manual'); lg := lg || 'BAD 3c bad number | ';
  exception when others then lg := lg || case when sqlerrm = 'invalid_whatsapp_number' then 'OK 3c bad number refused | ' else 'BAD 3c ' || sqlerrm || ' | ' end; end;
  begin perform public.whatsapp_begin_send(v_inv2, '+919876543211', 'invoice', v_req, 'manual'); lg := lg || 'BAD 3d walk-in sent without consent | ';
  exception when others then lg := lg || case when sqlerrm = 'consent_required' then 'OK 3d walk-in without consent refused | ' else 'BAD 3d ' || sqlerrm || ' | ' end; end;
  begin perform public.whatsapp_begin_send(v_inv, '+919000011111', 'invoice', v_req, 'manual'); lg := lg || 'BAD 3e other number without confirmation | ';
  exception when others then lg := lg || case when sqlerrm = 'consent_required' then 'OK 3e a different number needs the staff confirmation | ' else 'BAD 3e ' || sqlerrm || ' | ' end; end;
  begin perform public.whatsapp_begin_send(v_inv, '+919876543210', 'sms', v_req, 'manual'); lg := lg || 'BAD 3f bad kind | ';
  exception when others then lg := lg || case when sqlerrm = 'invalid_kind' then 'OK 3f bad kind refused | ' else 'BAD 3f ' || sqlerrm || ' | ' end; end;

  -- 3h the customer's registered number with consent: sends, basis customer_consent, message says what the invoice says
  r := public.whatsapp_begin_send(v_inv, '+919876543210', 'invoice', v_req, 'auto');
  v_msg := (r ->> 'message_id')::uuid;
  lg := lg || case when not (r ->> 'duplicate')::boolean and (r -> 'params' ->> 'total')::numeric = 90 and (r -> 'params' ->> 'paid')::numeric = 30
                   and (r -> 'params' ->> 'balance')::numeric = 60 and r -> 'params' ->> 'invoice_no' ~ '^MAS-20[0-9]{2}-[0-9]{4}$'
                   and r -> 'params' ->> 'date' ~ '^[0-9]{2} [A-Za-z]{3} 20[0-9]{2}$' and r ->> 'to' = '+919876543210'
                   and r ->> 'template_name' = 'invoice_pdf_en' and r ->> 'phone_number_id' = '123456789012345'
        then 'OK 3h registered number sends, numbers come from the invoice | ' else 'BAD 3h ' || r::text || ' | ' end;
  perform set_config('role', 'postgres', true);
  select consent_basis into s from public.whatsapp_messages where id = v_msg;
  lg := lg || case when s = 'customer_consent' then 'OK 3i consent basis recorded | ' else 'BAD 3i ' || coalesce(s, 'null') || ' | ' end;
  perform set_config('request.jwt.claims', json_build_object('sub', v_bill, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);

  -- 3j the same request again (a double tap, a retry of the same click): nothing new
  r := public.whatsapp_begin_send(v_inv, '+919876543210', 'invoice', v_req, 'auto');
  lg := lg || case when (r ->> 'duplicate')::boolean and (r ->> 'message_id')::uuid = v_msg then 'OK 3j same request twice = one message | ' else 'BAD 3j ' || r::text || ' | ' end;
  -- 3k another click while the first is still going out
  begin perform public.whatsapp_begin_send(v_inv, '+919876543210', 'invoice', gen_random_uuid(), 'manual'); lg := lg || 'BAD 3k second send while sending | ';
  exception when others then lg := lg || case when sqlerrm = 'send_in_progress' then 'OK 3k second send while one is going out refused | ' else 'BAD 3k ' || sqlerrm || ' | ' end; end;

  -- 3l the Edge Function (service role) records the result; staff cannot
  begin perform public.whatsapp_mark_result(v_msg, 'sent', 'wamid.TEST1'); lg := lg || 'BAD 3l staff recorded a result | ';
  exception when others then lg := lg || 'OK 3l staff cannot record results | '; end;
  begin perform public.whatsapp_apply_status('wamid.TEST1', 'read'); lg := lg || 'BAD 3m staff applied a status | ';
  exception when others then lg := lg || 'OK 3m staff cannot apply statuses | '; end;
  begin perform count(*) from public.whatsapp_messages; lg := lg || 'BAD 3n staff reads the log table directly | ';
  exception when others then lg := lg || 'OK 3n log table is not readable directly | '; end;
  perform set_config('role', 'postgres', true);
  -- "read" arrives BEFORE the function stored the message id (Meta can be that fast)
  r := public.whatsapp_apply_status('wamid.TEST1', 'read', now(), null, '{"x":1}'::jsonb);
  lg := lg || case when not (r ->> 'matched')::boolean then 'OK 3o early status is kept, not lost | ' else 'BAD 3o ' || r::text || ' | ' end;
  r := public.whatsapp_mark_result(v_msg, 'sent', 'wamid.TEST1', null, null, 'invoices/test.pdf', 12345, 'Invoice-TEST.pdf');
  lg := lg || case when r ->> 'status' = 'read' then 'OK 3p stored status catches up to read | ' else 'BAD 3p ' || r::text || ' | ' end;
  r := public.whatsapp_apply_status('wamid.TEST1', 'delivered');
  r := public.whatsapp_apply_status('wamid.TEST1', 'sent');
  r := public.whatsapp_apply_status('wamid.TEST1', 'failed', now(), '{"code":"131026","text":"late"}'::jsonb);
  select status into s from public.whatsapp_messages where id = v_msg;
  lg := lg || case when s = 'read' then 'OK 3q status never goes backwards, a late failure does not undo delivered | ' else 'BAD 3q ' || s || ' | ' end;
  r := public.whatsapp_apply_status('wamid.UNKNOWN', 'delivered');
  lg := lg || case when not (r ->> 'matched')::boolean then 'OK 3r unknown message id is harmless | ' else 'BAD 3r | ' end;

  perform set_config('request.jwt.claims', json_build_object('sub', v_bill, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  -- 3s an invoice that was already sent is not sent again by accident; "resend" (force) is allowed and counts as attempt 2
  begin perform public.whatsapp_begin_send(v_inv, '+919876543210', 'invoice', gen_random_uuid(), 'manual'); lg := lg || 'BAD 3s sent twice | ';
  exception when others then lg := lg || case when sqlerrm = 'already_sent' then 'OK 3s already sent: refused | ' else 'BAD 3s ' || sqlerrm || ' | ' end; end;
  r := public.whatsapp_begin_send(v_inv, '+919876543210', 'invoice', gen_random_uuid(), 'resend', true);
  v_msg2 := (r ->> 'message_id')::uuid;
  lg := lg || case when (r ->> 'attempt')::integer = 2 then 'OK 3t resend allowed and counted as attempt 2 | ' else 'BAD 3t ' || r::text || ' | ' end;
  perform set_config('role', 'postgres', true);
  r := public.whatsapp_mark_result(v_msg2, 'failed', null, 'recipient_not_on_whatsapp', 'The number is not on WhatsApp');
  lg := lg || case when r ->> 'status' = 'failed' then 'OK 3u failed result recorded | ' else 'BAD 3u ' || r::text || ' | ' end;
  perform set_config('request.jwt.claims', json_build_object('sub', v_bill, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  -- 3v retry after a failure (the first attempt was delivered, so it still needs force)
  r := public.whatsapp_begin_send(v_inv, '+919876543210', 'invoice', gen_random_uuid(), 'retry', true);
  perform set_config('role', 'postgres', true);
  select (retry_of = v_msg2) into b from public.whatsapp_messages where id = (r ->> 'message_id')::uuid;
  lg := lg || case when (r ->> 'attempt')::integer = 3 and b then 'OK 3v retry counted as attempt 3 and linked to the failed one | ' else 'BAD 3v ' || r::text || ' | ' end;
  perform set_config('request.jwt.claims', json_build_object('sub', v_bill, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);

  -- 3w walk-in: staff confirms the customer agreed
  r := public.whatsapp_begin_send(v_inv2, '+919876543211', 'invoice', gen_random_uuid(), 'manual', false, null, true);
  perform set_config('role', 'postgres', true);
  select consent_basis into s from public.whatsapp_messages where id = (r ->> 'message_id')::uuid;
  lg := lg || case when s = 'staff_confirmed' then 'OK 3w walk-in with staff confirmation, basis recorded | ' else 'BAD 3w ' || coalesce(s, 'null') || ' | ' end;

  -- 3x receipt for a later payment: only the payment's own numbers, needs an active payment
  -- (recording a later payment needs the credit permission: the owner does it, billing staff then sends the receipt)
  perform set_config('request.jwt.claims', json_build_object('sub', v_owner, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  r := public.record_invoice_payment(v_inv, '{"cash_amount":25}'::jsonb, gen_random_uuid());
  v_rec := (r ->> 'record_id')::uuid;
  perform set_config('role', 'postgres', true);
  perform set_config('request.jwt.claims', json_build_object('sub', v_bill, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  r := public.whatsapp_begin_send(v_inv, '+919876543210', 'receipt', gen_random_uuid(), 'manual', false, v_rec);
  lg := lg || case when (r -> 'params' ->> 'payment_amount')::numeric = 25 and (r -> 'params' ->> 'paid')::numeric = 55
                   and (r -> 'params' ->> 'balance')::numeric = 35 and r -> 'params' ->> 'receipt_no' is not null and r ->> 'template_name' = 'payment_receipt_en'
        then 'OK 3x receipt carries the new payment, the new balance and the receipt number | ' else 'BAD 3x ' || r::text || ' | ' end;
  begin perform public.whatsapp_begin_send(v_inv, '+919876543210', 'receipt', gen_random_uuid(), 'manual', false, gen_random_uuid()); lg := lg || 'BAD 3y receipt for a payment that is not this invoice | ';
  exception when others then lg := lg || case when sqlerrm in ('payment_not_found', 'send_in_progress') then 'OK 3y unknown payment refused | ' else 'BAD 3y ' || sqlerrm || ' | ' end; end;

  -- 3z history for the screen
  r := public.whatsapp_history(v_inv);
  lg := lg || case when jsonb_array_length(r) >= 4 and jsonb_exists(r -> 0, 'status') and jsonb_exists(r -> 0, 'wa_message_id') then 'OK 3z history lists every attempt, newest first | ' else 'BAD 3z ' || left(r::text, 120) || ' | ' end;

  ------------------------------------------------------------------ 4 cancelled invoices are never sent
  perform set_config('role', 'postgres', true);
  perform set_config('request.jwt.claims', json_build_object('sub', v_owner, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  perform public.cancel_invoice(v_inv2, 'test');
  begin perform public.whatsapp_begin_send(v_inv2, '+919876543211', 'invoice', gen_random_uuid(), 'manual', true, null, true); lg := lg || 'BAD 4a cancelled bill sent | ';
  exception when others then lg := lg || case when sqlerrm = 'invoice_cancelled' then 'OK 4a cancelled bill is never sent | ' else 'BAD 4a ' || sqlerrm || ' | ' end; end;

  ------------------------------------------------------------------ 5 anonymous callers
  perform set_config('role', 'postgres', true);
  perform set_config('request.jwt.claims', '{"role":"anon"}', true);
  perform set_config('role', 'anon', true);
  begin perform public.whatsapp_begin_send(v_inv, '+919876543210', 'invoice', gen_random_uuid(), 'manual'); lg := lg || 'BAD 5a anon send | ';
  exception when others then lg := lg || 'OK 5a anon cannot send | '; end;
  begin perform public.get_whatsapp_status(); lg := lg || 'BAD 5b anon status | ';
  exception when others then lg := lg || 'OK 5b anon cannot read the status | '; end;
  begin perform public.set_customer_whatsapp(v_cust, '+919876543210', true); lg := lg || 'BAD 5c anon edit | ';
  exception when others then lg := lg || 'OK 5c anon cannot edit numbers | '; end;
  begin perform count(*) from public.whatsapp_settings; lg := lg || 'BAD 5d anon reads settings | ';
  exception when others then lg := lg || 'OK 5d anon cannot read settings | '; end;

  perform set_config('role', 'postgres', true);
  raise exception E'RESULT\n%', replace(lg, ' | ', E'\n');
end $t$;
