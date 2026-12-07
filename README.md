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
| `/admin/billing` | Owner, staff with Billing | Counter bill: search, quantity, customer, cash / UPI / bank transfer, part payment. The database prices the bill and takes the stock out. Recent bills. Owner can cancel a bill (stock returns). |
| `/admin/customers` | Owner, staff with Customers or Billing | Customers, what each owes, take a payment (needs the Credit permission). |
| `/admin/inbox` | Owner, staff | Farmer enquiries (call / WhatsApp / mark done), customer reviews (hide / show), alerts. |
| `/admin/staff` | Owner | Create a staff login, choose what each person may do, reset password, switch an account off. |
| `/admin/settings` | Owner | Shop name, phone, address, opening hours, licences, show exact stock quantity to farmers (on/off), shop map pin (use phone GPS), expiry-alert days, categories. |

## How it is kept safe

* The browser only holds a user's own session. **The role is read from the database after sign-in, never from the
  browser.** No screen event can set a role, a permission or a token (checked in `tests/test_units.py`).
* **Row Level Security** in Supabase decides who may read or write each table. Farmers read only published
  products and a view of stock that has no purchase price, margin, supplier or history. The checks run inside the
  database, so a changed or hacked app still cannot get around them.
* Money and stock changes go through database functions (`change_stock`, `create_sale`, `save_product`,
  `record_customer_payment`, `cancel_sale`). Each checks the permission, works the numbers out itself, refuses
  negative stock, and writes the history in one transaction. Repeating a request with the same key does nothing twice.
* **The Supabase service-role key is not used anywhere.** Only the publishable key is in the app, and it is public by design.
* Staff can never make themselves owner: promotion is not a function the app can call.

## Supabase setup

Project: `ucfxsnquidfjmbytjmrc` (Mumbai region). The app's defaults already point there.

1. **Schema.** The first tables, policies, storage bucket `shop-images` and Realtime settings were applied to the
   project by the migrations named `mahalaxmi_*` and `v2_*` (Supabase → Database → Migrations). The files in
   `supabase/migrations/` are the later, exact changes. Apply them in file-name order if you set up a new project:
   `01 catalogue/photos/reviews/public stock`, `02 save_product and reviews`, `03 staff accounts and settings`,
   `04 catalog_signal`, `05 review_signal`, `06 customers and credit`.
   A complete baseline for a brand-new project can be produced once with `supabase db dump --linked`.
2. **Authentication → Sign In / Providers → Email.** Turn **Allow new users to sign up OFF**. The owner already
   exists, staff are created by the owner inside the app, and farmers do not need accounts.
3. **Authentication → URL Configuration → Site URL:** the public address of the app.
4. **Realtime** is on by default; the migrations add the tables farmers need to the `supabase_realtime` publication.
5. **Storage** bucket `shop-images` is public for reading; only people with the Products permission can upload.
6. Test the database rules yourself any time: paste `supabase/tests/billing_rollback_test.sql` into the SQL editor.
   It runs inside one transaction that always rolls back and prints the result as an error message.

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
* Environment (all optional for this shop): `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SITE_URL`.
* Free instances sleep after 15 minutes without a visit and take about a minute to wake. A paid instance does not.

## Tests

```
python tests/test_units.py                       # unit checks, no network
python tests/mock_backend.py 54321 &             # a fake Supabase with obviously fake data
SUPABASE_URL=http://127.0.0.1:54321 reflex run --env prod --single-port --backend-port 3000 &
python tests/e2e_v3.py                           # phone-size browser test (needs playwright)
```

The browser test covers: owner adds a product with photos and farmers see it; owner changes stock and price and
farmers update without refreshing; staff changes stock; a photo replacement; farmer and unauthorised staff refused
(through the screens, the REST endpoints and the functions); internet lost and regained; settings, the map pin, the
exact-quantity switch; categories; staff accounts and permissions; enquiries; reviews; billing, credit, payments,
cancelling a bill. The fake backend is a stand-in. What was checked against the real Supabase project: the database
functions and row-level rules (inside rolled-back transactions that simulate each role, see
`supabase/tests/billing_rollback_test.sql`). What the fake backend cannot prove, and what needs one check on the live
site: real sign-in through Supabase Auth and real Realtime delivery.

## Known limits

* Supplier purchase bills and expenses have no screen yet. Add received goods with **Stock → Add**
  (with batch and expiry). The database functions for purchases exist.
* The owner's chart and sales figures start at zero until bills are made.
* A photo uploaded in the product form and then abandoned (tab closed before saving) stays in storage.
* Staff passwords need at least 8 characters.
