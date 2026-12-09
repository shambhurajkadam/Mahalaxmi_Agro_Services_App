// Tests of the WhatsApp Edge Functions against a FAKE Meta and a FAKE database: no network, no secrets, nothing real is sent.
// Run:  node --experimental-strip-types --test supabase/functions/tests/
import test from 'node:test'
import assert from 'node:assert/strict'
import { handle as sendHandler } from '../whatsapp-send/handler.ts'
import { handle as hookHandler } from '../whatsapp-webhook/handler.ts'
import {
  INVOICE_TEMPLATE_BODY, RECEIPT_TEMPLATE_BODY, TEMPLATE_FOOTER, classifyMeta, extractStatuses, fmtInr, invoiceParams, receiptParams,
  renderBody, verifySignature, cleanFilename, decodePdf,
} from '../_shared/whatsapp.ts'

const SUPA = 'https://proj.supabase.co'
const WA_TOKEN = 'EAAG-super-secret-whatsapp-token-1234567890'
const SERVICE_KEY = 'sb_secret_SERVICE_KEY_VALUE'
const PUBLISHABLE = 'sb_publishable_PUBLIC_KEY_VALUE'
const USER_TOKEN = 'user.jwt.token'
const APP_SECRET = 'meta-app-secret'
const VERIFY = 'my-verify-token'
const INV = '11111111-1111-4111-8111-111111111111'
const REQ = '22222222-2222-4222-8222-222222222222'
const MSG = '33333333-3333-4333-8333-333333333333'
const PDF_B64 = Buffer.from('%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF').toString('base64')

const BEGIN_OK = {
  duplicate: false, message_id: MSG, kind: 'invoice', to: '+919876543210', phone_number_id: '106540352242922', api_version: 'v21.0',
  template_name: 'invoice_pdf_en', template_language: 'en', attempt: 1,
  params: { invoice_no: 'MAS-2026-0001', date: '09 Dec 2026', total: 1250, paid: 500, balance: 750, receipt_no: null, payment_amount: null },
}

