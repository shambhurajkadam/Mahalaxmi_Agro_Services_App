-- The billing screen now issues every bill through create_invoice (numbered invoice, payment receipt, audit trail).
-- The older create_sale function made a sale with no invoice, no receipt and no history entry, so nobody should
-- be able to call it any more. cancel_sale stays (owner only) for the few sales made before invoices existed.
-- Apply this AFTER the new app version is live: the previous app version still billed through create_sale.
revoke execute on function public.create_sale(uuid, uuid, jsonb, jsonb, text, text) from public, anon, authenticated;
comment on function public.create_sale(uuid, uuid, jsonb, jsonb, text, text) is
  'Retired: bills are issued with create_invoice. Kept only so older rows and tests keep their meaning; no role may call it.';
