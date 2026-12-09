// Shared logic of the WhatsApp Edge Functions (whatsapp-send, whatsapp-webhook).
//
// Only web-standard APIs are used here (fetch, Request/Response, crypto.subtle, atob, AbortSignal) and only syntax that a type
// stripper can erase, so the same file runs in Supabase's Deno runtime and in the Node tests (supabase/functions/tests).
// Nothing in this file reads a secret by itself: the callers hand in `deps.env`.

export const GRAPH = 'https://graph.facebook.com'

export interface Deps {
  env: (name: string) => string | undefined
  fetch: typeof fetch
  sleep: (ms: number) => Promise<void>
}

export class Fail extends Error {
  status: number
  code: string
  detail: string
  constructor(status: number, code: string, detail = '') {
    super(code)
    this.status = status
    this.code = code
    this.detail = detail
  }
}

// ------------------------------------------------------------------ the message texts (the templates the owner creates in Meta)
// These are the texts of the two templates. The owner pastes them into Meta's template editor (README), the Settings screen shows
// them with a copy button, and the tests check that filling them in gives exactly the message the shop wants.
export const INVOICE_TEMPLATE_BODY = [
  'Dear Customer,',
  '',
  'Thank you for purchasing from Mahalaxmi Agro Services!',
  '',
  'Your invoice is attached to this message.',
  '',
  'Invoice Number: {{1}}',
  'Invoice Date: {{2}}',
  'Total Amount: ₹{{3}}',
  'Paid Amount: ₹{{4}}',
  'Balance Amount: ₹{{5}}',
  '',
  'Thank you for trusting Mahalaxmi Agro Services.',
].join('\n')

export const RECEIPT_TEMPLATE_BODY = [
  'Dear Customer,',
  '',
  'We have received your payment of ₹{{1}} against Invoice {{2}} (Receipt {{3}}).',
  '',
  'Total Amount: ₹{{4}}',
  'Paid Amount: ₹{{5}}',
  'Balance Amount: ₹{{6}}',
  '',
  'The updated invoice is attached to this message.',
  '',
  'Thank you for trusting Mahalaxmi Agro Services.',
].join('\n')

export const TEMPLATE_FOOTER = 'Grow Better... Prosper Together!'

// ------------------------------------------------------------------ small helpers
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
export const isUuid = (v: unknown): v is string => typeof v === 'string' && UUID.test(v)
export const isE164 = (v: unknown): v is string => typeof v === 'string' && /^\+[1-9][0-9]{7,14}$/.test(v)
export const digitsOnly = (e164: string) => e164.replace(/^\+/, '')

/** 1250 -> "1,250.00" (Indian grouping: 125000 -> "1,25,000.00"). */
export function fmtInr(value: unknown): string {
  const n = Number(value)
  if (!Number.isFinite(n)) return '0.00'
  return new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(n)
}

/** Meta refuses empty parameters, line breaks, tabs and runs of 4+ spaces inside a template parameter. */
export function cleanParam(v: unknown): string {
  const s = String(v ?? '').replace(/[\r\n\t]+/g, ' ').replace(/ {2,}/g, ' ').trim()
  return (s || '-').slice(0, 200)
}

export function invoiceParams(p: Record<string, unknown>): string[] {
  return [cleanParam(p.invoice_no), cleanParam(p.date), fmtInr(p.total), fmtInr(p.paid), fmtInr(p.balance)]
}

export function receiptParams(p: Record<string, unknown>): string[] {
  return [fmtInr(p.payment_amount), cleanParam(p.invoice_no), cleanParam(p.receipt_no), fmtInr(p.total), fmtInr(p.paid), fmtInr(p.balance)]
}

/** Fill {{1}}, {{2}} ... into a template body (what the customer will read). */
export function renderBody(body: string, params: string[]): string {
  return body.replace(/\{\{(\d+)\}\}/g, (_m, i) => params[Number(i) - 1] ?? '')
}

export function cleanFilename(name: unknown, fallback = 'Invoice.pdf'): string {
  const base = String(name ?? '').replace(/[^A-Za-z0-9._ -]/g, '').trim().replace(/\.pdf$/i, '').slice(0, 90)
  return (base || fallback.replace(/\.pdf$/i, '')) + '.pdf'
}