/** A fake world: the database functions, storage and Meta's Graph API. Each Meta endpoint takes answers from a queue (the last one repeats). */
function world(over = {}) {
  const w = {
    rpcCalls: [], graphCalls: [], storage: [], sleeps: [], logs: [], mediaAnswers: [], sendAnswers: [], infoAnswers: [], templateAnswers: [],
    rpc: {
      whatsapp_begin_send: () => ({ status: 200, body: BEGIN_OK }),
      whatsapp_begin_test: () => ({ status: 200, body: { duplicate: false, message_id: MSG, to: '+919876543210', phone_number_id: '106540352242922', api_version: 'v21.0', template_name: 'hello_world', template_language: 'en_US' } }),
      whatsapp_mark_result: () => ({ status: 200, body: { status: 'sent' } }),
      whatsapp_record_connection: () => ({ status: 204, body: null }),
      whatsapp_apply_status: () => ({ status: 200, body: { matched: true } }),
      get_whatsapp_settings: () => ({ status: 200, body: { business_phone: '+917774067302', phone_number_id: '106540352242922', waba_id: '223456789012345', api_version: 'v21.0', invoice_template: 'invoice_pdf_en', receipt_template: 'payment_receipt_en', template_language: 'en' } }),
    },
    storageStatus: 200,
    ...over,
  }
  const answer = (queue, fallback) => (queue.length > 1 ? queue.shift() : queue[0] ?? fallback)
  const respond = (a) => {
    if (a === 'network') throw new TypeError('fetch failed')
    return new Response(a.body === null ? null : JSON.stringify(a.body), { status: a.status, headers: { 'content-type': 'application/json' } })
  }
  const deps = {
    env: (k) => ({ SUPABASE_URL: SUPA, SUPABASE_SECRET_KEYS: JSON.stringify({ default: SERVICE_KEY }), SUPABASE_PUBLISHABLE_KEYS: JSON.stringify({ default: PUBLISHABLE }),
      WHATSAPP_ACCESS_TOKEN: w.noToken ? undefined : WA_TOKEN, WHATSAPP_APP_SECRET: w.noAppSecret ? undefined : APP_SECRET, WHATSAPP_VERIFY_TOKEN: VERIFY })[k],
    sleep: async (ms) => { w.sleeps.push(ms) },
    fetch: async (url, init = {}) => {
      url = String(url)
      const headers = Object.fromEntries(new Headers(init.headers ?? {}))
      if (url.startsWith(`${SUPA}/rest/v1/rpc/`)) {
        const name = url.split('/rpc/')[1]
        const args = init.body ? JSON.parse(init.body) : {}
        w.rpcCalls.push({ name, args, headers })
        const r = w.rpc[name]
        assert.ok(r, `unexpected rpc ${name}`)
        const out = typeof r === 'function' ? r(args, headers, w.rpcCalls.filter((c) => c.name === name).length) : r
        if (out === 'network') throw new TypeError('fetch failed')
        return respond(out)
      }
      if (url.startsWith(`${SUPA}/storage/v1/object/whatsapp-invoices/`)) {
        w.storage.push({ path: url.split('/whatsapp-invoices/')[1], headers, bytes: init.body?.length })
        return respond({ status: w.storageStatus, body: {} })
      }
      if (url.startsWith('https://graph.facebook.com/')) {
        const call = { url, method: init.method ?? 'GET', headers, body: init.body }
        w.graphCalls.push(call)
        if (url.endsWith('/media')) return respond(answer(w.mediaAnswers, { status: 200, body: { id: 'MEDIA123' } }))
        if (url.endsWith('/messages')) return respond(answer(w.sendAnswers, { status: 200, body: { messaging_product: 'whatsapp', messages: [{ id: 'wamid.HBgM123' }] } }))
        if (url.includes('/message_templates')) return respond(answer(w.templateAnswers, { status: 200, body: { data: [] } }))
        return respond(answer(w.infoAnswers, { status: 200, body: { display_phone_number: '+91 77740 67302', verified_name: 'Mahalaxmi Agro Services', quality_rating: 'GREEN' } }))
      }
      throw new Error(`unexpected fetch ${url}`)
    },
  }
  w.deps = deps
  return w
}

const post = (body, headers = { Authorization: `Bearer ${USER_TOKEN}` }) =>
  new Request(`${SUPA}/functions/v1/whatsapp-send`, { method: 'POST', headers: { 'Content-Type': 'application/json', ...headers }, body: JSON.stringify(body) })

const sendBody = (over = {}) => ({
  action: 'send', invoice_id: INV, to: '+919876543210', kind: 'invoice', request_id: REQ, source: 'manual',
  pdf_base64: PDF_B64, filename: 'Invoice-MAS-2026-0001.pdf', ...over,
})

async function run(w, body, headers) {
  const errors = []
  const original = console.error
  console.error = (...a) => { errors.push(a.join(' ')); w.logs.push(a.join(' ')) }
  try {
    const res = await sendHandler(post(body, headers), w.deps)
    const text = await res.text()
    return { status: res.status, json: JSON.parse(text), text, errors }
  } finally { console.error = original }
}

const marks = (w) => w.rpcCalls.filter((c) => c.name === 'whatsapp_mark_result')

// ------------------------------------------------------------------ the message the customer reads
test('the invoice message is exactly the text the shop asked for', () => {
  const params = invoiceParams({ invoice_no: 'MAS-2026-0001', date: '09 Dec 2026', total: 1250, paid: 500, balance: 750 })
  const shown = renderBody(INVOICE_TEMPLATE_BODY, params) + '\n\n' + TEMPLATE_FOOTER
  assert.equal(shown, [
    'Dear Customer,', '', 'Thank you for purchasing from Mahalaxmi Agro Services!', '', 'Your invoice is attached to this message.', '',
    'Invoice Number: MAS-2026-0001', 'Invoice Date: 09 Dec 2026', 'Total Amount: ₹1,250.00', 'Paid Amount: ₹500.00', 'Balance Amount: ₹750.00', '',
    'Thank you for trusting Mahalaxmi Agro Services.', '', 'Grow Better... Prosper Together!',
  ].join('\n'))
})

