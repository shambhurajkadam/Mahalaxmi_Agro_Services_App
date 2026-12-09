// whatsapp-send: sends an invoice (or a payment receipt) as a PDF through the official WhatsApp Business Cloud API.
//
// The browser/app never sees the WhatsApp token. The caller proves who they are with their normal sign-in token; the database
// function whatsapp_begin_send then decides whether this person may send this invoice to this number (permission, consent,
// duplicates). Only after that does this function talk to Meta, and every outcome is written to the log.
//
// POST body (JSON), header "Authorization: Bearer <the signed-in person's token>":
//   { action: "send", invoice_id, to, kind: "invoice" | "receipt", request_id, source: "auto" | "manual" | "resend" | "retry",
//     force?, payment_record_id?, consent_confirmed?, pdf_base64, filename }
//   { action: "test_connection" }                       owner only
//   { action: "test_message", to, request_id }          owner only
// Secrets (Supabase dashboard -> Edge Functions -> Secrets): WHATSAPP_ACCESS_TOKEN.
import {
  GRAPH, Fail, callMeta, cleanFilename, cors, decodePdf, invoiceParams, isE164, isUuid, receiptParams, reply, rpc, storePdf,
  templatePayload, withRetry,
} from '../_shared/whatsapp.ts'
import type { Classified, Deps } from '../_shared/whatsapp.ts'

const SOURCES = ['auto', 'manual', 'resend', 'retry']

export async function handle(req: Request, deps: Deps): Promise<Response> {
  if (req.method === 'OPTIONS') return new Response('ok', { headers: cors })
  if (req.method !== 'POST') return reply(405, { ok: false, error: 'method_not_allowed' })
  try {
    const token = (req.headers.get('Authorization') ?? '').replace(/^Bearer\s+/i, '').trim()
    if (!token) throw new Fail(401, 'not_authenticated')
    const body = await req.json().catch(() => ({}))
    const action = String(body?.action ?? '')
    if (action === 'send') return reply(200, await send(deps, token, body))
    if (action === 'test_connection') return reply(200, await testConnection(deps, token))
    if (action === 'test_message') return reply(200, await testMessage(deps, token, body))
    throw new Fail(400, 'unknown_action')
  } catch (error) {
    if (error instanceof Fail) return reply(error.status, { ok: false, error: error.code, detail: error.detail || undefined })
    console.error('whatsapp-send failed', error instanceof Error ? error.message : 'unknown')
    return reply(500, { ok: false, error: 'server_error' })
  }
}

// What Meta needs, from the settings the database returned (never from the caller).
interface Target { phone_number_id: string; api_version: string; template_name: string; template_language: string }

const mediaUrl = (t: Target) => `${GRAPH}/${t.api_version}/${t.phone_number_id}/media`
const messagesUrl = (t: Target) => `${GRAPH}/${t.api_version}/${t.phone_number_id}/messages`

/** Writes the outcome to the log. Called with the service key; tried three times because it must not be lost. */
async function markResult(deps: Deps, messageId: string, args: Record<string, unknown>): Promise<boolean> {
  for (const wait of [0, 300, 1200]) {
    if (wait) await deps.sleep(wait)
    try {
      await rpc(deps, 'whatsapp_mark_result', { p_message_id: messageId, ...args }, { service: true })
      return true
    } catch (e) {
      console.error('whatsapp_mark_result failed', e instanceof Fail ? e.code : 'unknown')
    }
  }
  return false
}