/** Decodes the PDF the app sends (base64). Refuses anything that is not a PDF or is too big. */
export function decodePdf(b64: unknown, maxBytes = 5 * 1024 * 1024): Uint8Array {
  if (typeof b64 !== 'string' || b64.length < 20) throw new Fail(400, 'invalid_pdf')
  if (b64.length > Math.ceil(maxBytes / 3) * 4 + 8) throw new Fail(400, 'pdf_too_large')
  let bin: string
  try { bin = atob(b64) } catch { throw new Fail(400, 'invalid_pdf') }
  if (bin.length > maxBytes) throw new Fail(400, 'pdf_too_large')
  if (!bin.startsWith('%PDF-')) throw new Fail(400, 'invalid_pdf')
  const out = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i)
  return out
}

// ------------------------------------------------------------------ Meta errors
export interface Classified {
  code: string        // our short name, shown to the user in their language
  text: string        // Meta's own words, kept for the owner (stored in the log)
  retry: 'safe' | 'maybe' | 'no'   // safe: Meta did not process the request; maybe: it might have; no: do not repeat
}

const RATE_CODES = new Set([4, 17, 32, 613, 80007, 130429, 131048, 131056])
const TEMPLATE_CODES = new Set([132000, 132001, 132005, 132007, 132012, 132015, 132016, 132068, 132069])

function metaText(code: number | null, message: string, details: string): string {
  const parts = [code != null ? `[${code}]` : '', message, details && details !== message ? `- ${details}` : ''].filter(Boolean)
  return parts.join(' ').slice(0, 300)
}

export function classifyMeta(httpStatus: number, body: unknown): Classified {
  const err = (body as { error?: Record<string, unknown> } | null)?.error
  const code = typeof err?.code === 'number' ? err.code : null
  const sub = typeof err?.error_subcode === 'number' ? err.error_subcode : null
  const message = typeof err?.message === 'string' ? err.message : ''
  const data = err?.error_data as { details?: unknown } | undefined
  const details = typeof data?.details === 'string' ? data.details : ''
  const text = metaText(code, message || `HTTP ${httpStatus}`, details)

  let slug = 'meta_error'
  let retry: Classified['retry'] = 'no'
  if (httpStatus === 401 || code === 190) slug = 'token_invalid'
  else if (code === 10 || (code != null && code >= 200 && code <= 299) || code === 131005) slug = 'permission'
  else if (code === 100 && (sub === 33 || /does not exist|missing permissions|unsupported post request/i.test(message))) slug = 'phone_number_id_invalid'
  else if (code === 100 || code === 131000 || code === 131008 || code === 131009) slug = 'invalid_parameter'
  else if (code === 131030) slug = 'recipient_not_allowed'
  else if (code === 131026) slug = 'recipient_not_on_whatsapp'
  else if (code === 131021) slug = 'invalid_recipient'
  else if (code === 131031 || code === 368) slug = 'account_restricted'
  else if (code === 131042) slug = 'payment_issue'
  else if (code === 131051 || code === 131052 || code === 131053) slug = 'media_error'
  else if (code != null && TEMPLATE_CODES.has(code)) slug = 'template_problem'
  else if (code != null && code >= 133000 && code <= 133099) slug = 'phone_not_registered'
  if (httpStatus === 429 || (code != null && RATE_CODES.has(code))) { slug = 'rate_limited'; retry = 'safe' }
  else if (httpStatus === 503) { slug = 'meta_unavailable'; retry = 'safe' }
  else if (httpStatus >= 500 || code === 1 || code === 2 || code === 131016) { slug = 'meta_unavailable'; retry = 'maybe' }
  return { code: slug, text, retry }
}

export const NETWORK_ERROR: Classified = {
  code: 'network',
  text: 'No answer from WhatsApp (timeout or connection problem). The message may or may not have been delivered.',
  retry: 'maybe',
}

export type MetaResult = { ok: true; data: any; httpStatus: number } | { ok: false; error: Classified; httpStatus: number }

export async function callMeta(
  deps: Deps, url: string, token: string,
  init: { method?: string; json?: unknown; form?: FormData } = {}, timeoutMs = 20000,
): Promise<MetaResult> {
  let res: Response
  try {
    res = await deps.fetch(url, {
      method: init.method ?? (init.json || init.form ? 'POST' : 'GET'),
      headers: { Authorization: `Bearer ${token}`, ...(init.json ? { 'Content-Type': 'application/json' } : {}) },
      body: init.json ? JSON.stringify(init.json) : init.form,
      signal: AbortSignal.timeout(timeoutMs),
    })
  } catch {
    return { ok: false, httpStatus: 0, error: NETWORK_ERROR }
  }
  let body: unknown = null
  try { body = await res.json() } catch { body = null }
  if (res.ok) return { ok: true, httpStatus: res.status, data: body }
  return { ok: false, httpStatus: res.status, error: classifyMeta(res.status, body) }
}