test('the receipt message carries the payment, the invoice, the receipt and the new balance', () => {
  const params = receiptParams({ payment_amount: 25, invoice_no: 'MAS-2026-0001', receipt_no: 'RC-2026-0007', total: 90, paid: 55, balance: 35 })
  assert.deepEqual(params, ['25.00', 'MAS-2026-0001', 'RC-2026-0007', '90.00', '55.00', '35.00'])
  const shown = renderBody(RECEIPT_TEMPLATE_BODY, params)
  assert.match(shown, /payment of ₹25\.00 against Invoice MAS-2026-0001 \(Receipt RC-2026-0007\)/)
  assert.match(shown, /Balance Amount: ₹35\.00/)
})

test('amounts use Indian grouping and two decimals', () => {
  assert.equal(fmtInr(125000), '1,25,000.00')
  assert.equal(fmtInr('0'), '0.00')
  assert.equal(fmtInr(1234.5), '1,234.50')
  assert.equal(fmtInr('x'), '0.00')
})

test('template parameters never hold line breaks or empty text (Meta refuses them)', () => {
  assert.deepEqual(invoiceParams({ invoice_no: ' MAS\n2026 \t 1 ', date: '', total: 1, paid: 1, balance: 0 }).slice(0, 2), ['MAS 2026 1', '-'])
})

test('file names and PDFs are checked', () => {
  assert.equal(cleanFilename('Invoice MAS/2026:0001?.pdf'), 'Invoice MAS20260001.pdf')
  assert.equal(cleanFilename(''), 'Invoice.pdf')
  assert.throws(() => decodePdf('not base64 !!!!!!!!!!!!!!!!'), { code: 'invalid_pdf' })
  assert.throws(() => decodePdf(Buffer.from('hello world, I am not a pdf at all').toString('base64')), { code: 'invalid_pdf' })
  assert.throws(() => decodePdf('A'.repeat(8 * 1024 * 1024)), { code: 'pdf_too_large' })
  assert.equal(decodePdf(PDF_B64).length > 10, true)
})

// ------------------------------------------------------------------ sending
test('send: PDF uploaded to WhatsApp, template sent with the PDF as header, result logged, token never leaks', async () => {
  const w = world()
  const r = await run(w, sendBody())
  assert.equal(r.status, 200)
  assert.deepEqual({ ok: r.json.ok, status: r.json.status, wa: r.json.wa_message_id, id: r.json.message_id }, { ok: true, status: 'sent', wa: 'wamid.HBgM123', id: MSG })

  // the database was asked with the caller's own token, the result was written with the service key
  const begin = w.rpcCalls.find((c) => c.name === 'whatsapp_begin_send')
  assert.equal(begin.headers.authorization, `Bearer ${USER_TOKEN}`)
  assert.equal(begin.headers.apikey, PUBLISHABLE)
  assert.deepEqual(begin.args, { p_invoice_id: INV, p_to: '+919876543210', p_kind: 'invoice', p_request_id: REQ, p_source: 'manual', p_force: false, p_payment_record_id: null, p_consent_confirmed: false })
  assert.equal(marks(w)[0].headers.apikey, SERVICE_KEY)
  assert.equal(marks(w)[0].headers.authorization, undefined)

  // Meta: first the PDF, then the template message
  assert.equal(w.graphCalls.length, 2)
  const [media, msg] = w.graphCalls
  assert.equal(media.url, 'https://graph.facebook.com/v21.0/106540352242922/media')
  assert.equal(media.headers.authorization, `Bearer ${WA_TOKEN}`)
  assert.equal(media.body.get('messaging_product'), 'whatsapp')
  assert.equal(media.body.get('type'), 'application/pdf')
  assert.equal(media.body.get('file').name, 'Invoice-MAS-2026-0001.pdf')
  assert.equal(msg.url, 'https://graph.facebook.com/v21.0/106540352242922/messages')
  const payload = JSON.parse(msg.body)
  assert.equal(payload.to, '919876543210')
  assert.equal(payload.type, 'template')
  assert.equal(payload.biz_opaque_callback_data, MSG)
  assert.deepEqual(payload.template, {
    name: 'invoice_pdf_en', language: { code: 'en' },
    components: [
      { type: 'header', parameters: [{ type: 'document', document: { id: 'MEDIA123', filename: 'Invoice-MAS-2026-0001.pdf' } }] },
      { type: 'body', parameters: ['MAS-2026-0001', '09 Dec 2026', '1,250.00', '500.00', '750.00'].map((text) => ({ type: 'text', text })) },
    ],
  })
  // a private copy of the PDF, and the log row learns the Meta id
  assert.equal(w.storage[0].path, `${INV}/${MSG}.pdf`)
  assert.equal(marks(w)[0].args.p_status, 'sent')
  assert.equal(marks(w)[0].args.p_wa_message_id, 'wamid.HBgM123')
  assert.equal(marks(w)[0].args.p_pdf_path, `${INV}/${MSG}.pdf`)
  // secrets stay inside
  for (const text of [r.text, ...r.errors]) { assert.ok(!text.includes(WA_TOKEN)); assert.ok(!text.includes(SERVICE_KEY)) }
})

