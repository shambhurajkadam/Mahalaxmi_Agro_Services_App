// Edge Function: whatsapp-webhook  (Dashboard setting: "Verify JWT" OFF - Meta's calls are checked by their signature, see handler.ts)
import { handle } from './handler.ts'

Deno.serve((req) =>
  handle(req, {
    env: (name) => Deno.env.get(name),
    fetch: (input, init) => fetch(input, init),
    sleep: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
  }),
)
