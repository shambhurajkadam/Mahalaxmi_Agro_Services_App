-- Invoices and payments (cash / online / both), checked inside ONE transaction that always rolls back.
-- Run it in the Supabase SQL editor. It ends with an intentional error whose text is the result: every line starts with
-- OK or BAD, so a single BAD means something is wrong.
do $t$
declare
  v_owner uuid; v_cat uuid; v_prod uuid; v_var uuid; v_bill uuid; v_credit uuid; v_stock uuid; v_cust uuid; v_cust2 uuid;
  r jsonb; lg text := ''; n numeric; s text; k uuid;
  v_inv1 uuid; v_inv2 uuid; v_inv3 uuid; v_inv4 uuid; v_rec1 uuid; v_rec2 uuid; v_rec3 uuid; v_nos text[] := '{}'; v_no text;
  v_before numeric;
begin
  select id into v_owner from public.profiles where role = 'owner' limit 1;
  select id into v_cat from public.categories limit 1;
  insert into public.products(name, category_id, is_published) values ('ZZ pay test', v_cat, true) returning id into v_prod;
  insert into public.product_variants(product_id, label, mrp, selling_price, discount_percent) values (v_prod, '1 L', 100, 90, 0) returning id into v_var;
  perform set_config('request.jwt.claims', json_build_object('sub', v_owner, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  perform public.change_stock(v_var, 'in', 50, 'test', gen_random_uuid(), null, null, null);
  insert into public.customers(name, phone, village) values ('ZZ Farmer', '9000000000', 'Wathar') returning id into v_cust;
  insert into public.customers(name, phone, village) values ('ZZ Farmer Two', '9000000001', 'Wathar') returning id into v_cust2;
  perform public.create_staff('zz bill', 'password-123', 'ZZ Bill', '{"billing":true}'::jsonb);
  perform public.create_staff('zz credit', 'password-123', 'ZZ Credit', '{"billing":true,"credit":true}'::jsonb);
  perform public.create_staff('zz stock', 'password-123', 'ZZ Stock', '{"stock":true}'::jsonb);
  perform set_config('role', 'postgres', true);
  select id into v_bill from public.profiles where full_name = 'ZZ Bill';
  select id into v_credit from public.profiles where full_name = 'ZZ Credit';
  select id into v_stock from public.profiles where full_name = 'ZZ Stock';

  ------------------------------------------------------------------ owner
  perform set_config('request.jwt.claims', json_build_object('sub', v_owner, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);

  -- 1 both: cash + online on a walk-in bill of 2 x 90 = 180
  k := gen_random_uuid();
  r := public.create_invoice(k, null, 'ZZ Walk', '9876543210', 'Wathar', jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 2)),
        '{"cash_amount":100,"online_amount":80,"online_type":"phonepe","utr":"ut123456789"}'::jsonb, 'first', null, null);
  v_inv1 := (r->>'invoice_id')::uuid; v_nos := v_nos || (r->>'invoice_no');
  select count(*) into n from public.payment_records where invoice_id = v_inv1;
  select format('%s/%s/%s/%s', payment_status, payment_method, paid_amount, balance_amount) into s from public.invoices where id = v_inv1;
  lg := lg || case when r->>'invoice_no' ~ '^MAS-20[0-9]{2}-0001$' and s = 'paid/mixed/180.00/0.00' and n = 1 and (r->>'total')::numeric = 180
        then 'OK 1 both: ' else 'BAD 1 both: ' end || format('%s %s receipts=%s | ', r->>'invoice_no', s, n);
  select utr into s from public.payment_records where invoice_id = v_inv1;
  lg := lg || case when s = 'UT123456789' then 'OK 1b utr upper-cased | ' else 'BAD 1b utr ' || s || ' | ' end;
  -- same key again: no second invoice
  r := public.create_invoice(k, null, 'ZZ Walk', '9876543210', 'Wathar', jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 2)),
        '{"cash_amount":100,"online_amount":80,"online_type":"phonepe","utr":"UT123456789"}'::jsonb, '', null, null);
  select count(*) into n from public.invoices;
  lg := lg || case when (r->>'duplicate')::boolean and n = 1 then 'OK 2 same key twice = one invoice | ' else 'BAD 2 duplicate | ' end;

  -- 3 validation
  begin perform public.create_invoice(gen_random_uuid(), null, '', '', '', jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1)), '{"cash_amount":-5}'::jsonb, '', null, null);
    lg := lg || 'BAD 3a negative allowed | '; exception when others then lg := lg || case when sqlerrm = 'invalid_payment' then 'OK 3a negative refused | ' else 'BAD 3a ' || sqlerrm || ' | ' end; end;
  begin perform public.create_invoice(gen_random_uuid(), null, '', '', '', jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1)), '{"online_amount":90,"online_type":"upi"}'::jsonb, '', null, null);
    lg := lg || 'BAD 3b online without utr | '; exception when others then lg := lg || case when sqlerrm = 'utr_required' then 'OK 3b utr required | ' else 'BAD 3b ' || sqlerrm || ' | ' end; end;
  begin perform public.create_invoice(gen_random_uuid(), null, '', '', '', jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1)), '{"online_amount":90,"online_type":"upi","utr":"ab"}'::jsonb, '', null, null);
    lg := lg || 'BAD 3c short utr | '; exception when others then lg := lg || case when sqlerrm = 'invalid_utr' then 'OK 3c short utr refused | ' else 'BAD 3c ' || sqlerrm || ' | ' end; end;
  begin perform public.create_invoice(gen_random_uuid(), null, '', '', '', jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1)), '{"online_amount":90,"utr":"ABC123456"}'::jsonb, '', null, null);
    lg := lg || 'BAD 3d no type | '; exception when others then lg := lg || case when sqlerrm = 'online_type_required' then 'OK 3d type required | ' else 'BAD 3d ' || sqlerrm || ' | ' end; end;
  begin perform public.create_invoice(gen_random_uuid(), null, '', '', '', jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1)), '{"cash_amount":100}'::jsonb, '', null, null);
    lg := lg || 'BAD 3e overpay | '; exception when others then lg := lg || case when sqlerrm = 'overpayment' then 'OK 3e overpayment refused | ' else 'BAD 3e ' || sqlerrm || ' | ' end; end;
  begin perform public.create_invoice(gen_random_uuid(), null, '', '', '', jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1)), '{"online_amount":90,"online_type":"upi","utr":"UT123456789"}'::jsonb, '', null, null);
    lg := lg || 'BAD 3f duplicate utr | '; exception when others then lg := lg || case when sqlerrm = 'duplicate_utr' then 'OK 3f duplicate UTR refused | ' else 'BAD 3f ' || sqlerrm || ' | ' end; end;
  begin perform public.create_invoice(gen_random_uuid(), null, '', '', '', jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1)), '{"cash_amount":90,"payment_date":"2999-01-01"}'::jsonb, '', null, null);
    lg := lg || 'BAD 3g future date | '; exception when others then lg := lg || case when sqlerrm = 'invalid_payment_date' then 'OK 3g future date refused | ' else 'BAD 3g ' || sqlerrm || ' | ' end; end;
  begin perform public.create_invoice(gen_random_uuid(), null, '', '', '', jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1)), '{"cash_amount":"abc"}'::jsonb, '', null, null);
    lg := lg || 'BAD 3h text amount | '; exception when others then lg := lg || case when sqlerrm = 'invalid_payment' then 'OK 3h text amount refused | ' else 'BAD 3h ' || sqlerrm || ' | ' end; end;
  begin perform public.create_invoice(gen_random_uuid(), null, '', '', '', jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1)), '{"cash_amount":50}'::jsonb, '', null, null);
    lg := lg || 'BAD 3i walk-in on credit | '; exception when others then lg := lg || case when sqlerrm = 'customer_required_for_credit' then 'OK 3i walk-in cannot owe | ' else 'BAD 3i ' || sqlerrm || ' | ' end; end;

  -- 4 credit invoice for a customer: total 90, cash 30 now; later cash 20, then online 40 => paid, 3 receipts
  r := public.create_invoice(gen_random_uuid(), v_cust, '', '', '', jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1)), '{"cash_amount":30}'::jsonb, '', null, null);
  v_inv2 := (r->>'invoice_id')::uuid; v_nos := v_nos || (r->>'invoice_no');
  select format('%s/%s/%s', payment_status, paid_amount, balance_amount) into s from public.invoices where id = v_inv2;
  lg := lg || case when s = 'partial/30.00/60.00' then 'OK 4a partial | ' else 'BAD 4a ' || s || ' | ' end;
  r := public.record_invoice_payment(v_inv2, '{"cash_amount":20}'::jsonb, gen_random_uuid());
  select format('%s/%s/%s', payment_status, paid_amount, balance_amount) into s from public.invoices where id = v_inv2;
  lg := lg || case when s = 'partial/50.00/40.00' then 'OK 4b second payment | ' else 'BAD 4b ' || s || ' | ' end;
  k := gen_random_uuid();
  r := public.record_invoice_payment(v_inv2, '{"online_amount":40,"online_type":"google_pay","utr":"GPAY-998877"}'::jsonb, k);
  v_rec3 := (r->>'record_id')::uuid;
  r := public.record_invoice_payment(v_inv2, '{"online_amount":40,"online_type":"google_pay","utr":"GPAY-998877"}'::jsonb, k);
  select format('%s/%s/%s/%s', payment_status, payment_method, paid_amount, balance_amount) into s from public.invoices where id = v_inv2;
  select count(*) into n from public.payment_records where invoice_id = v_inv2;
  lg := lg || case when s = 'paid/mixed/90.00/0.00' and n = 3 and (r->>'duplicate')::boolean then 'OK 4c paid, 3 receipts, retry is not double | ' else 'BAD 4c ' || s || ' n=' || n || ' | ' end;
  begin perform public.record_invoice_payment(v_inv2, '{"cash_amount":1}'::jsonb, gen_random_uuid());
    lg := lg || 'BAD 4d pay a paid invoice | '; exception when others then lg := lg || case when sqlerrm = 'exceeds_balance' then 'OK 4d overpay later refused | ' else 'BAD 4d ' || sqlerrm || ' | ' end; end;
  select balance into n from public.list_customers('zz farmer') where id = v_cust;
  lg := lg || case when n = 0 then 'OK 4e customer ledger = 0 | ' else 'BAD 4e ledger ' || n || ' | ' end;

  -- 5 void a payment (owner): balance comes back, ledger follows, history kept
  select id into v_rec1 from public.payment_records where invoice_id = v_inv2 and cash_amount = 20;
  r := public.void_payment_record(v_rec1, 'entered twice by mistake');
  select format('%s/%s/%s', payment_status, paid_amount, balance_amount) into s from public.invoices where id = v_inv2;
  select balance into n from public.list_customers('zz farmer') where id = v_cust;
  lg := lg || case when s = 'partial/70.00/20.00' and n = 20 then 'OK 5a void restores balance + ledger | ' else 'BAD 5a ' || s || ' ledger=' || n || ' | ' end;
  begin perform public.void_payment_record(v_rec1, 'again');
    lg := lg || 'BAD 5b void twice | '; exception when others then lg := lg || case when sqlerrm = 'payment_voided' then 'OK 5b void twice refused | ' else 'BAD 5b ' || sqlerrm || ' | ' end; end;
  begin perform public.void_payment_record(v_rec3, 'x');
    lg := lg || 'BAD 5c reason | '; exception when others then lg := lg || case when sqlerrm = 'reason_required' then 'OK 5c reason needed | ' else 'BAD 5c ' || sqlerrm || ' | ' end; end;
  select count(*) into n from public.payment_records where invoice_id = v_inv2;
  lg := lg || case when n = 3 then 'OK 5d voided receipt still stored | ' else 'BAD 5d rows ' || n || ' | ' end;
  -- direct edits and deletes are blocked even for the owner
  begin update public.payment_records set cash_amount = 1 where id = v_rec3;
    lg := lg || 'BAD 5e edit | '; exception when others then lg := lg || 'OK 5e edit blocked | '; end;
  begin delete from public.payment_records where id = v_rec1;
    lg := lg || 'BAD 5f delete | '; exception when others then lg := lg || 'OK 5f delete blocked | '; end;
  begin update public.invoices set grand_total = 1 where id = v_inv2;
    lg := lg || 'BAD 5g amount edit | '; exception when others then lg := lg || 'OK 5g invoice amount frozen | '; end;
  begin delete from public.invoice_audit;
    lg := lg || 'BAD 5h audit delete | '; exception when others then lg := lg || 'OK 5h audit cannot be deleted | '; end;

  -- 6 correct a payment: online 40 becomes cash 20 (mistake in the amount), linked to the old receipt
  r := public.correct_payment_record(v_rec3, '{"cash_amount":20}'::jsonb, 'wrong amount typed');
  select format('%s/%s/%s', payment_status, paid_amount, balance_amount) into s from public.invoices where id = v_inv2;
  select count(*) into n from public.payment_records where corrects_record_id = v_rec3;
  lg := lg || case when s = 'partial/50.00/40.00' and n = 1 then 'OK 6 correct = void + linked new receipt | ' else 'BAD 6 ' || s || ' linked=' || n || ' | ' end;
  select count(*) into n from public.invoice_audit where invoice_id = v_inv2 and action in ('payment', 'payment_voided', 'payment_corrected');
  lg := lg || case when n >= 5 then 'OK 6b audit rows ' || n || ' | ' else 'BAD 6b audit ' || n || ' | ' end;
  r := public.get_payment_record(v_rec3);
  lg := lg || case when jsonb_array_length(r->'audit') >= 2 and r->'record'->>'status' = 'voided' then 'OK 6c payment audit trail | ' else 'BAD 6c ' || r::text || ' | ' end;
  -- the UTR of a voided receipt can be used again
  begin perform public.record_invoice_payment(v_inv2, '{"online_amount":40,"online_type":"google_pay","utr":"GPAY-998877"}'::jsonb, gen_random_uuid());
    lg := lg || 'OK 6d utr of a voided receipt can be reused | '; exception when others then lg := lg || 'BAD 6d ' || sqlerrm || ' | '; end;

  -- 7 oldest invoices first: customer two owes on two invoices (90 + 90), pays 100 cash + 50 online on the account
  r := public.create_invoice(gen_random_uuid(), v_cust2, '', '', '', jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1)), '{}'::jsonb, '', null, null);
  v_inv3 := (r->>'invoice_id')::uuid; v_nos := v_nos || (r->>'invoice_no');
  r := public.create_invoice(gen_random_uuid(), v_cust2, '', '', '', jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1)), '{}'::jsonb, '', null, null);
  v_inv4 := (r->>'invoice_id')::uuid; v_nos := v_nos || (r->>'invoice_no');
  r := public.receive_customer_payment(v_cust2, '{"cash_amount":100,"online_amount":50,"online_type":"paytm","utr":"PTM555000111"}'::jsonb, gen_random_uuid());
  select format('%s/%s | %s/%s', i3.payment_status, i3.balance_amount, i4.payment_status, i4.balance_amount) into s
    from public.invoices i3, public.invoices i4 where i3.id = v_inv3 and i4.id = v_inv4;
  select balance into n from public.list_customers('zz farmer two') where id = v_cust2;
  lg := lg || case when s = 'paid/0.00 | partial/30.00' and n = 30 then 'OK 7 account payment fills oldest invoice first | ' else 'BAD 7 ' || s || ' ledger=' || n || ' | ' end;
  begin perform public.receive_customer_payment(v_cust2, '{"cash_amount":31}'::jsonb, gen_random_uuid());
    lg := lg || 'BAD 7b more than owed | '; exception when others then lg := lg || case when sqlerrm = 'exceeds_outstanding' then 'OK 7b more than owed refused | ' else 'BAD 7b ' || sqlerrm || ' | ' end; end;
  -- the older Customers-screen call still works
  r := public.record_customer_payment(v_cust2, 10, 'cash', '', 'old screen', gen_random_uuid());
  select balance into n from public.list_customers('zz farmer two') where id = v_cust2;
  lg := lg || case when n = 20 then 'OK 7c old record_customer_payment still works | ' else 'BAD 7c ' || n || ' | ' end;

  -- 8 dashboard and history
  r := public.payment_summary(null, null, '');
  v_before := (r->'today'->>'total')::numeric;
  lg := lg || case when (r->'today'->>'cash')::numeric = 260 and (r->'today'->>'online')::numeric = 170 and (r->>'outstanding')::numeric = 20
        then 'OK 8a dashboard totals: ' else 'BAD 8a dashboard: ' end || (r->'today')::text || ' out=' || (r->>'outstanding') || ' | ';
  lg := lg || case when jsonb_array_length(r->'daily') = 30 and jsonb_array_length(r->'by_type') >= 3 then 'OK 8b chart series | ' else 'BAD 8b series | ' end;
  r := public.payment_summary(null, null, 'both');
  lg := lg || case when (r->'range'->>'count')::int = 2 then 'OK 8c filter both = the two mixed receipts | ' else 'BAD 8c ' || (r->'range')::text || ' | ' end;
  select count(*) into n from public.list_payments('UT123456789', null, null, '', '', '', 50, 0);
  lg := lg || case when n = 1 then 'OK 8d search by UTR | ' else 'BAD 8d ' || n || ' | ' end;
  select count(*) into n from public.list_payments('', null, null, '', 'paytm', '', 50, 0);
  lg := lg || case when n = 1 then 'OK 8e filter by payment type | ' else 'BAD 8e ' || n || ' | ' end;
  select count(*) into n from public.list_payments('', null, null, '', '', 'voided', 50, 0);
  lg := lg || case when n = 2 then 'OK 8f voided listed (' || n || ') | ' else 'BAD 8f ' || n || ' | ' end;

  -- 9 numbers are unique and in order
  r := public.create_invoice(gen_random_uuid(), null, '', '', '', jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1)), '{"cash_amount":90}'::jsonb, '', null, null);
  v_nos := v_nos || (r->>'invoice_no');
  select count(distinct x) into n from unnest(v_nos) x;
  lg := lg || case when n = array_length(v_nos, 1) and v_nos[1] ~ '0001$' and v_nos[array_length(v_nos, 1)] ~ '0005$' then 'OK 9 invoice numbers unique, gapless: ' || array_to_string(v_nos, ',') || ' | ' else 'BAD 9 ' || array_to_string(v_nos, ',') || ' | ' end;

  -- 10 cancel the paid walk-in invoice: no longer counted as collection, stock returns
  r := public.cancel_invoice(v_inv1, 'test cancel');
  r := public.payment_summary(null, null, '');
  lg := lg || case when v_before + 90 - (r->'today'->>'total')::numeric = 180 then 'OK 10 cancelled invoice leaves the collection totals | ' else 'BAD 10 ' || (r->'today')::text || ' before=' || v_before || ' | ' end;
  begin perform public.update_invoice_details(v_inv1, '{"notes":"x"}'::jsonb, 'late edit');
    lg := lg || 'BAD 10b edit cancelled | '; exception when others then lg := lg || case when sqlerrm = 'invoice_cancelled' then 'OK 10b cancelled invoice cannot be edited | ' else 'BAD 10b ' || sqlerrm || ' | ' end; end;
  r := public.update_invoice_details(v_inv2, '{"customer_phone":"9123456789","notes":"changed"}'::jsonb, 'phone was wrong');
  select count(*) into n from public.invoice_audit where invoice_id = v_inv2 and action = 'edited';
  lg := lg || case when n = 1 then 'OK 10c edit is audited | ' else 'BAD 10c ' || n || ' | ' end;

  ------------------------------------------------------------------ staff
  perform set_config('role', 'postgres', true);
  perform set_config('request.jwt.claims', json_build_object('sub', v_bill, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  r := public.create_invoice(gen_random_uuid(), null, '', '', '', jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1)), '{"online_amount":90,"online_type":"bank_transfer","utr":"NEFT0000001"}'::jsonb, '', null, null);
  lg := lg || 'OK 11a billing staff can bill | ';
  begin perform public.create_invoice(gen_random_uuid(), v_cust, '', '', '', jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1)), '{}'::jsonb, '', null, null);
    lg := lg || 'BAD 11b credit without permission | '; exception when others then lg := lg || case when sqlerrm like 'permission_denied: credit%' then 'OK 11b credit needs permission | ' else 'BAD 11b ' || sqlerrm || ' | ' end; end;
  begin perform public.create_invoice(gen_random_uuid(), null, '', '', '', jsonb_build_array(jsonb_build_object('variant_id', v_var, 'quantity', 1, 'discount_amount', 5)), '{"cash_amount":85}'::jsonb, '', null, null);
    lg := lg || 'BAD 11c discount without permission | '; exception when others then lg := lg || case when sqlerrm like 'permission_denied: discount%' then 'OK 11c discount needs permission | ' else 'BAD 11c ' || sqlerrm || ' | ' end; end;
  begin perform public.void_payment_record(v_rec3, 'staff tries'); lg := lg || 'BAD 11d staff void | ';
  exception when others then lg := lg || case when sqlerrm like 'permission_denied: owner only%' then 'OK 11d only owner voids | ' else 'BAD 11d ' || sqlerrm || ' | ' end; end;
  begin perform public.record_invoice_payment(v_inv4, '{"cash_amount":1}'::jsonb, gen_random_uuid()); lg := lg || 'BAD 11e staff collects without credit perm | ';
  exception when others then lg := lg || case when sqlerrm like 'permission_denied: credit%' then 'OK 11e collecting later needs credit permission | ' else 'BAD 11e ' || sqlerrm || ' | ' end; end;
  select count(*) into n from public.list_payments('', null, null, '', '', '', 50, 0);
  lg := lg || case when n > 0 then 'OK 11f billing staff sees payment history | ' else 'BAD 11f | ' end;

  perform set_config('role', 'postgres', true);
  perform set_config('request.jwt.claims', json_build_object('sub', v_credit, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  r := public.record_invoice_payment(v_inv4, '{"cash_amount":5}'::jsonb, gen_random_uuid());
  lg := lg || 'OK 12 credit staff collects | ';

  perform set_config('role', 'postgres', true);
  perform set_config('request.jwt.claims', json_build_object('sub', v_stock, 'role', 'authenticated')::text, true);
  perform set_config('role', 'authenticated', true);
  begin perform public.list_payments('', null, null, '', '', '', 50, 0); lg := lg || 'BAD 13a stock staff reads payments | ';
  exception when others then lg := lg || case when sqlerrm like 'permission_denied: billing%' then 'OK 13a stock-only staff refused history | ' else 'BAD 13a ' || sqlerrm || ' | ' end; end;
  begin perform public.payment_summary(null, null, ''); lg := lg || 'BAD 13b | ';
  exception when others then lg := lg || case when sqlerrm like 'permission_denied: billing%' then 'OK 13b dashboard refused | ' else 'BAD 13b ' || sqlerrm || ' | ' end; end;
  select count(*) into n from public.payment_records;
  lg := lg || case when n = 0 then 'OK 13c table rows hidden by RLS | ' else 'BAD 13c sees ' || n || ' | ' end;

  ------------------------------------------------------------------ farmers / not signed in
  perform set_config('role', 'postgres', true);
  perform set_config('request.jwt.claims', json_build_object('role', 'anon')::text, true);
  perform set_config('role', 'anon', true);
  begin perform public.list_payments('', null, null, '', '', '', 50, 0); lg := lg || 'BAD 14a anon list | ';
  exception when others then lg := lg || 'OK 14a anon cannot call list_payments | '; end;
  begin perform public.create_invoice(gen_random_uuid(), null, '', '', '', '[]'::jsonb, '{}'::jsonb, '', null, null); lg := lg || 'BAD 14b anon create | ';
  exception when others then lg := lg || 'OK 14b anon cannot create invoices | '; end;
  begin perform count(*) from public.invoices; lg := lg || 'BAD 14c anon reads invoices | ';
  exception when others then lg := lg || 'OK 14c anon cannot read invoices | '; end;
  begin perform count(*) from public.payment_records; lg := lg || 'BAD 14d anon reads payments | ';
  exception when others then lg := lg || 'OK 14d anon cannot read payments | '; end;

  perform set_config('role', 'postgres', true);
  raise exception E'RESULT\n%', replace(lg, ' | ', E'\n');
end $t$;