test('send: a receipt uses the receipt template with six values', async () => {
  const w = world()
  w.rpc.whatsapp_begin_send = () => ({ status: 200, body: { ...BEGIN_OK, kind: 'receipt', template_name: 'payment_receipt_en',
    params: { invoice_no: 'MAS-2026-0001', receipt_no: 'RC-1', payment_amount: 25, total: 90, paid: 55, balance: 35, date: '09 Dec 2026' } } })
  const r = await run(w, sendBody({ kind: 'receipt', payment_record_id: '44444444-4444-4444-8444-444444444444' }))
  assert.equal(r.json.ok, true)
  const payload = JSON.parse(w.graphCalls[1].body)
  assert.equal(payload.template.name, 'payment_receipt_en')
  assert.deepEqual(payload.template.components[1].parameters.map((p) => p.text), ['25.00', 'MAS-2026-0001', 'RC-1', '90.00', '55.00', '35.00'])
  assert.equal(w.rpcCalls[0].args.p_payment_record_id, '44444444-4444-4444-8444-444444444444')
})

test('send: the same request twice sends nothing the second time', async () => {
  const w = world()
  w.rpc.whatsapp_begin_send = () => ({ status: 200, body: { duplicate: true, message_id: MSG, status: 'sent', wa_message_id: 'wamid.OLD' } })
  const r = await run(w, sendBody())
  assert.deepEqual({ ok: r.json.ok, dup: r.json.duplicate, wa: r.json.wa_message_id }, { ok: true, dup: true, wa: 'wamid.OLD' })
  assert.equal(w.graphCalls.length, 0)
  assert.equal(marks(w).length, 0)
})

test('send: no token, wrong input and non-PDFs are refused before anything happens', async () => {
  for (const [body, headers, status, error] of [
    [sendBody(), {}, 401, 'not_authenticated'],
    [sendBody({ kind: 'sms' }), undefined, 400, 'invalid_kind'],
    [sendBody({ to: '9876543210' }), undefined, 400, 'invalid_whatsapp_number'],
    [sendBody({ invoice_id: 'nope' }), undefined, 400, 'invalid_request'],
    [sendBody({ source: 'robot' }), undefined, 400, 'invalid_source'],
    [sendBody({ pdf_base64: Buffer.from('this is not a pdf, it is a long enough text').toString('base64') }), undefined, 400, 'invalid_pdf'],
    [{ action: 'nope' }, undefined, 400, 'unknown_action'],
  ]) {
    const w = world()
    const r = await run(w, body, headers)
    assert.equal(r.status, status, error)
    assert.equal(r.json.error, error)
    assert.equal(w.rpcCalls.length, 0)
    assert.equal(w.graphCalls.length, 0)
  }
})