/** Repeats `fn` while the failure is one `again` allows (after 0.6 s, then 2 s). Returns the last result and the number of tries. */
export async function withRetry(
  deps: Deps, fn: () => Promise<MetaResult>, again: (e: Classified) => boolean, delays = [600, 2000],
): Promise<{ result: MetaResult; tries: number }> {
  let result = await fn()
  let tries = 1
  for (const d of delays) {
    if (result.ok || !again(result.error)) break
    await deps.sleep(d)
    result = await fn()
    tries++
  }
  return { result, tries }
}

// ------------------------------------------------------------------ what we send to Meta
export function templatePayload(a: {
  to: string; name: string; language: string; ref: string; mediaId?: string; filename?: string; bodyParams?: string[]
}) {
  const components: unknown[] = []
  if (a.mediaId) {
    components.push({ type: 'header', parameters: [{ type: 'document', document: { id: a.mediaId, filename: a.filename } }] })
  }
  if (a.bodyParams?.length) {
    components.push({ type: 'body', parameters: a.bodyParams.map((text) => ({ type: 'text', text })) })
  }
  return {
    messaging_product: 'whatsapp',
    recipient_type: 'individual',
    to: digitsOnly(a.to),
    type: 'template',
    // Meta hands this back in every delivery status: it lets us find the message even if our log missed Meta's own id
    biz_opaque_callback_data: a.ref,
    template: { name: a.name, language: { code: a.language }, ...(components.length ? { components } : {}) },
  }
}

// ------------------------------------------------------------------ Supabase (plain fetch: no library needed)
export function envKey(deps: Deps, dictName: string, legacyName: string): string {
  const raw = deps.env(dictName)
  if (raw) {
    try {
      const dict = JSON.parse(raw)
      const value = dict.default ?? Object.values(dict)[0]
      if (typeof value === 'string') return value
    } catch { /* fall back to the legacy variable */ }
  }
  const legacy = deps.env(legacyName)
  if (!legacy) throw new Fail(500, 'server_misconfigured', `Missing ${dictName}`)
  return legacy
}

const BUSINESS_ERRORS: Record<string, number> = {
  consent_required: 409, already_sent: 409, send_in_progress: 409, request_id_conflict: 409, invoice_cancelled: 409,
  whatsapp_not_configured: 409, whatsapp_not_connected: 409, invalid_whatsapp_number: 400, invalid_kind: 400, invalid_source: 400,
  request_id_required: 400, invoice_not_found: 404, payment_not_found: 404, customer_not_found: 404,
}

/** PostgREST's error body -> our own error. The database speaks in short codes (consent_required, already_sent ...). */
export function rpcFail(httpStatus: number, body: unknown): Fail {
  const message = String((body as { message?: unknown } | null)?.message ?? '')
  if (httpStatus === 401) return new Fail(401, 'not_authenticated')
  if (httpStatus === 403 || message.startsWith('permission_denied')) return new Fail(403, 'permission_denied')
  const key = message.split(':')[0].trim()
  if (key in BUSINESS_ERRORS) return new Fail(BUSINESS_ERRORS[key], key)
  return new Fail(500, 'server_error', message.slice(0, 200))
}

function baseUrl(deps: Deps): string {
  const url = deps.env('SUPABASE_URL')
  if (!url) throw new Fail(500, 'server_misconfigured', 'Missing SUPABASE_URL')
  return url.replace(/\/$/, '')
}

