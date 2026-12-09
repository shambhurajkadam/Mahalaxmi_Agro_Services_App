// Edge Function: whatsapp-send  (Dashboard setting: "Verify JWT" OFF - the caller's token is checked by the database, see handler.ts)
import { handle } from './handler.ts'

Deno.serve((req) =>
  handle(req, {
    env: (name) => Deno.env.get(name),
    fetch: (input, init) => fetch(input, init),
    sleep: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
  }),
)