test('send: the database says no (permission, consent, already sent, busy, cancelled): nothing goes to Meta', async () => {
  for (const [dbStatus, message, status, error] of [
    [403, 'permission_denied: billing', 403, 'permission_denied'],
    [400, 'consent_required', 409, 'consent_required'],
    [400, 'already_sent', 409, 'already_sent'],
    [400, 'send_in_progress', 409, 'send_in_progress'],
    [400, 'invoice_cancelled', 409, 'invoice_cancelled'],
    [400, 'whatsapp_not_configured', 409, 'whatsapp_not_configured'],
    [401, 'JWT expired', 401, 'not_authenticated'],
    [400, 'something unexpected: secret detail', 500, 'server_error'],
  ]) {
    const w = world()
    w.rpc.whatsapp_begin_send = () => ({ status: dbStatus, body: { code: 'P0001', message } })
    const r = await run(w, sendBody())
    assert.equal(r.status, status, message)
    assert.equal(r.json.error, error)
    assert.equal(w.graphCalls.length, 0)
  }
})

test('send: WhatsApp token missing -> logged as failed, nothing sent', async () => {
  const w = world({ noToken: true })
  const r = await run(w, sendBody())
  assert.equal(r.json.ok, false)
  assert.equal(r.json.error, 'token_missing')
  assert.equal(marks(w)[0].args.p_status, 'failed')
  assert.equal(marks(w)[0].args.p_error_code, 'token_missing')
  assert.equal(w.graphCalls.length, 0)
})

test('send: an expired token stops after the first call and is logged', async () => {
  const w = world()
  w.mediaAnswers = [{ status: 401, body: { error: { message: 'Error validating access token: Session has expired', type: 'OAuthException', code: 190 } } }]
  const r = await run(w, sendBody())
  assert.equal(r.json.ok, false)
  assert.equal(r.json.error, 'token_invalid')
  assert.equal(w.graphCalls.length, 1)
  assert.equal(marks(w)[0].args.p_status, 'failed')
  assert.match(marks(w)[0].args.p_error_text, /\[190\]/)
  assert.deepEqual(w.sleeps, [])
})

test('send: the PDF upload is repeated after a Meta outage and then succeeds', async () => {
  const w = world()
  w.mediaAnswers = [{ status: 500, body: { error: { code: 2, message: 'Service temporarily unavailable' } } }, 'network', { status: 200, body: { id: 'MEDIA9' } }]
  const r = await run(w, sendBody())
  assert.equal(r.json.ok, true)
  assert.equal(w.graphCalls.filter((c) => c.url.endsWith('/media')).length, 3)
  assert.deepEqual(w.sleeps, [600, 2000])
})

test('send: a rate limit is retried, the message is still sent only once', async () => {
  const w = world()
  w.sendAnswers = [{ status: 429, body: { error: { code: 130429, message: 'Rate limit hit' } } }, { status: 200, body: { messages: [{ id: 'wamid.RATE' }] } }]
  const r = await run(w, sendBody())
  assert.equal(r.json.ok, true)
  assert.equal(r.json.wa_message_id, 'wamid.RATE')
  assert.equal(w.graphCalls.filter((c) => c.url.endsWith('/messages')).length, 2)
})

test('send: after a timeout the message is NOT sent a second time (it might have gone out)', async () => {
  const w = world()
  w.sendAnswers = ['network']
  const r = await run(w, sendBody())
  assert.equal(r.json.ok, false)
  assert.equal(r.json.error, 'network')
  assert.equal(w.graphCalls.filter((c) => c.url.endsWith('/messages')).length, 1)
  assert.equal(marks(w)[0].args.p_status, 'failed')
})

test('send: a Meta server error on the message itself is not repeated either; a 503 (not processed) is', async () => {
  let w = world()
  w.sendAnswers = [{ status: 500, body: { error: { code: 1, message: 'Unknown error' } } }]
  let r = await run(w, sendBody())
  assert.equal(r.json.error, 'meta_unavailable')
  assert.equal(w.graphCalls.filter((c) => c.url.endsWith('/messages')).length, 1)
  w = world()
  w.sendAnswers = [{ status: 503, body: null }, { status: 200, body: { messages: [{ id: 'wamid.503' }] } }]
  r = await run(w, sendBody())
  assert.equal(r.json.ok, true)
  assert.equal(w.graphCalls.filter((c) => c.url.endsWith('/messages')).length, 2)
})

