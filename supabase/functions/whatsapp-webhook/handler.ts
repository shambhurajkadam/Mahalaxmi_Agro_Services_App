// whatsapp-webhook: Meta calls this address to (1) verify it once, then (2) report what happened to every message
// (sent -> delivered -> read, or failed). Nothing here trusts the caller: a call counts only when its signature
// matches the Meta App Secret. Customer replies that arrive here are ignored and never stored.
//
// Meta -> "WhatsApp" -> "Configuration": Callback URL  https://<project>.supabase.co/functions/v1/whatsapp-webhook
//                                       Verify token  the same text as the secret WHATSAPP_VERIFY_TOKEN; subscribe to "messages".
// Secrets: WHATSAPP_VERIFY_TOKEN, WHATSAPP_APP_SECRET.   Dashboard setting: "Verify JWT" OFF (Meta cannot send one).
import { Fail, cors, extractStatuses, rpc, timingSafeEqual, verifySignature } from '../_shared/whatsapp.ts'
import type { Deps } from '../_shared/whatsapp.ts'

const text = (status: number, body: string) => new Response(body, { status, headers: { ...cors, 'Content-Type': 'text/plain' } })
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { ...cors, 'Content-Type': 'application/json' } })

export async function handle(req: Request, deps: Deps): Promise<Response> {
  if (req.method === 'OPTIONS') return new Response('ok', { headers: cors })

  // One-time handshake when the owner saves the webhook in Meta's dashboard.
  if (req.method === 'GET') {
    const q = new URL(req.url).searchParams
    const expected = deps.env('WHATSAPP_VERIFY_TOKEN')
    if (!expected) return text(500, 'WHATSAPP_VERIFY_TOKEN is not set')
    const given = q.get('hub.verify_token') ?? ''
    if (q.get('hub.mode') === 'subscribe' && timingSafeEqual(given, expected)) return text(200, q.get('hub.challenge') ?? '')
    return text(403, 'forbidden')
  }

  if (req.method !== 'POST') return text(405, 'method not allowed')
  try {
    const secret = deps.env('WHATSAPP_APP_SECRET')
    if (!secret) return json(500, { ok: false, error: 'WHATSAPP_APP_SECRET is not set' })   // never accept unsigned calls
    const raw = await req.text()
    if (raw.length > 1_000_000) return json(413, { ok: false, error: 'too_large' })
    if (!(await verifySignature(raw, req.headers.get('x-hub-signature-256'), secret))) return json(401, { ok: false, error: 'bad_signature' })

    let body: unknown
    try { body = JSON.parse(raw) } catch { return json(400, { ok: false, error: 'bad_json' }) }

    let matched = 0
    const events = extractStatuses(body)
    for (const e of events) {
      const result = await rpc(deps, 'whatsapp_apply_status', {
        p_wa_message_id: e.waId, p_status: e.status, p_occurred_at: e.at, p_error: e.error, p_payload: e.payload, p_message_ref: e.ref,
      }, { service: true })
      if (result?.matched) matched++
    }
    return json(200, { ok: true, statuses: events.length, matched })
  } catch (error) {
    // A 5xx makes Meta deliver the same webhook again later, so a database hiccup loses nothing.
    console.error('whatsapp-webhook failed', error instanceof Fail ? error.code : 'unknown')
    return json(500, { ok: false, error: 'server_error' })
  }
}
