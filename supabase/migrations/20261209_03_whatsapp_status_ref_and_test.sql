-- WhatsApp, part 2:
--  * a delivery status from Meta can now be matched even when the Edge Function never managed to store Meta's message id:
--    every message we send carries our own message id as "biz_opaque_callback_data", which Meta hands back in the status;
--  * the owner's "Test message" (a Meta sample template sent to the owner's own number) is logged like every other attempt.

alter table public.whatsapp_messages drop constraint if exists whatsapp_messages_consent_basis_check;
alter table public.whatsapp_messages add constraint whatsapp_messages_consent_basis_check
  check (consent_basis in ('customer_consent', 'staff_confirmed', 'owner_test'));

drop function if exists public.whatsapp_apply_status(text, text, timestamptz, jsonb, jsonb);
create function public.whatsapp_apply_status(
  p_wa_message_id text, p_status text, p_occurred_at timestamptz default null, p_error jsonb default null,
  p_payload jsonb default null, p_message_ref text default null)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare v_id uuid; v_at timestamptz := coalesce(p_occurred_at, now());
begin
  if coalesce(p_wa_message_id, '') = '' then return jsonb_build_object('matched', false); end if;
  select id into v_id from public.whatsapp_messages where wa_message_id = p_wa_message_id;
  -- we never got Meta's id into our log (the function died after Meta accepted the message): Meta hands our own id back
  if v_id is null and p_message_ref ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' then
    update public.whatsapp_messages set wa_message_id = p_wa_message_id, updated_at = now()
     where id = p_message_ref::uuid and wa_message_id is null
    returning id into v_id;
  end if;
  insert into public.whatsapp_events (message_id, wa_message_id, event, occurred_at, error, payload)
  values (v_id, p_wa_message_id, left(coalesce(p_status, ''), 30), v_at, p_error, p_payload);
  if v_id is not null and p_status in ('sent', 'delivered', 'read', 'failed') then
    perform app_private.wa_apply(v_id, p_status, v_at, p_error);
  end if;
  delete from public.whatsapp_events where message_id is null and created_at < now() - interval '7 days';
  return jsonb_build_object('matched', v_id is not null);
end $$;

-- the owner's test message to their own number (called with the owner's token; the Edge Function then talks to Meta)
create or replace function public.whatsapp_begin_test(p_to text, p_request_id uuid)
returns jsonb language plpgsql security definer set search_path = ''
as $$
declare
  s public.whatsapp_settings%rowtype;
  v_to text := regexp_replace(coalesce(p_to, ''), '[^0-9+]', '', 'g');
  v_existing public.whatsapp_messages%rowtype;
  v_id uuid;
begin
  if not app_private.is_owner() then raise exception 'permission_denied: owner only' using errcode = '42501'; end if;
  if p_request_id is null then raise exception 'request_id_required'; end if;
  select * into v_existing from public.whatsapp_messages where request_id = p_request_id;
  if found then
    return jsonb_build_object('duplicate', true, 'message_id', v_existing.id, 'status', v_existing.status);
  end if;
  select * into s from public.whatsapp_settings where id = 1;
  if s.phone_number_id = '' then raise exception 'whatsapp_not_configured'; end if;
  if v_to !~ '^\+[1-9][0-9]{7,14}$' then raise exception 'invalid_whatsapp_number'; end if;
  insert into public.whatsapp_messages (request_id, kind, source, to_number, consent_basis, template_name, template_language, status,
                                        sent_by, sent_by_name)
  values (p_request_id, 'test', 'manual', v_to, 'owner_test', 'hello_world', 'en_US', 'sending',
          (select auth.uid()), app_private.actor_name())
  returning id into v_id;
  return jsonb_build_object('duplicate', false, 'message_id', v_id, 'to', v_to, 'phone_number_id', s.phone_number_id,
                            'api_version', s.api_version, 'template_name', 'hello_world', 'template_language', 'en_US');
end $$;

revoke all on function public.whatsapp_begin_test(text, uuid) from public, anon;
grant execute on function public.whatsapp_begin_test(text, uuid) to authenticated;
revoke all on function public.whatsapp_apply_status(text, text, timestamptz, jsonb, jsonb, text) from public, anon, authenticated;
grant execute on function public.whatsapp_apply_status(text, text, timestamptz, jsonb, jsonb, text) to service_role;