test('send: customer not on WhatsApp / template problems are logged with Meta\'s words and shown by our own code', async () => {
  for (const [code, slug] of [[131026, 'recipient_not_on_whatsapp'], [131030, 'recipient_not_allowed'], [132001, 'template_problem'], [132015, 'template_problem'], [133010, 'phone_not_registered']]) {
    const w = world()
    w.sendAnswers = [{ status: 400, body: { error: { code, message: 'Meta says no', error_data: { details: 'Details text' } } } }]
    const r = await run(w, sendBody())
    assert.equal(r.json.error, slug)
    assert.equal(marks(w)[0].args.p_error_code, slug)
    assert.equal(marks(w)[0].args.p_error_text, `[${code}] Meta says no - Details text`)
    assert.equal(w.graphCalls.filter((c) => c.url.endsWith('/messages')).length, 1)
  }
})

test('send: Meta answers without a message id -> failed, not "sent"', async () => {
  const w = world()
  w.sendAnswers = [{ status: 200, body: { messages: [] } }]
  const r = await run(w, sendBody())
  assert.equal(r.json.ok, false)
  assert.equal(r.json.error, 'meta_error')
})

test('send: the log cannot be written after Meta accepted -> the caller still hears it was sent', async () => {
  const w = world()
  w.rpc.whatsapp_mark_result = () => ({ status: 500, body: { message: 'db down' } })
  const r = await run(w, sendBody())
  assert.equal(r.json.ok, true)
  assert.equal(r.json.warning, 'log_failed')
  assert.equal(marks(w).length, 3)
})

test('send: if the private PDF copy cannot be stored the invoice is still sent', async () => {
  const w = world({ storageStatus: 500 })
  const r = await run(w, sendBody())
  assert.equal(r.json.ok, true)
  assert.equal(marks(w)[0].args.p_pdf_path, null)
})

// ------------------------------------------------------------------ settings screen
test('test_connection: connected, templates checked, result stored', async () => {
  const w = world()
  w.templateAnswers = [{ status: 200, body: { data: [{ name: 'invoice_pdf_en', status: 'APPROVED', language: 'en' }, { name: 'other', status: 'APPROVED', language: 'en' }] } }]
  const r = await run(w, { action: 'test_connection' })
  assert.equal(r.json.ok, true)
  assert.deepEqual(r.json.templates, [{ name: 'invoice_pdf_en', status: 'APPROVED' }, { name: 'payment_receipt_en', status: 'NOT_FOUND' }])
  assert.equal(r.json.phone_mismatch, false)
  const rec = w.rpcCalls.find((c) => c.name === 'whatsapp_record_connection')
  assert.equal(rec.args.p_status, 'connected')
  assert.match(rec.args.p_detail, /invoice_pdf_en APPROVED/)
  assert.match(rec.args.p_detail, /payment_receipt_en NOT_FOUND/)
  assert.ok(!r.text.includes(WA_TOKEN))
})

test('test_connection: a different number than the one saved is warned about; a bad token is a failure', async () => {
  let w = world()
  w.infoAnswers = [{ status: 200, body: { display_phone_number: '+91 99999 00000', verified_name: 'Someone', quality_rating: 'GREEN' } }]
  let r = await run(w, { action: 'test_connection' })
  assert.equal(r.json.phone_mismatch, true)
  w = world()
  w.infoAnswers = [{ status: 401, body: { error: { code: 190, message: 'Invalid OAuth access token' } } }]
  r = await run(w, { action: 'test_connection' })
  assert.deepEqual({ ok: r.json.ok, error: r.json.error }, { ok: false, error: 'token_invalid' })
  assert.equal(w.rpcCalls.find((c) => c.name === 'whatsapp_record_connection').args.p_status, 'failed')
  w = world({ noToken: true })
  r = await run(w, { action: 'test_connection' })
  assert.equal(r.json.error, 'token_missing')
})