async function send(deps: Deps, userToken: string, body: Record<string, any>) {
  const kind = body.kind === 'receipt' ? 'receipt' : body.kind === 'invoice' ? 'invoice' : ''
  if (!kind) throw new Fail(400, 'invalid_kind')
  if (!isUuid(body.invoice_id) || !isUuid(body.request_id)) throw new Fail(400, 'invalid_request')
  if (!isE164(body.to)) throw new Fail(400, 'invalid_whatsapp_number')
  if (!SOURCES.includes(body.source)) throw new Fail(400, 'invalid_source')
  if (body.payment_record_id != null && !isUuid(body.payment_record_id)) throw new Fail(400, 'invalid_request')
  const pdf = decodePdf(body.pdf_base64)
  const filename = cleanFilename(body.filename)

  // 1. The database decides (permission, consent, duplicates) and writes the log row.
  const begin = await rpc(deps, 'whatsapp_begin_send', {
    p_invoice_id: body.invoice_id, p_to: body.to, p_kind: kind, p_request_id: body.request_id, p_source: body.source,
    p_force: body.force === true, p_payment_record_id: body.payment_record_id ?? null, p_consent_confirmed: body.consent_confirmed === true,
  }, { userToken })
  if (begin.duplicate) {
    return { ok: true, duplicate: true, status: begin.status, message_id: begin.message_id, wa_message_id: begin.wa_message_id ?? null }
  }
  const messageId: string = begin.message_id
  const target: Target = begin

  // From here on a log row exists, so every outcome is recorded and returned as { ok: false, error } instead of an exception.
  const failed = async (error: Classified | { code: string; text: string }, pdfPath: string | null) => {
    await markResult(deps, messageId, {
      p_status: 'failed', p_error_code: error.code, p_error_text: error.text, p_pdf_path: pdfPath, p_pdf_bytes: pdf.length, p_document_name: filename,
    })
    return { ok: false, status: 'failed', error: error.code, detail: error.text, message_id: messageId }
  }

  const waToken = deps.env('WHATSAPP_ACCESS_TOKEN')
  if (!waToken) return failed({ code: 'token_missing', text: 'WHATSAPP_ACCESS_TOKEN is not set in the Edge Function secrets.' }, null)

  // 2. A private copy of exactly what is being sent (best effort: a storage problem must not stop the invoice).
  let pdfPath: string | null = `${body.invoice_id}/${messageId}.pdf`
  try { await storePdf(deps, pdfPath, pdf) } catch (e) { console.error('pdf copy not stored', e instanceof Error ? e.message : 'unknown'); pdfPath = null }

  // 3. Hand the PDF to WhatsApp (safe to repeat: a second upload only creates another media id).
  const form = () => {
    const f = new FormData()
    f.append('messaging_product', 'whatsapp')
    f.append('type', 'application/pdf')
    f.append('file', new Blob([pdf], { type: 'application/pdf' }), filename)
    return f
  }
  const up = await withRetry(deps, () => callMeta(deps, mediaUrl(target), waToken, { form: form() }), (e) => e.retry !== 'no')
  if (!up.result.ok) return failed(up.result.error, pdfPath)
  const mediaId = up.result.data?.id
  if (typeof mediaId !== 'string' || !mediaId) return failed({ code: 'media_error', text: 'WhatsApp did not return a media id for the PDF.' }, pdfPath)

  // 4. Send the template message with the PDF as its header document.
  const params = kind === 'invoice' ? invoiceParams(begin.params) : receiptParams(begin.params)
  const payload = templatePayload({
    to: begin.to, name: target.template_name, language: target.template_language, ref: messageId, mediaId, filename, bodyParams: params,
  })
  // Retried only when Meta says it did NOT process the request (rate limit, 503). After a timeout nothing is repeated: the
  // customer might otherwise receive the invoice twice. The person sees "no answer" and decides.
  const sent = await withRetry(deps, () => callMeta(deps, messagesUrl(target), waToken, { json: payload }), (e) => e.retry === 'safe')
  if (!sent.result.ok) return failed(sent.result.error, pdfPath)
  const waId = sent.result.data?.messages?.[0]?.id
  if (typeof waId !== 'string' || !waId) {
    return failed({ code: 'meta_error', text: 'WhatsApp accepted the request but returned no message id. Check the customer before sending again.' }, pdfPath)
  }

  // 5. Record it. If even that fails the message is out: tell the caller so, the webhook repairs the log through our own id.
  const logged = await markResult(deps, messageId, {
    p_status: 'sent', p_wa_message_id: waId, p_pdf_path: pdfPath, p_pdf_bytes: pdf.length, p_document_name: filename,
  })
  return { ok: true, status: 'sent', message_id: messageId, wa_message_id: waId, tries: sent.tries, ...(logged ? {} : { warning: 'log_failed' }) }
}