/** Calls a database function with the signed-in person's own token (their permissions apply) or with the service key. */
export async function rpc(
  deps: Deps, name: string, args: Record<string, unknown>, as: { userToken: string } | { service: true },
): Promise<any> {
  const user = 'userToken' in as
  const key = user ? envKey(deps, 'SUPABASE_PUBLISHABLE_KEYS', 'SUPABASE_ANON_KEY') : envKey(deps, 'SUPABASE_SECRET_KEYS', 'SUPABASE_SERVICE_ROLE_KEY')
  const headers: Record<string, string> = { apikey: key, 'Content-Type': 'application/json' }
  if (user) headers.Authorization = `Bearer ${as.userToken}`
  else if (key.startsWith('eyJ')) headers.Authorization = `Bearer ${key}`
  let res: Response
  try {
    res = await deps.fetch(`${baseUrl(deps)}/rest/v1/rpc/${name}`, { method: 'POST', headers, body: JSON.stringify(args), signal: AbortSignal.timeout(15000) })
  } catch {
    throw new Fail(503, 'database_unreachable')
  }
  let body: unknown = null
  try { body = await res.json() } catch { body = null }
  if (!res.ok) throw rpcFail(res.status, body)
  return body
}

/** Stores the private copy of a PDF (service key). Throws on failure: callers treat it as best effort. */
export async function storePdf(deps: Deps, path: string, bytes: Uint8Array): Promise<void> {
  const key = envKey(deps, 'SUPABASE_SECRET_KEYS', 'SUPABASE_SERVICE_ROLE_KEY')
  const headers: Record<string, string> = { apikey: key, 'Content-Type': 'application/pdf', 'x-upsert': 'true' }
  if (key.startsWith('eyJ')) headers.Authorization = `Bearer ${key}`
  const res = await deps.fetch(`${baseUrl(deps)}/storage/v1/object/whatsapp-invoices/${path}`, {
    method: 'POST', headers, body: bytes, signal: AbortSignal.timeout(20000),
  })
  if (!res.ok) throw new Error(`storage ${res.status}`)
}

// ------------------------------------------------------------------ webhook helpers
export function timingSafeEqual(a: string, b: string): boolean {
  if (a.length !== b.length) return false
  let diff = 0
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i)
  return diff === 0
}

const hex = (buf: ArrayBuffer) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, '0')).join('')

/** X-Hub-Signature-256: sha256=<HMAC-SHA256 of the raw body with the Meta app secret>. */
export async function verifySignature(rawBody: string, header: string | null, secret: string): Promise<boolean> {
  if (!header || !header.startsWith('sha256=') || !secret) return false
  const key = await crypto.subtle.importKey('raw', new TextEncoder().encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign'])
  const mac = hex(await crypto.subtle.sign('HMAC', key, new TextEncoder().encode(rawBody)))
  return timingSafeEqual(mac, header.slice('sha256='.length).toLowerCase())
}

export interface StatusEvent {
  waId: string
  status: string
  at: string | null
  error: { code: string; text: string } | null
  ref: string | null
  payload: Record<string, unknown>
}

/** Pulls every message status out of a Meta webhook body. Customer replies are ignored (and never stored). */
export function extractStatuses(body: any): StatusEvent[] {
  const out: StatusEvent[] = []
  if (!body || body.object !== 'whatsapp_business_account' || !Array.isArray(body.entry)) return out
  for (const entry of body.entry) {
    for (const change of Array.isArray(entry?.changes) ? entry.changes : []) {
      if (change?.field !== 'messages') continue
      for (const s of Array.isArray(change?.value?.statuses) ? change.value.statuses : []) {
        if (typeof s?.id !== 'string' || typeof s?.status !== 'string') continue
        const e = Array.isArray(s.errors) ? s.errors[0] : null
        let error: StatusEvent['error'] = null
        if (e) {
          const c = classifyMeta(0, { error: { code: e.code, message: [e.title, e.message].filter(Boolean).join(': '), error_data: e.error_data } })
          error = { code: c.code, text: c.text }
        }
        const ts = Number(s.timestamp)
        out.push({
          waId: s.id,
          status: s.status,
          at: Number.isFinite(ts) && ts > 0 ? new Date(ts * 1000).toISOString() : null,
          error,
          ref: typeof s.biz_opaque_callback_data === 'string' ? s.biz_opaque_callback_data : null,
          // only what is useful for support: no phone numbers of customers beyond what the log row already holds
          payload: { id: s.id, status: s.status, timestamp: s.timestamp ?? null, conversation: s.conversation ?? null, pricing: s.pricing ?? null },
        })
      }
    }
  }
  return out
}

// ------------------------------------------------------------------ http
export const cors = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Headers': 'authorization, x-client-info, apikey, content-type',
  'Access-Control-Allow-Methods': 'POST, GET, OPTIONS',
}

export const reply = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { ...cors, 'Content-Type': 'application/json' } })