test('test_connection and test_message are owner only (the database refuses staff)', async () => {
  for (const body of [{ action: 'test_connection' }, { action: 'test_message', to: '+919876543210', request_id: REQ }]) {
    const w = world()
    w.rpc.get_whatsapp_settings = () => ({ status: 403, body: { code: '42501', message: 'permission_denied: owner only' } })
    w.rpc.whatsapp_begin_test = () => ({ status: 403, body: { code: '42501', message: 'permission_denied: owner only' } })
    const r = await run(w, body)
    assert.equal(r.status, 403)
    assert.equal(w.graphCalls.length, 0)
  }
})

test('test_message: sends Meta\'s sample template to the number and logs it', async () => {
  const w = world()
  const r = await run(w, { action: 'test_message', to: '+919876543210', request_id: REQ })
  assert.equal(r.json.ok, true)
  const payload = JSON.parse(w.graphCalls[0].body)
  assert.equal(payload.template.name, 'hello_world')
  assert.deepEqual(payload.template.language, { code: 'en_US' })
  assert.equal(payload.template.components, undefined)
  assert.equal(marks(w)[0].args.p_status, 'sent')
  const bad = await run(world(), { action: 'test_message', to: '12345', request_id: REQ })
  assert.equal(bad.json.error, 'invalid_whatsapp_number')
})

// ------------------------------------------------------------------ Meta's error codes
test('error codes are translated to our short names', () => {
  const c = (http, code, sub) => classifyMeta(http, { error: { code, error_subcode: sub, message: 'm' } })
  assert.equal(c(401, 190).code, 'token_invalid')
  assert.equal(c(403, 10).code, 'permission')
  assert.equal(c(400, 200).code, 'permission')
  assert.equal(c(400, 100, 33).code, 'phone_number_id_invalid')
  assert.equal(c(400, 100).code, 'invalid_parameter')
  assert.equal(c(400, 131026).code, 'recipient_not_on_whatsapp')
  assert.equal(c(400, 131042).code, 'payment_issue')
  assert.equal(c(400, 131031).code, 'account_restricted')
  assert.equal(c(400, 131053).code, 'media_error')
  assert.deepEqual([c(429, 130429).code, c(429, 130429).retry], ['rate_limited', 'safe'])
  assert.deepEqual([c(400, 131048).code, c(400, 131048).retry], ['rate_limited', 'safe'])
  assert.deepEqual([c(503, undefined).code, c(503, undefined).retry], ['meta_unavailable', 'safe'])
  assert.deepEqual([c(500, undefined).code, c(500, undefined).retry], ['meta_unavailable', 'maybe'])
  assert.deepEqual([c(400, 999999).code, c(400, 999999).retry], ['meta_error', 'no'])
  assert.equal(classifyMeta(502, '<html>bad gateway</html>').code, 'meta_unavailable')
})