async function testConnection(deps: Deps, userToken: string) {
  const s = await rpc(deps, 'get_whatsapp_settings', {}, { userToken })      // owner only
  if (!s.phone_number_id) throw new Fail(409, 'whatsapp_not_configured')
  const record = (status: 'connected' | 'failed', detail: string) =>
    rpc(deps, 'whatsapp_record_connection', { p_status: status, p_detail: detail }, { service: true }).catch(() => undefined)
  const waToken = deps.env('WHATSAPP_ACCESS_TOKEN')
  if (!waToken) {
    await record('failed', 'WHATSAPP_ACCESS_TOKEN is not set in the Edge Function secrets.')
    return { ok: false, connected: false, error: 'token_missing' }
  }

  const info = await callMeta(deps, `${GRAPH}/${s.api_version}/${s.phone_number_id}?fields=display_phone_number,verified_name,quality_rating,platform_type`, waToken)
  if (!info.ok) {
    await record('failed', info.error.text)
    return { ok: false, connected: false, error: info.error.code, detail: info.error.text }
  }
  const display: string = info.data?.display_phone_number ?? ''
  const name: string = info.data?.verified_name ?? ''
  const quality: string = info.data?.quality_rating ?? ''
  const want = String(s.business_phone ?? '').replace(/\D/g, '')
  const phoneMismatch = !!want && !!display && display.replace(/\D/g, '') !== want

  // Are the two templates approved? Needs the Business Account ID; a problem here only adds a warning.
  let templates: { name: string; status: string }[] | null = null
  if (s.waba_id) {
    const list = await callMeta(deps, `${GRAPH}/${s.api_version}/${s.waba_id}/message_templates?fields=name,status,language&limit=200`, waToken)
    if (list.ok && Array.isArray(list.data?.data)) {
      templates = [s.invoice_template, s.receipt_template].map((name: string) => {
        const hit = list.data.data.find((t: any) => t.name === name && t.language === s.template_language)
        return { name, status: hit ? String(hit.status) : 'NOT_FOUND' }
      })
    }
  }
  const detail = [
    `Connected: ${display || 'number'}${name ? ` (${name})` : ''}${quality ? `, quality ${quality}` : ''}.`,
    phoneMismatch ? `Warning: the Business Phone Number saved here (${s.business_phone}) is not this number.` : '',
    templates ? `Templates: ${templates.map((t) => `${t.name} ${t.status}`).join(', ')}.` : 'Templates not checked (Business Account ID missing or not allowed).',
  ].filter(Boolean).join(' ')
  await record('connected', detail)
  return { ok: true, connected: true, display_phone_number: display, verified_name: name, quality_rating: quality, phone_mismatch: phoneMismatch, templates }
}

async function testMessage(deps: Deps, userToken: string, body: Record<string, any>) {
  if (!isE164(body.to)) throw new Fail(400, 'invalid_whatsapp_number')
  if (!isUuid(body.request_id)) throw new Fail(400, 'invalid_request')
  const begin = await rpc(deps, 'whatsapp_begin_test', { p_to: body.to, p_request_id: body.request_id }, { userToken })   // owner only
  if (begin.duplicate) return { ok: true, duplicate: true, status: begin.status, message_id: begin.message_id }
  const messageId: string = begin.message_id
  const failed = async (error: { code: string; text: string }) => {
    await markResult(deps, messageId, { p_status: 'failed', p_error_code: error.code, p_error_text: error.text })
    return { ok: false, status: 'failed', error: error.code, detail: error.text, message_id: messageId }
  }
  const waToken = deps.env('WHATSAPP_ACCESS_TOKEN')
  if (!waToken) return failed({ code: 'token_missing', text: 'WHATSAPP_ACCESS_TOKEN is not set in the Edge Function secrets.' })
  // Meta's own sample template: it exists in every new WhatsApp Business Account and needs no PDF.
  const payload = templatePayload({ to: begin.to, name: begin.template_name, language: begin.template_language, ref: messageId })
  const sent = await withRetry(deps, () => callMeta(deps, messagesUrl(begin), waToken, { json: payload }), (e) => e.retry === 'safe')
  if (!sent.result.ok) return failed(sent.result.error)
  const waId = sent.result.data?.messages?.[0]?.id
  if (typeof waId !== 'string' || !waId) return failed({ code: 'meta_error', text: 'WhatsApp returned no message id.' })
  await markResult(deps, messageId, { p_status: 'sent', p_wa_message_id: waId })
  return { ok: true, status: 'sent', message_id: messageId, wa_message_id: waId }
}
