# Mahalaxmi Agro Services: shop system (Python Reflex + Supabase)

One app for the shop counter and for farmers. Marathi is the default language; Hindi and English are one tap away.
Light and dark mode. Made for a phone first.

* **Farmers** open the public address. No login. They see the catalogue, live price and stock, product details,
  ratings, the shop's map and hours, and can send an enquiry or call/WhatsApp the shop.
* **Staff** sign in with a Login ID and password (no email). They see only the screens the owner allowed.
* **Owner** sees everything: products, stock, billing, customers, staff, settings, sales and profit.

Every price, stock number and photo lives in ONE Supabase project. Nothing about a product is stored in the
browser or on the phone, so every device sees the same data.

## Screens

| Address | Who | What it does |
|---|---|---|
| `/` | Anyone | Catalogue: search, 13+ categories, best sellers, offers, price, MRP, discount, rating, In stock / Low / Out of stock, enquiry, WhatsApp, call, Google Map, "How far am I". Updates by itself (Realtime) and shows a Live / Reconnecting / Offline badge. |
| `/product/<id>` | Anyone | Photo gallery, pack sizes, usage instructions, reviews, write a review (one per mobile number per product). |
| `/login` | Staff, owner | Login ID + password. |
| `/admin` | Owner | Today / month sales and profit, stock and expiry counts, credit owed, 14-day chart (with table view). |
| `/admin/products` and `/admin/products/edit` | Owner, staff with Products | Add / edit product: all 25 fields, camera or gallery photos (several), replace, delete, compression, SAVE PRODUCT / SAVE AS DRAFT / CANCEL. Purchase price and the owner's starting rating are shown only to people allowed to see them. |
| `/admin/stock` | Owner, staff with Stock | Add, remove or set exact stock with a reason, batch and expiry, history of every movement (who, when, before, after, why), low-stock and expiry alerts. No negative stock. Opens live. |
| `/find-shop` | Anyone | **Find our shop**: Google map with the owner's saved pin, address, call, Get directions, Open in Maps, and "How far am I" (asks the phone for its position only when tapped; if refused, directions still work). Without a Google key it shows the plain Google embed. |
| `/gallery` | Anyone | **Photo gallery**: categories, photo cards, full-screen viewer with swipe, pinch / double-tap / button zoom, arrow keys. Shows published photos only and follows changes live. |
| `/admin/billing` | Owner, staff with Billing | New bill: search products, several lines with quantity, line discounts (needs the Discount permission), customer or walk-in, **payment: Cash / Online / Both / Pay later** (online type + transaction ID + date), notes. Issues invoice `MAS-YYYY-NNNN` and a receipt `RCP-YYYY-NNNNN`. The database prices the bill and takes the stock out. |
| `/admin/invoices` and `/admin/invoices/<id>` | Owner, staff with Billing | Invoice history with search (number, customer, phone) and filters (status, dates). The invoice page is the A5 paper (148 x 210 mm): **Print**, **Download PDF** (named by invoice number), **Share PDF / WhatsApp**, **WhatsApp delivery** (send the PDF on WhatsApp, status, resend, change number, retry), payment details, receipts, add payment, correct details, cancel (owner), full audit trail. |
| `/admin/payments` | Owner, staff with Billing | Payment dashboard (collected today / this month / selected period, outstanding credit, daily chart, cash vs online types, table view) and searchable payment history with filters; every receipt opens with its change history. |
| `/admin/gallery` | Owner, staff with Gallery | Upload several photos at once (shrunk to fit a phone), edit title / description / category, replace the picture, publish or hide, feature, reorder, delete; owner manages categories. New photos start hidden. |
| `/admin/customers` | Owner, staff with Customers or Billing | Customers, what each owes, take a payment (cash / online, needs the Credit permission), each customer's WhatsApp number and whether they agreed to receive invoices there. |
| `/admin/inbox` | Owner, staff | Farmer enquiries (call / WhatsApp / mark done), customer reviews (hide / show), alerts. |
| `/admin/staff` | Owner | Create a staff login, choose what each person may do, reset password, switch an account off. |
| `/admin/settings` | Owner | Shop name, phone, opening hours, licences, show exact stock quantity to farmers (on/off), **Shop location** (search on Google Maps, click the map or drag the pin, or use the phone's GPS; saved in `shop_settings`. With no Google key the address search uses OpenStreetMap, and numbers or a full Google Maps link can be pasted into the search box), **Invoice settings** (GSTIN, GST on/off, tax included or added, rounding, payment details, terms, thank-you line), expiry-alert days, categories, **WhatsApp Integration** (see "WhatsApp invoices"). |

## How it is kept safe

* The browser only holds a user's own session. **The role is read from the database after sign-in, never from the
  browser.** No screen event can set a role, a permission or a token (checked in `tests/test_units.py`).
* **Row Level Security** in Supabase decides who may read or write each table. Farmers read only published
  products and a view of stock that has no purchase price, margin, supplier or history. The checks run inside the
  database, so a changed or hacked app still cannot get around them.
* Money and stock changes go through database functions (`change_stock`, `create_invoice`, `record_invoice_payment`,
  `void_payment_record`, `correct_payment_record`, `update_invoice_details`, `cancel_invoice`, `receive_customer_payment`,
  `save_product`). Each checks the permission, works the numbers out itself, refuses negative stock and overpayment,
  and writes the history in one transaction. Repeating a request with the same key does nothing twice.
* **Payments are never deleted or edited in place.** A wrong receipt is voided (owner only, with a reason) and, if needed,
  replaced by a corrected one that points back to it. A transaction ID (UTR) can be used once. Every issue, edit,
  payment, void, correction and cancellation is written to `invoice_audit` with who, when and what changed.
* Billing permissions are set by the owner per person: Billing, Discounts, Credit entries, Correct invoice details,
  Gallery. The owner alone cancels invoices, voids receipts and changes invoice settings. The app re-reads a signed-in
  person's permissions every 20 seconds, so a change reaches them without signing out.
* Gallery photos are in the **private** bucket `mas-gallery`. A farmer's phone receives short-lived links for
  published photos only (the storage policy checks the photo is published); a hidden photo has no link at all.
* **The Supabase service-role key is not used anywhere.** Only the publishable key is in the app, and it is public by design.
* Staff can never make themselves owner: promotion is not a function the app can call.

## Supabase setup

Project: `ucfxsnquidfjmbytjmrc` (Mumbai region). The app's defaults already point there.

1. **Schema.** The first tables, policies, storage bucket `shop-images` and Realtime settings were applied to the
   project by the migrations named `mahalaxmi_*` and `v2_*` (Supabase → Database → Migrations). The files in
   `supabase/migrations/` are the later, exact changes. Apply them in file-name order if you set up a new project:
   `01 catalogue/photos/reviews/public stock`, `02 save_product and reviews`, `03 staff accounts and settings`,
   `04 catalog_signal`, `05 review_signal`, `06 customers and credit`, `07 gallery and permissions`,
   `08 invoices core`, `09 invoice payments`, `10 invoice reads`, `11 shop location`,
   `12 retire legacy create_sale` (apply 12 last, after the new app version is running).
   A complete baseline for a brand-new project can be produced once with `supabase db dump --linked`.
2. **Authentication → Sign In / Providers → Email.** Turn **Allow new users to sign up OFF**. The owner already
   exists, staff are created by the owner inside the app, and farmers do not need accounts.
3. **Authentication → URL Configuration → Site URL:** the public address of the app.
4. **Realtime** is on by default; the migrations add the tables farmers need to the `supabase_realtime` publication.
5. **Storage** bucket `shop-images` is public for reading; only people with the Products permission can upload.
   Bucket `mas-gallery` is private (migration 07); only people with the Gallery permission can upload or delete.
6. Test the database rules yourself any time: paste `supabase/tests/payments_rollback_test.sql` (invoices, payments,
   dashboards, permissions) into the SQL editor. It runs inside one transaction that always rolls back and prints
   the result as an error message. `billing_rollback_test.sql` is the legacy test from before invoices.

## Run it on a computer

```
pip install -r requirements.txt
reflex run --env prod --single-port --backend-port 8000 --backend-host 0.0.0.0
```

Open http://localhost:8000. Settings come from environment variables (see `.env.example`).

## Deploy (Render, from a phone)

The repository has a `Dockerfile`. Create a **Web Service** on Render from this repository, runtime **Docker**:

* The image builds the JavaScript bundle once. At start `serve.py` points it at your public address
  (Render supplies `RENDER_EXTERNAL_URL`; or set `SITE_URL`) and runs the backend. It fits a 512 MB instance.
* Health check path: `/ping`.
* Environment (all optional except the Google key, which is optional too but needed for the interactive map):

  | Variable | What it is |
  |---|---|
  | `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` | The Supabase project (defaults already point at the shop's project). Never put a service-role key here. |
  | `SITE_URL` | Public address of the app (Render supplies it). |
  | `GOOGLE_MAPS_API_KEY` (or `VITE_GOOGLE_MAPS_API_KEY`) | Browser key for the interactive Google map and address search. Read at start-up and sent to the visitor's browser; never saved in the code. Without it the farmer page shows the plain Google embed and the owner sees a note. |
  | `GOOGLE_MAPS_MAP_ID` | Optional cloud map style id (default `DEMO_MAP_ID`). |
  | `PROFILE_REFRESH_SECONDS` | How often a signed-in person's permissions are re-read (default 20). |
  | `GOOGLE_SITE_VERIFICATION` | Optional. The code Google Search Console gives you ("HTML tag" method; only the `content` value). Added to the home page when the server starts. |
* Free instances sleep after 15 minutes without a visit and take about a minute to wake. A paid instance does not.

## Google Maps setup (once, about 10 minutes)

A Maps browser key is public by nature (every visitor's browser receives it), so **restrict it** or others can run up your bill.

1. Open <https://console.cloud.google.com/>, create a project (for example `mahalaxmi-agro`) and **enable billing** on it
   (Google requires a billing account for Maps; the monthly free credit is more than a village shop will use).
2. **APIs & Services → Library**: enable **Maps JavaScript API** and **Geocoding API**.
3. **APIs & Services → Credentials → Create credentials → API key**. Open the key and set:
   * **Application restrictions → Websites (HTTP referrers)**: add `https://mahalaxmi-agro-shop.onrender.com/*`
     (and your own domain if you add one). Do not leave the key unrestricted.
   * **API restrictions → Restrict key**: tick only *Maps JavaScript API* and *Geocoding API*.
4. In Render: **Environment → Add `GOOGLE_MAPS_API_KEY`** = the key. Save; the service redeploys.
5. Sign in as the owner → **Settings → Shop location**: search the shop, click the map or drag the pin, **Save**.
   Farmers see it at once on **Find our shop**. Check the page: if the map says the key was refused, the referrer
   in step 3 does not match the address you opened.

## Showing up in Google (search)

What the app does by itself (see `mahalaxmi_agro/seo.py`, run by `serve.py` at start-up):
- `robots.txt` lets search engines read the public pages and keeps them out of `/admin`; it names the sitemap.
- `sitemap.xml` lists only the public pages (home, Find our shop, Gallery). Owner pages and the sign-in page are left out and carry a `noindex` tag.
- The home page carries the shop's name, phone and address (schema.org `Store`) so Google can understand it. Only facts the shop gave are used.
- Every page has one preview picture (WhatsApp, Facebook, Google) and a title; the public pages have a description.

What only the owner can do (the app cannot do these):
1. Google Search Console (search.google.com/search-console): add the site as a "URL prefix" property, choose the "HTML tag" method,
   copy the `content` value into Render as `GOOGLE_SITE_VERIFICATION`, redeploy, press Verify, then submit `https://<your-site>/sitemap.xml`.
2. A Google Business Profile for the shop (business.google.com) with the real address and phone. This is what puts the shop on Google Maps and in name searches.
3. Patience: after submitting, Google usually needs days to a few weeks. Searching only "Mahalaxmi" will not work: many shops share that name.
   Search "Mahalaxmi Agro Services Wathar Phata".

Not covered: individual product pages are not in the sitemap (their list is read live from the database), and all product pages share one title.

## Shop location on a phone (what works, what does not)

* **Use my current location** asks the phone's GPS (precise first, then the network position). It needs the phone's Location switched on and the
  browser allowed to use it. The owner is told which of these failed: permission blocked (with the steps to allow it), position not found, or too
  slow (it always answers within 45 seconds, so the button never stays stuck). A fix worse than 150 m is used but flagged. It does not work
  inside an in-app browser that blocks location (open the link in Chrome instead).
* **Search**: with the Google key and a working Google map, Google finds the place. Without a key (or if Google refuses it) the search asks
  OpenStreetMap (Nominatim, India only, one request per button press, the best match) and says so; check the spot with "Open in Google Maps" before
  saving. Pasting `17.1234, 74.5678` or a full Google Maps link into the search box is read directly, no lookup. Short links (`maps.app.goo.gl`) cannot
  be read from a browser, and the owner is told that.
* Nothing is invented: every pin comes from the phone, from OpenStreetMap, or from what the owner typed or pasted.

## Updates ("A new version is ready")

Phones that keep the app open or installed from the browser do not notice a new deploy by themselves. `assets/update.js` (loaded on every page)
asks `/version.json` a few seconds after the page opens, every 10 minutes while it is visible, and when the app is brought back to the front. When the
version differs from the one the page was loaded with, a bar says **"A new version is ready. Update now / Later"**. Nothing reloads by itself, so a
bill that is half written is never lost. **Check for updates** buttons (owner menu, farmer footer) say "You have the latest version" or show the bar.

`serve.py` writes `/version.json` and adds `<meta name="app-version">` to every page when the server starts. The version is the first 10 characters
of `RENDER_GIT_COMMIT` (Render sets it), or a fingerprint of the built files when that is missing. Every deploy therefore announces itself.
See `mahalaxmi_agro/appversion.py`.

## Print from the saved bills

Every saved bill in **Invoices** (and in the recent bills on the Billing screen) has a **Print** button. It opens the bill with `?print=1`; the invoice
screen (`state/invoice_view.py`, `PRINT_WHEN_READY`) waits until the sheet is on screen, drops `?print=1` from the address (so reloading does not print
again) and asks the browser to print, the same A5 layout as the Print button on the bill itself. On a phone the browser's print window also offers Save as PDF.

## Purchase bill when adding a product

On **Add product** (and **Add pack size**) the owner, or staff who may handle purchases, sees an optional **Purchase bill** section: supplier name,
bill number and bill date. When the supplier name is filled, the stock quantity and purchase price above are needed too, and one database call,
`save_product_with_bill`, does everything in one transaction: the product and pack, the supplier (found by name, or created), a purchase bill, the stock
(and batch), the purchase price and the supplier's account (quantity x purchase price). A refusal leaves nothing behind, and the same save sent twice
brings the stock in once. Left empty, the form works as before (stock comes in as opening stock). The migration is
`supabase/migrations/20261209_01_save_product_with_bill.sql`; check it with `supabase/tests/product_bill_rollback_test.sql`.

## WhatsApp invoices (official Meta WhatsApp Business Cloud API)

When a bill is saved the customer gets the invoice **PDF as a WhatsApp document**, from the shop's own WhatsApp Business number, with this message:

```
Dear Customer,

Thank you for purchasing from Mahalaxmi Agro Services!

Your invoice is attached to this message.

Invoice Number: …
Invoice Date: …
Total Amount: ₹…
Paid Amount: ₹…
Balance Amount: ₹…

Thank you for trusting Mahalaxmi Agro Services.

Grow Better... Prosper Together!
```

Everything below is built and tested against a **fake Meta** (see "Tests"). It has **not** been run against the real WhatsApp servers, because that needs the
shop's own Meta account. The first real send is the final test: follow "Set up Meta" and "Check it works", in that order.

### How it works (and where hosting fits)

This shop runs on **Render** (the app) and **Supabase** (database + Edge Functions). Nothing here needs Vercel.

```
phone / browser ──► Render app (Reflex)  builds the invoice PDF
                        │  POST /functions/v1/whatsapp-send   (signed-in person's token, PDF as base64)
                        ▼
              Supabase Edge Function  whatsapp-send ──► database function whatsapp_begin_send   (permission, consent, duplicates)
                        │ holds WHATSAPP_ACCESS_TOKEN             │
                        ▼                                         ▼
              Meta Graph API (upload PDF, send template)     tables whatsapp_messages / whatsapp_events + private PDF copy
                        ▲
Meta ──► Edge Function  whatsapp-webhook (signature checked) ──► status: sent → delivered → read / failed
```

* The **access token never reaches the app, the browser or the database.** It exists only as an Edge Function secret. The Render app has no WhatsApp setting at all.
* The app only asks the function; the function asks the database first: *may this person send this invoice to this number, and was it already sent?* Only then does it talk to Meta.
* Every try is written to `whatsapp_messages` (who, when, number, status, Meta message id, error) and every webhook call to `whatsapp_events`. The PDF that was sent is kept in the
  **private** bucket `whatsapp-invoices` (nobody can read it through the app; there are no public links).

### The rules the system follows

| Rule | How |
|---|---|
| Only a valid number | `+` and country code; a plain 10-digit Indian mobile number (6-9…) becomes `+91…`. Checked in the app, the function and the database. |
| Only with the customer's agreement | A number saved on the customer with **"Use this number for WhatsApp invoices"** ticked is used without asking. Any other number needs the staff member to tick *"The customer agrees to receive invoices on this WhatsApp number"* for that send (recorded as `staff_confirmed`). The function refuses with `consent_required` otherwise. |
| No number | The billing screen shows a warning and the bill is saved without sending; the number can be typed on the bill or later on the invoice page. |
| No duplicates | Every send carries a request id. The same request twice is answered with the first result. A new request for an invoice that is already sent is refused (`already_sent`) unless the person confirmed **Send again**. Automatic sends use a fixed id per invoice (and per payment for receipts). If the server does not answer, the app keeps the same id, so pressing Send again cannot send twice. |
| Nothing resent silently | A later payment can send an updated **payment receipt** (only if the owner switched that on, and only as a receipt). The original invoice is never resent or replaced without a person pressing **Send again**. |
| Retry | A failed send shows its reason in plain words and a **Retry** button. The function itself repeats only what Meta said it did not process (rate limit, 503); after a timeout it never repeats. |
| Who | The owner, and staff with the **Billing** permission. Settings → WhatsApp Integration is owner only. Farmers and other staff are refused by the database. |

Screens: **Customers** (number + agreement), **Billing** (number box, sent/failed line after saving), **Invoice page** ("WhatsApp delivery": number, status
Pending/Sending/Sent/Delivered/Read/Failed, time, message id, error, history; buttons Send invoice on WhatsApp / Send again (asks to confirm) / Change WhatsApp number /
Retry / Refresh status; Download PDF and Print stay), **Settings → WhatsApp Integration** (business number, Phone Number ID, Business Account ID, API version, template
names and language, Test connection, Send test message, automatic invoice / receipt switches; the token field does not exist, it only says where the token lives).

### Set up Meta (once; the owner does this, about an hour plus the wait for template approval)

1. **Meta Business account** at business.facebook.com and a developer app at developers.facebook.com (type *Business*). Add the **WhatsApp** product to the app.
2. **WhatsApp Business Account (WABA)** and the shop's phone number. The number must be able to receive an OTP (SMS or call).
   > **Read this before adding 7774067302.** A number on the Cloud API is used by the API. Depending on how it is added, the WhatsApp / WhatsApp Business **app chat on that
   > number stops** (customers' and farmers' messages then arrive in the API, not on the phone). Meta now allows a number to be used in the app and the API together
   > ("coexistence") for WhatsApp Business app users in supported countries; check Meta's current rules for India before you add the number. The catalogue's
   > "WhatsApp enquiry" buttons open `wa.me/<shop number>`, so farmers' messages would arrive on whatever is behind that number. If you are unsure, first test with a
   > **different** number (Meta also gives a free test number) and move the shop number only when you are sure. Nothing in this app needs the number to be the same.
3. **Phone Number ID and WABA ID**: Meta → WhatsApp → API Setup. Copy both (digits only). They are not secret.
4. **Permanent token**: Business Settings → Users → **System users** → add a system user (Admin) → assign the WhatsApp account and the app → **Generate token** with the permissions
   `whatsapp_business_messaging` and `whatsapp_business_management`, never expires. (The 24-hour token on the API Setup page stops working tomorrow; do not use it for the shop.)
5. **App Secret**: App settings → Basic → App secret (used to check that webhook calls really come from Meta).
6. **Message templates** (WhatsApp Manager → Message templates → Create). WhatsApp only allows a business to start a chat with an **approved template**, which is why the text is
   a template with five blanks. Create both, category **Utility**, language **English** (`en`), header type **Document** (upload any sample PDF), and paste the body exactly.
   The same texts, with a copy button, are in Settings → WhatsApp Integration → Setup guide.

   Name `invoice_pdf_en`, footer `Grow Better... Prosper Together!`:
   ```
   Dear Customer,

   Thank you for purchasing from Mahalaxmi Agro Services!

   Your invoice is attached to this message.

   Invoice Number: {{1}}
   Invoice Date: {{2}}
   Total Amount: ₹{{3}}
   Paid Amount: ₹{{4}}
   Balance Amount: ₹{{5}}

   Thank you for trusting Mahalaxmi Agro Services.
   ```
   Name `payment_receipt_en` (only needed for automatic receipts), same footer:
   ```
   Dear Customer,

   We have received your payment of ₹{{1}} against Invoice {{2}} (Receipt {{3}}).

   Total Amount: ₹{{4}}
   Paid Amount: ₹{{5}}
   Balance Amount: ₹{{6}}

   The updated invoice is attached to this message.

   Thank you for trusting Mahalaxmi Agro Services.
   ```
   Approval usually takes minutes to a day. Until a template shows **Approved**, sending fails with "template not found or not approved".
   Meta may re-categorise a template as Marketing; that costs more per message (see below).
7. **Secrets** (Supabase → Edge Functions → Secrets; type the values yourself, do not paste them anywhere else):

   | Secret | Value |
   |---|---|
   | `WHATSAPP_ACCESS_TOKEN` | the permanent system-user token from step 4 |
   | `WHATSAPP_APP_SECRET` | the App secret from step 5 |
   | `WHATSAPP_VERIFY_TOKEN` | any long random text you make up (used once, in step 8) |

   `SUPABASE_URL` and the service key are provided to Edge Functions by Supabase itself.
8. **Webhook**: Meta → WhatsApp → Configuration → Webhook. Callback URL `https://<project>.supabase.co/functions/v1/whatsapp-webhook` (Settings shows it with a copy button), Verify token =
   `WHATSAPP_VERIFY_TOKEN`, then **subscribe to `messages`**. Without this the status stays on *Sent* and never becomes Delivered / Read.
9. **Both functions must have "Verify JWT" OFF** (Supabase → Edge Functions → each function → Settings), because Meta cannot send a Supabase login. This is safe: `whatsapp-send` checks the
   caller's own token through the database, `whatsapp-webhook` checks Meta's signature. With the CLI: `supabase functions deploy whatsapp-send --no-verify-jwt` and the same for `whatsapp-webhook`.

### Deploy the code

* **Database**: apply `supabase/migrations/20261209_02_whatsapp_invoices.sql` and `20261209_03_whatsapp_status_ref_and_test.sql` (already applied to the shop's project). Check them with
  `supabase/tests/whatsapp_rollback_test.sql` and `whatsapp_status_ref_rollback_test.sql` (each runs in a transaction that rolls back and prints the result).
* **Edge Functions**: `supabase/functions/whatsapp-send` and `whatsapp-webhook` (both import `supabase/functions/_shared/whatsapp.ts`); already deployed to the shop's project. To redeploy:
  `supabase functions deploy whatsapp-send --no-verify-jwt --project-ref ucfxsnquidfjmbytjmrc` (and `whatsapp-webhook`).
* **App (Render)**: nothing to configure. An optional `FUNCTION_TIMEOUT_SECONDS` (default 60) is how long the app waits for the function before showing "no answer".

### Check it works (in this order)

1. Settings → **WhatsApp Integration**: type the shop number, Phone Number ID, Business Account ID → **Save** → **Test connection**. It must say *Connected* (it asked Meta about the number and the two templates).
   A wrong or missing token says so in plain words (`token_invalid` / `token_missing`).
2. Type **your own** number → **Send test message**. Meta's sample "hello_world" arrives. (While the app is in Meta's *development* mode, Meta only delivers to numbers added to the test list.)
3. Add yourself as a customer with your number and the agreement ticked. Make a ₹1 bill. The invoice PDF should arrive; the invoice page should go Sent → Delivered → Read.
4. Only then switch on **Send invoices automatically**. (The switch stays locked until Test connection has succeeded, and is switched off again if the Phone Number ID or a template name changes.)

### Cost

WhatsApp charges per **delivered template message**, by category and country (Utility and Marketing differ; the rates and any free allowance change, see Meta's current price list for India).
One invoice = one message; an automatic payment receipt = another. Failed messages are not charged. This system does not add any other fee. Supabase Edge Function calls are inside the free plan for a shop this size.

### Tests

```
python tests/test_units.py                                  # numbers, request ids, template texts (app = function), error sentences, function call
node --test supabase/functions/tests/whatsapp.test.mjs      # the two Edge Functions against a fake Meta: 30 checks (retries, signatures, statuses, token never logged)
python tests/e2e_whatsapp.py                                # screens + the function rules, with tests/mock_backend.py playing the function and a fake Meta
```
Run the app with `FUNCTION_TIMEOUT_SECONDS=4` for the e2e test (it checks the "no answer" path, which must not send twice).

### Limits and things to know

* **Not run against the real Meta yet.** Expect to adjust a template name, language code or Graph version in Settings on the first real run; the screens explain each error in plain words.
* WhatsApp only lets a business message a customer with an **approved template** unless the customer wrote first within 24 hours; this system always uses the template.
* The Cloud API has no "send once" key. After a timeout the app can not know whether Meta delivered the message, so it never resends by itself: it shows *no answer* and the history; a person decides.
* The PDF is built by the app (the same A5 bill as Download PDF). The function only checks that it is a PDF up to 5 MB.
* Customers' replies to the shop number arrive at Meta's webhook and are **ignored and not stored** by this system. Where they go (the WhatsApp Business app, or nowhere) depends on the number set-up in step 2.
* A customer who blocks the shop number, or whose number is not on WhatsApp, shows **Failed** with a plain reason.
* Data kept: number, status times, Meta message id, error text and the sent PDF (private). No customer message content is stored.

## Tests

```
python tests/test_units.py                       # unit checks, no network (money maths, payment rules, PDF, translations)
python tests/test_seo.py                         # robots.txt, sitemap set-up, noindex, shop details for Google, Search Console tag
python tests/test_update.py                      # app version, version.json, the update checker's texts and where its buttons are
python tests/mock_backend.py 54321 &             # a fake Supabase with obviously fake data
SUPABASE_URL=http://127.0.0.1:54321 PROFILE_REFRESH_SECONDS=2 GOOGLE_MAPS_API_KEY=TESTKEY-not-a-real-key \
  reflex run --env prod --single-port --backend-port 3000 &
python tests/e2e_v3.py        # catalogue, stock, staff, enquiries, reviews, settings (phone-size browser; needs playwright)
python tests/e2e_v5.py        # invoices, payments, PDF, print, share, dashboard, settings, permissions, photo gallery
python tests/e2e_guards.py    # billing guard rails, customers, who may bill
python tests/e2e_maps.py      # Find our shop + Shop location (Google Maps replaced by tests/fake_google_maps.js)
python tests/e2e_bill.py      # product form: purchase bill, supplier, stock, who may, same save twice
python tests/e2e_whatsapp.py  # WhatsApp invoices (start the app with FUNCTION_TIMEOUT_SECONDS=4): settings, customers, billing, invoice page, retries, no duplicates
python tests/e2e_update.py    # 'A new version is ready' bar and Check for updates (the server's /version.json is faked)
# stop the app, start it again WITHOUT GOOGLE_MAPS_API_KEY, then:
python tests/e2e_maps_nokey.py   # also: owner language buttons on a phone, GPS refused/slow/indoors, address search without a key
```

The fake backend refuses a database call whose argument names differ from the real function (as the real database does, with a 404), using
`tests/rpc_signatures.json`, and `test_units.py` checks every `supa.rpc(...)` call in the app against the same file. Refresh the file after changing a database
function: `select proname, pg_get_function_arguments(oid) from pg_proc join pg_namespace n on n.oid = pronamespace where nspname = 'public'`.

The browser test covers: owner adds a product with photos and farmers see it; owner changes stock and price and
farmers update without refreshing; staff changes stock; a photo replacement; farmer and unauthorised staff refused
(through the screens, the REST endpoints and the functions); internet lost and regained; settings, the map pin, the
exact-quantity switch; categories; staff accounts and permissions; enquiries; reviews; billing, credit, payments,
cancelling a bill (all moved into e2e_v5 / e2e_guards). The fake backend is a stand-in. What was checked against the real Supabase project: the database
functions and row-level rules (inside rolled-back transactions that simulate each role, see
`supabase/tests/payments_rollback_test.sql`). What the fake backend cannot prove, and what needs one check on the live
site: real sign-in through Supabase Auth, real Realtime delivery, signed gallery links for visitors, the real Google
Maps script with your key, and the phone's own share sheet.

## Known limits

* Supplier purchase bills and expenses have no screen yet. Add received goods with **Stock → Add**
  (with batch and expiry). The database functions for purchases exist.
* The owner's chart and sales figures start at zero until bills are made.
* A photo uploaded in the product form and then abandoned (tab closed before saving) stays in storage.
* Staff passwords need at least 8 characters.
* **Open WhatsApp chat** (the old button on the invoice page) only opens a chat with the invoice summary; a web link cannot attach a file there.
  To send the PDF itself use **Send invoice on WhatsApp** (needs the Meta set-up above) or **Share PDF** (the phone's share sheet).
  Phones that cannot share files download the PDF instead, then attach it by hand.
* A hidden or deleted gallery photo's link, if a farmer already received it, keeps working for up to 2 hours.
* On Render's free plan the app sleeps after 15 minutes without a visit; the first visit afterwards takes about a minute.