// ------------------------------------------------------------------ webhook
async function sign(raw, secret = APP_SECRET) {
  const key = await crypto.subtle.importKey('raw', new TextEncoder().encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign'])
  const mac = await crypto.subtle.sign('HMAC', key, new TextEncoder().encode(raw))
  return 'sha256=' + [...new Uint8Array(mac)].map((b) => b.toString(16).padStart(2, '0')).join('')
}
const hook = (raw, headers = {}) => new Request(`${SUPA}/functions/v1/whatsapp-webhook`, { method: 'POST', headers: { 'Content-Type': 'application/json', ...headers }, body: raw })
const statusBody = (statuses, extra = {}) => JSON.stringify({
  object: 'whatsapp_business_account',
  entry: [{ id: 'WABA', changes: [{ field: 'messages', value: { messaging_product: 'whatsapp', metadata: { phone_number_id: '106540352242922' }, statuses, ...extra } }] }],
})

async function callHook(w, req) {
  const res = await hookHandler(req, w.deps)
  const text = await res.text()
  return { status: res.status, text, json: text.startsWith('{') ? JSON.parse(text) : null }
}

test('webhook: Meta\'s one-time verification', async () => {
  const w = world()
  const url = (q) => new Request(`${SUPA}/functions/v1/whatsapp-webhook?${q}`)
  let r = await callHook(w, url(`hub.mode=subscribe&hub.verify_token=${VERIFY}&hub.challenge=1158201444`))
  assert.deepEqual([r.status, r.text], [200, '1158201444'])
  r = await callHook(w, url('hub.mode=subscribe&hub.verify_token=wrong&hub.challenge=1'))
  assert.equal(r.status, 403)
  r = await callHook(w, url('hub.mode=subscribe&hub.challenge=1'))
  assert.equal(r.status, 403)
})

test('webhook: a signed status is applied (with our own id as a fallback), an error is translated', async () => {
  const w = world()
  const raw = statusBody([
    { id: 'wamid.A', status: 'delivered', timestamp: '1765274400', recipient_id: '919876543210', biz_opaque_callback_data: MSG, conversation: { id: 'c1' }, pricing: { category: 'utility' } },
    { id: 'wamid.B', status: 'failed', timestamp: '1765274460', recipient_id: '919876543211', errors: [{ code: 131026, title: 'Message undeliverable', message: 'Message undeliverable', error_data: { details: 'Receiver is incapable of receiving this message' } }] },
  ])
  const r = await callHook(w, hook(raw, { 'x-hub-signature-256': await sign(raw) }))
  assert.equal(r.status, 200)
  assert.deepEqual([r.json.statuses, r.json.matched], [2, 2])
  const [a, b] = w.rpcCalls
  assert.equal(a.name, 'whatsapp_apply_status')
  assert.equal(a.headers.apikey, SERVICE_KEY)
  assert.deepEqual([a.args.p_wa_message_id, a.args.p_status, a.args.p_message_ref, a.args.p_occurred_at], ['wamid.A', 'delivered', MSG, '2025-12-09T10:00:00.000Z'])
  assert.equal(b.args.p_error.code, 'recipient_not_on_whatsapp')
  assert.match(b.args.p_error.text, /\[131026\]/)
  assert.ok(!JSON.stringify(a.args.p_payload).includes('919876543210'), 'customer numbers are not copied into the event payload')
})

test('webhook: unsigned, wrongly signed or secret-less calls change nothing', async () => {
  const raw = statusBody([{ id: 'wamid.A', status: 'read', timestamp: '1765274400' }])
  for (const [headers, secretMissing, status] of [
    [{}, false, 401],
    [{ 'x-hub-signature-256': 'sha256=' + '0'.repeat(64) }, false, 401],
    [{ 'x-hub-signature-256': await sign(raw, 'another-secret') }, false, 401],
    [{ 'x-hub-signature-256': 'md5=abc' }, false, 401],
    [{ 'x-hub-signature-256': await sign(raw) }, true, 500],
  ]) {
    const w = world({ noAppSecret: secretMissing })
    const r = await callHook(w, hook(raw, headers))
    assert.equal(r.status, status)
    assert.equal(w.rpcCalls.length, 0)
  }
})

test('webhook: customer replies are ignored; a database problem makes Meta try again later', async () => {
  let w = world()
  const reply = statusBody([], { messages: [{ from: '919876543210', id: 'wamid.IN', type: 'text', text: { body: 'hello' } }] })
  let r = await callHook(w, hook(reply, { 'x-hub-signature-256': await sign(reply) }))
  assert.deepEqual([r.status, r.json.statuses], [200, 0])
  assert.equal(w.rpcCalls.length, 0)

  w = world()
  w.rpc.whatsapp_apply_status = () => ({ status: 500, body: { message: 'db down' } })
  const raw = statusBody([{ id: 'wamid.A', status: 'read', timestamp: '1765274400' }])
  const original = console.error; console.error = () => {}
  try { r = await callHook(w, hook(raw, { 'x-hub-signature-256': await sign(raw) })) } finally { console.error = original }
  assert.equal(r.status, 500)
})

test('webhook: pure helpers', async () => {
  assert.equal(await verifySignature('x', 'sha256=zz', APP_SECRET), false)
  assert.deepEqual(extractStatuses({ object: 'page', entry: [] }), [])
  assert.deepEqual(extractStatuses(null), [])
  assert.equal(extractStatuses(JSON.parse(statusBody([{ id: 'w', status: 'sent', timestamp: 'abc' }])))[0].at, null)
})
