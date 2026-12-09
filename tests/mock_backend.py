"""A stand-in for the shop's Supabase project, ONLY for testing the app on a machine that cannot
reach the real one. All data below is obviously fake and never shipped or loaded in production.

It mimics: Auth (password login by Login ID), the REST API (filters, order, limit), the small set of
RPCs the app calls, Storage uploads, and the Realtime websocket (Phoenix protocol, vsn 2.0.0).
Row access rules are a simplified copy of the real Row Level Security, so the tests can check that
farmers and unauthorised staff are refused.

Run:  python tests/mock_backend.py 54321
Control: POST /__reset, POST /__ws_drop, POST /__ws_block?on=1|0, GET /__db/<table>
"""

from __future__ import annotations

import asyncio
import copy
import json
import os
import re
import sys
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import parse_qsl

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

OWNER_ID = "00000000-0000-0000-0000-0000000000a1"
STAFF_STOCK_ID = "00000000-0000-0000-0000-0000000000c3"
STAFF_PROD_ID = "00000000-0000-0000-0000-0000000000c4"
FARMER_ID = "00000000-0000-0000-0000-0000000000b2"
DOMAIN = "login.mahalaxmi-agro.app"
USERS = {  # email -> (password, user id)
    f"jayvantrao.nevse@{DOMAIN}": ("Test-owner@12345", OWNER_ID),
    f"ravi.kumar@{DOMAIN}": ("staff-pass-1", STAFF_STOCK_ID),
    f"sita.devi@{DOMAIN}": ("staff-pass-2", STAFF_PROD_ID),
    f"farmer.one@{DOMAIN}": ("farmer-pass-1", FARMER_ID),
}
USERS_INITIAL = dict(USERS)
CAT_NAMES = ["Fertilizers", "Water Soluble Fertilizers", "Pesticides", "Insecticides", "Fungicides", "Herbicides", "Seeds",
             "Micronutrients", "Plant Growth Regulators", "Bio Fertilizers", "Bio Pesticides", "Drip Irrigation", "Agricultural Equipment"]
CAT_MR = ["रासायनिक खते", "पाण्यात विरघळणारी खते", "कीडनाशके", "कीटकनाशके", "बुरशीनाशके", "तणनाशके", "बियाणे", "सूक्ष्म अन्नद्रव्ये",
          "वाढ नियंत्रक", "जैविक खते", "जैविक कीडनाशके", "ठिबक सिंचन", "शेती अवजारे"]

GALLERY_CATS = ["Shop Photos", "Fertilizers", "Pesticides", "Seeds", "Agriculture Products", "Farming Activities", "Crop Photos", "New Arrivals",
                "Offers and Events", "Other Photos"]
STATE: dict = {}
SOCKETS: list[dict] = []
BLOCK_WS = {"on": False}
TOKENS: dict[str, str] = {}
REFRESH: dict[str, str] = {}
STORAGE: dict[str, tuple[bytes, str]] = {}
CALLS: list[str] = []
PERM_KEYS = ("products", "stock", "billing", "customers", "purchases", "credit", "gallery", "discount", "edit_invoice")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def reset() -> None:
    STATE.clear()
    USERS.clear()  # passwords changed or accounts created by an earlier run go back to the starting set
    USERS.update(USERS_INITIAL)
    cats = [{"id": f"cat-{i}", "name_en": n, "name_mr": CAT_MR[i], "name_hi": n, "icon": "", "sort_order": i, "is_active": True} for i, n in enumerate(CAT_NAMES)]
    STATE.update(
        categories=cats, brands=[], products=[], product_variants=[], inventory=[], product_costs=[], product_images=[],
        suppliers=[], purchases=[], purchase_items=[], supplier_ledger=[],
        product_reviews=[], product_review_contacts=[], customers=[], sales=[], customer_ledger=[], stock_movements=[], batches=[], enquiries=[], notifications=[],
        catalog_signal=[{"id": 1, "changed_at": now()}],
        gallery_signal=[{"id": 1, "changed_at": now()}],
        gallery_categories=[{"id": f"gcat-{i}", "slug": n.lower().replace(' ', '-'), "name_en": n, "name_mr": n + ' (mr)', "name_hi": n + ' (hi)', "sort_order": (i + 1) * 10,
                             "is_active": True, "is_default": True, "created_at": now(), "updated_at": now()} for i, n in enumerate(GALLERY_CATS)],
        gallery_images=[], invoices=[], invoice_items=[], payment_records=[], invoice_audit=[],
        whatsapp_settings=[{"id": 1, "business_phone": "", "phone_number_id": "", "waba_id": "", "api_version": "v21.0", "invoice_template": "invoice_pdf_en",
                            "receipt_template": "payment_receipt_en", "template_language": "en", "auto_invoice": False, "auto_receipt": False,
                            "connection_status": "not_configured", "connection_detail": "", "connection_checked_at": None}],
        whatsapp_messages=[],
        invoice_settings=[{"id": 1, "shop_name": "MAHALAXMI AGRO SERVICES", "shop_phone": "+91 7774067302", "shop_address": "Wathar Phata, Wathar Ni., Satara",
                           "gstin": "", "gst_enabled": False, "price_includes_tax": True, "invoice_prefix": "MAS", "round_off": True, "payment_details": "",
                           "terms": "", "thank_you": "Thank you for your business!", "signature_label": "Authorized Signature", "updated_at": now()}],
        shop_settings=[{"id": 1, "address": "", "latitude": None, "longitude": None, "place_id": None, "updated_at": now()}],
        settings=[
            {"key": "shop_name_mr", "value": "महालक्ष्मी ॲग्रो सर्व्हिसेस", "is_public": True},
            {"key": "shop_name_en", "value": "Mahalaxmi Agro Services", "is_public": True},
            {"key": "phone", "value": "+91 7774067302", "is_public": True},
            {"key": "whatsapp_number", "value": "917774067302", "is_public": True},
            {"key": "show_public_stock_quantity", "value": False, "is_public": False},
        ],
        profiles=[
            {"id": OWNER_ID, "role": "owner", "full_name": "Jayvantrao Nevse", "is_active": True},
            {"id": STAFF_STOCK_ID, "role": "staff", "full_name": "Ravi Kumar", "is_active": True},
            {"id": STAFF_PROD_ID, "role": "staff", "full_name": "Sita Devi", "is_active": True},
            {"id": FARMER_ID, "role": "farmer", "full_name": "", "is_active": True},
        ],
        staff=[
            {"user_id": STAFF_STOCK_ID, "can_products": False, "can_stock": True, "can_billing": False, "can_customers": False, "can_purchases": False, "can_credit": False,
             "can_gallery": False, "can_discount": False, "can_edit_invoice": False},
            {"user_id": STAFF_PROD_ID, "can_products": True, "can_stock": False, "can_billing": False, "can_customers": False, "can_purchases": False, "can_credit": False,
             "can_gallery": False, "can_discount": False, "can_edit_invoice": False},
        ],
    )


reset()


# --------------------------------------------------------------------------- roles
def who(request: Request) -> dict:
    auth = request.headers.get("authorization", "")
    uid = TOKENS.get(auth.removeprefix("Bearer ").strip())
    prof = next((p for p in STATE["profiles"] if p["id"] == uid), None) if uid else None
    perms = next((s for s in STATE["staff"] if s["user_id"] == uid), {}) if uid else {}
    active = bool(prof and prof.get("is_active"))
    role = prof["role"] if active else "anon"
    return {"uid": uid, "role": role, "perms": perms,
            "owner": role == "owner", "team": role in ("owner", "staff")}


def has_perm(w: dict, perm: str) -> bool:
    return w["owner"] or (w["role"] == "staff" and bool(w["perms"].get(f"can_{perm}")))


def err(message: str, status: int = 400, code: str = "P0001") -> JSONResponse:
    return JSONResponse({"code": code, "message": message}, status_code=status)


# --------------------------------------------------------------------------- derived views
def public_quantity_on() -> bool:
    return any(s["key"] == "show_public_stock_quantity" and s["value"] is True for s in STATE["settings"])


def qty_of(variant_id: str) -> float:
    inv = next((i for i in STATE["inventory"] if i["variant_id"] == variant_id), None)
    return float(inv["quantity"]) if inv else 0.0


def public_stock() -> list[dict]:
    out = []
    for v in STATE["product_variants"]:
        q = qty_of(v["id"])
        status = "out" if q <= 0 else ("low" if q <= float(v["min_stock"]) else "in")
        out.append({"variant_id": v["id"], "status": status, "quantity": q if public_quantity_on() else None, "updated_at": now()})
    return out


def rating_summary(pid: str):
    rs = [r for r in STATE["product_reviews"] if r["product_id"] == pid and r["status"] == "published"]
    if not rs:
        return None, 0
    return round(sum(r["rating"] for r in rs) / len(rs), 1), len(rs)


def catalog_view() -> list[dict]:
    rows = []
    ps = {p["variant_id"]: p for p in public_stock()}
    for v in STATE["product_variants"]:
        p = next((x for x in STATE["products"] if x["id"] == v["product_id"]), None)
        if not p or not p["is_published"] or p.get("archived_at") or not v["is_active"]:
            continue
        c = next((x for x in STATE["categories"] if x["id"] == p["category_id"]), None)
        if not c or not c["is_active"]:
            continue
        b = next((x for x in STATE["brands"] if x["id"] == p.get("brand_id")), None)
        avg, n = rating_summary(p["id"])
        final = round(float(v["selling_price"]) * (1 - float(v["discount_percent"]) / 100), 2)
        s = ps[v["id"]]
        rows.append({
            "variant_id": v["id"], "product_id": p["id"], "name": p["name"], "name_mr": p["name_mr"], "name_hi": p["name_hi"],
            "description": p["description"], "description_mr": p["description_mr"], "description_hi": p["description_hi"],
            "usage_info": p["usage_info"], "image_path": p.get("image_path"), "gst_rate": p["gst_rate"], "is_featured": p["is_featured"],
            "offer_text": p["offer_text"], "created_at": p["created_at"], "category_id": c["id"], "category_en": c["name_en"],
            "category_mr": c["name_mr"], "category_hi": c["name_hi"], "brand": b["name"] if b else None, "label": v["label"],
            "unit": v["unit"], "mrp": v["mrp"], "selling_price": v["selling_price"], "discount_percent": v["discount_percent"],
            "final_price": final, "quantity": s["quantity"], "stock_status": s["status"], "stock_updated_at": s["updated_at"],
            "subcategory": p["subcategory"], "owner_rating": p.get("owner_rating"), "owner_rating_count": p.get("owner_rating_count", 0),
            "avg_rating": avg, "review_count": n, "sku": v["sku"], "product_updated_at": p["updated_at"],
        })
    return rows


ANON_TABLES = {"catalog_view", "categories", "settings", "product_images", "product_reviews", "catalog_signal", "public_stock", "brands", "shop_settings", "gallery_signal", "gallery_categories", "gallery_images"}


def table_rows(name: str, w: dict) -> list[dict] | None:
    """Rows this caller may see (None = no access at all)."""
    if name == "catalog_view":
        return catalog_view()
    if name == "public_stock":
        return public_stock()
    if name not in STATE:
        return None
    rows = STATE[name]
    if name in ("gallery_categories", "gallery_images"):
        if has_perm(w, "gallery"):
            return rows
        if name == "gallery_categories":
            return [r for r in rows if r["is_active"]]
        live = {c["id"] for c in STATE["gallery_categories"] if c["is_active"]}
        return [r for r in rows if r["is_published"] and r["category_id"] in live]
    if name in ("invoices", "invoice_items", "payment_records", "invoice_audit", "invoice_settings"):
        return rows if has_perm(w, "billing") else []
    if name in ("suppliers", "purchases", "purchase_items", "supplier_ledger"):
        return rows if has_perm(w, "purchases") else []
    if name in ("customers", "sales", "customer_ledger"):
        ok = w["team"] and (has_perm(w, "billing") or has_perm(w, "customers") or has_perm(w, "credit"))
        return rows if ok else []
    if w["team"]:
        if name in ("product_costs",) and not has_perm(w, "purchases"):
            return []
        if name in ("product_review_contacts",):
            return rows
        if name == "profiles" and not w["owner"]:
            return [r for r in rows if r["id"] == w["uid"]]
        if name == "staff" and not w["owner"]:
            return [r for r in rows if r["user_id"] == w["uid"]]
        return rows
    if name == "profiles":
        return [r for r in rows if r["id"] == w["uid"]] if w["uid"] else []
    if name not in ANON_TABLES:
        return []
    if name == "categories":
        return [r for r in rows if r["is_active"]]
    if name == "settings":
        return [r for r in rows if r["is_public"]]
    if name == "product_images":
        pub = {p["id"] for p in STATE["products"] if p["is_published"] and not p.get("archived_at")}
        return [r for r in rows if r["product_id"] in pub]
    if name == "product_reviews":
        return [r for r in rows if r["status"] == "published"]
    return rows


def match(row: dict, key: str, cond: str) -> bool:
    op, _, val = cond.partition(".")
    cur = row.get(key)
    if op == "eq":
        return str(cur).lower() == val.lower() if isinstance(cur, bool) else str(cur) == val
    if op == "neq":
        return str(cur) != val
    if op == "not":
        return not match(row, key, val)
    if op == "is":
        return (cur is None) if val == "null" else (str(cur).lower() == val)
    if op == "in":
        return str(cur) in [x.strip('"') for x in val.strip("()").split(",")]
    if op in ("gt", "gte", "lt", "lte"):
        try:
            a, b = float(cur), float(val)
        except (TypeError, ValueError):
            a, b = str(cur), val
        return {"gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}[op]
    if op in ("ilike", "like"):
        return re.fullmatch(re.escape(val).replace("%", ".*").replace(r"\*", ".*"), str(cur or ""), re.I) is not None
    return True


def query_rows(rows: list[dict], params: dict) -> list[dict]:
    out = list(rows)
    for key, cond in params.items():
        if key in ("select", "order", "limit", "offset"):
            continue
        out = [r for r in out if match(r, key, cond)]
    for part in reversed([p for p in params.get("order", "").split(",") if p]):
        col, _, direction = part.partition(".")
        out.sort(key=lambda r: (r.get(col) is None, r.get(col)), reverse=direction.startswith("desc"))
    off, lim = int(params.get("offset", 0)), int(params.get("limit", 1000))
    out = out[off: off + lim]
    sel = params.get("select", "*")
    if sel != "*":
        cols = [c.strip() for c in sel.split(",") if "(" not in c]
        out = [{c: r.get(c) for c in cols} for r in out]
    return copy.deepcopy(out)


# --------------------------------------------------------------------------- realtime
async def emit(table: str, kind: str = "UPDATE", record: dict | None = None) -> None:
    """Tell every connected socket subscribed to `table` (anon-visible tables only get a hint)."""
    dead = []
    for s in SOCKETS:
        ids = [b["id"] for b in s["bindings"] if b["table"] == table]
        if not ids:
            continue
        msg = [s["join_ref"], None, s["topic"], "postgres_changes",
               {"ids": ids, "data": {"schema": "public", "table": table, "commit_timestamp": now(), "type": kind,
                                    "columns": [], "record": record or {}, "old_record": {}, "errors": None}}]
        try:
            await s["ws"].send_text(json.dumps(msg))
        except Exception:  # noqa: BLE001
            dead.append(s)
    for s in dead:
        if s in SOCKETS:
            SOCKETS.remove(s)


async def realtime(ws: WebSocket) -> None:
    if BLOCK_WS["on"]:
        await ws.close(code=1013)
        return
    await ws.accept()
    sock = {"ws": ws, "bindings": [], "join_ref": None, "topic": ""}
    SOCKETS.append(sock)
    try:
        while True:
            raw = await ws.receive_text()
            join_ref, ref, topic, event, payload = json.loads(raw)
            if event == "heartbeat":
                await ws.send_text(json.dumps([None, ref, "phoenix", "phx_reply", {"status": "ok", "response": {}}]))
            elif event == "phx_join":
                filters = (payload.get("config") or {}).get("postgres_changes") or []
                sock.update(join_ref=join_ref, topic=topic, bindings=[{"id": i + 1, **f} for i, f in enumerate(filters)])
                resp = {"postgres_changes": [{"id": b["id"], **{k: v for k, v in b.items() if k != "id"}} for b in sock["bindings"]]}
                await ws.send_text(json.dumps([join_ref, ref, topic, "phx_reply", {"status": "ok", "response": resp}]))
                await ws.send_text(json.dumps([join_ref, None, topic, "system", {"message": "Subscribed to PostgreSQL", "status": "ok", "extension": "postgres_changes", "channel": topic}]))
            elif event == "phx_leave":
                await ws.send_text(json.dumps([join_ref, ref, topic, "phx_reply", {"status": "ok", "response": {}}]))
    except (WebSocketDisconnect, Exception):  # noqa: BLE001
        pass
    finally:
        if sock in SOCKETS:
            SOCKETS.remove(sock)


# --------------------------------------------------------------------------- auth
def session_for(uid: str, email: str) -> dict:
    at, rt = f"at-{uuid.uuid4().hex}", f"rt-{uuid.uuid4().hex}"
    TOKENS[at] = uid
    REFRESH[rt] = uid
    return {"access_token": at, "refresh_token": rt, "expires_in": 3600, "expires_at": int(time.time()) + 3600,
            "token_type": "bearer", "user": {"id": uid, "email": email}}


async def auth_token(request: Request) -> Response:
    body = await request.json()
    if request.query_params.get("grant_type") == "password":
        email = str(body.get("email", "")).lower()
        pw, uid = USERS.get(email, (None, None))
        if pw is None or pw != body.get("password"):
            return JSONResponse({"code": 400, "error_code": "invalid_credentials", "msg": "Invalid login credentials"}, status_code=400)
        return JSONResponse(session_for(uid, email))
    uid = REFRESH.get(str(body.get("refresh_token")))
    if not uid:
        return JSONResponse({"code": 400, "error_code": "refresh_token_not_found", "msg": "Invalid Refresh Token"}, status_code=400)
    email = next(e for e, (_, u) in USERS.items() if u == uid)
    return JSONResponse(session_for(uid, email))


async def auth_user(request: Request) -> Response:
    w = who(request)
    if not w["uid"]:
        return JSONResponse({"msg": "bad"}, status_code=401)
    body = await request.json()
    email = next(e for e, (_, u) in USERS.items() if u == w["uid"])
    USERS[email] = (body.get("password", USERS[email][0]), w["uid"])
    return JSONResponse({"id": w["uid"]})


# --------------------------------------------------------------------------- REST
WRITE_PERM = {"products": "products", "product_variants": "products", "product_images": "products", "categories": "products",
              "brands": "products", "gallery_images": "gallery", "gallery_categories": "gallery", "settings": None, "enquiries": None, "product_reviews": None}


async def rest(request: Request) -> Response:
    table = request.path_params["table"]
    w = who(request)
    params = dict(parse_qsl(request.url.query))
    CALLS.append(f"{request.method} {table}")
    if request.method == "GET":
        rows = table_rows(table, w)
        if rows is None:
            return err("not found", 404, "42P01")
        return JSONResponse(query_rows(rows, params))
    if table not in STATE:
        return err("not found", 404, "42P01")
    need = WRITE_PERM.get(table, "__none__")
    allowed = w["owner"] if need is None else (has_perm(w, need) if need != "__none__" else False)
    if table == "enquiries" and w["team"]:
        allowed = True
    if table == "customers" and request.method == "POST":
        allowed = has_perm(w, "customers") or has_perm(w, "billing")
    if table == "product_reviews":
        allowed = has_perm(w, "products")
    if not allowed:
        return err("permission denied", 403, "42501") if request.method != "PATCH" else JSONResponse([])
    if request.method == "POST":
        body = await request.json()
        rows = body if isinstance(body, list) else [body]
        for r in rows:
            r.setdefault("id", str(uuid.uuid4()))
            if table == "customers":
                r.setdefault("is_active", True)
                r.setdefault("customer_code", f"C{len(STATE['customers']) + 1:04d}")
                r.setdefault("whatsapp_number", None)
                r.setdefault("whatsapp_consent", False)
            if table == "gallery_images":
                r.setdefault("title", ""); r.setdefault("description", ""); r.setdefault("display_order", 0); r.setdefault("is_published", False)
                r.setdefault("is_featured", False); r.setdefault("created_at", now()); r["updated_at"] = now(); r["uploaded_by"] = w["uid"]
                if any(x["storage_path"] == r.get("storage_path") for x in STATE[table]):
                    return err("duplicate key value violates unique constraint", 409, "23505")
            if table == "gallery_categories":
                r.setdefault("is_active", True); r.setdefault("is_default", False); r.setdefault("sort_order", 100); r.setdefault("created_at", now()); r["updated_at"] = now()
            if table == "categories":  # column defaults of the real table
                r.setdefault("is_active", True)
                r.setdefault("icon", "package")
                r.setdefault("sort_order", 100)
            STATE[table].append(r)
        await emit(table, "INSERT")
        if table.startswith("gallery_"):
            await bump_gallery()
        return JSONResponse(rows, status_code=201)
    if request.method == "PATCH":
        body = await request.json()
        changed = []
        for r in STATE[table]:
            if all(match(r, k, c) for k, c in params.items() if k not in ("select",)):
                r.update(body)
                changed.append(r)
        await signal_if_hidden(table, changed, body)
        if table.startswith("gallery_"):
            for r in changed:
                r["updated_at"] = now()
            await bump_gallery()
        await emit(table, "UPDATE")
        return JSONResponse(copy.deepcopy(changed))
    if request.method == "DELETE":
        gone = [r for r in STATE[table] if all(match(r, k, c) for k, c in params.items() if k != "select")]
        if table == "gallery_categories" and any(i["category_id"] == r["id"] for r in gone for i in STATE["gallery_images"]):
            return err("update or delete on table violates foreign key constraint", 409, "23503")
        STATE[table] = [r for r in STATE[table] if r not in gone]
        await emit(table, "DELETE")
        if table.startswith("gallery_"):
            await bump_gallery()
        return JSONResponse(gone)
    return err("unsupported", 405)


async def signal_if_hidden(table: str, rows: list, body: dict) -> None:
    if (table == "products" and ("is_published" in body or "archived_at" in body)) or (table == "categories" and "is_active" in body) or (
            table == "product_reviews" and "status" in body):
        STATE["catalog_signal"][0]["changed_at"] = now()
        await emit("catalog_signal", "UPDATE")


# --------------------------------------------------------------------------- RPC
def push_movement(v_id: str, change: float, after: float, kind: str, note: str, uid: str | None, request_id: str | None = None) -> None:
    STATE["stock_movements"].append({"id": len(STATE["stock_movements"]) + 1, "variant_id": v_id, "movement_type": kind,
                                     "quantity_change": change, "balance_after": after, "note": note, "created_by": uid,
                                     "created_at": now(), "request_id": request_id})


async def set_qty(v_id: str, new: float) -> None:
    inv = next((i for i in STATE["inventory"] if i["variant_id"] == v_id), None)
    if inv is None:
        inv = {"variant_id": v_id, "quantity": 0}
        STATE["inventory"].append(inv)
    inv["quantity"] = new
    inv["updated_at"] = now()
    await emit("public_stock", "UPDATE")
    await emit("inventory", "UPDATE")


async def rpc_change_stock(w: dict, a: dict) -> Response:
    if not has_perm(w, "stock"):
        return err("permission_denied: stock", 403, "42501")
    v_id, mode = a["p_variant_id"], a["p_mode"]
    q = float(a["p_quantity"])
    if mode not in ("in", "out", "set"):
        return err("invalid_mode")
    if q < 0 or (mode in ("in", "out") and q == 0):
        return err("invalid_quantity")
    if mode == "set" and len((a.get("p_note") or "").strip()) < 3:
        return err("reason_required")
    if a.get("p_expiry_date") and a["p_expiry_date"] < now()[:10]:
        return err("expiry_in_past")
    rid = a.get("p_request_id")
    if rid:
        prev = next((m for m in STATE["stock_movements"] if m.get("request_id") == rid), None)
        if prev:
            return JSONResponse({"quantity_after": prev["balance_after"], "duplicate": True})
    if not any(i["variant_id"] == v_id for i in STATE["inventory"]):
        return err("variant_not_found")
    cur = qty_of(v_id)
    new = cur + q if mode == "in" else (cur - q if mode == "out" else q)
    if new < 0:
        return err("insufficient_stock")
    if mode == "set" and new == cur:
        return err("no_change")
    if mode == "in" and (a.get("p_batch_no") or a.get("p_expiry_date")):
        STATE["batches"].append({"id": str(uuid.uuid4()), "variant_id": v_id, "batch_no": a.get("p_batch_no") or "EXP-" + a["p_expiry_date"].replace("-", "")[2:],
                                 "mfg_date": a.get("p_mfg_date"), "expiry_date": a.get("p_expiry_date"), "quantity_remaining": q})
    await set_qty(v_id, new)
    push_movement(v_id, new - cur, new, {"in": "stock_in", "out": "stock_out", "set": "adjustment"}[mode], a.get("p_note") or "", w["uid"], rid)
    return JSONResponse({"quantity_before": cur, "quantity_after": new, "duplicate": False})


def num(x, default=None):
    try:
        return float(str(x).strip()) if str(x).strip() != "" else default
    except ValueError:
        return default


async def rpc_save_product(w: dict, args: dict) -> Response:
    a = args["p"]  # the database function has one argument, p (jsonb)
    if not has_perm(w, "products"):
        return err("permission_denied: products", 403, "42501")
    name = str(a.get("name", "")).strip()
    if not name:
        return err("name_required")
    if not a.get("category_id"):
        return err("category_required")
    label = str(a.get("pack_size", "")).strip()
    if not label:
        return err("pack_size_required")
    sell, mrp = num(a.get("selling_price")), num(a.get("mrp"), 0.0)
    if sell is None:
        return err("selling_price_required")
    if mrp and sell > mrp:
        return err("selling_above_mrp")
    if "purchase_price" in a and a["purchase_price"] not in ("", None) and not has_perm(w, "purchases"):
        return err("permission_denied: purchases", 403, "42501")
    if "owner_rating" in a and not w["owner"]:
        return err("permission_denied: owner_rating", 403, "42501")
    if a.get("adjust_stock") and not has_perm(w, "stock"):
        return err("permission_denied: stock", 403, "42501")
    images = a.get("images") or []
    pid = a.get("product_id") or str(uuid.uuid4())
    for img in images:
        if not re.fullmatch(r"products/[A-Za-z0-9._-]+", img) or not img.startswith(f"products/{pid}-"):
            return err("invalid_image_path")
    if a.get("publish") and not images:
        return err("photo_required")
    prod = next((p for p in STATE["products"] if p["id"] == pid), None)
    created = prod is None
    brand_id = None
    if str(a.get("brand", "")).strip():
        b = next((b for b in STATE["brands"] if b["name"].lower() == a["brand"].strip().lower()), None)
        if not b:
            b = {"id": str(uuid.uuid4()), "name": a["brand"].strip(), "is_active": True}
            STATE["brands"].append(b)
        brand_id = b["id"]
    fields = dict(category_id=a["category_id"], brand_id=brand_id, name=name, name_mr=a.get("name_mr", ""), name_hi=a.get("name_hi", ""),
                  description=a.get("description", ""), description_mr="", description_hi="", usage_info=a.get("usage_info", ""),
                  subcategory=a.get("subcategory", ""), gst_rate=num(a.get("gst_rate"), 0), is_featured=bool(a.get("is_featured")),
                  offer_text=a.get("offer_text", ""), updated_at=now())
    if w["owner"] and "owner_rating" in a:
        fields["owner_rating"] = num(a.get("owner_rating"))
        fields["owner_rating_count"] = int(num(a.get("owner_rating_count"), 0) or 0)
    if created:
        prod = {"id": pid, "is_published": False, "archived_at": None, "created_at": now(), "image_path": None, "hsn_code": "",
                "owner_rating": None, "owner_rating_count": 0, **fields}
        STATE["products"].append(prod)
    else:
        prod.update(fields)
    v = next((x for x in STATE["product_variants"] if x["id"] == a.get("variant_id")), None) or next(
        (x for x in STATE["product_variants"] if x["product_id"] == pid and x["label"] == label), None)
    vfields = dict(label=label, unit=a.get("unit") or "piece", sku=a.get("sku") or None, barcode=a.get("barcode") or None, mrp=mrp,
                   selling_price=sell, discount_percent=num(a.get("discount_percent"), 0.0), min_stock=num(a.get("min_stock"), 0.0), is_active=True)
    new_variant = v is None
    if new_variant:
        v = {"id": str(uuid.uuid4()), "product_id": pid, "sort_order": 0, "created_at": now(), **vfields}
        STATE["product_variants"].append(v)
    else:
        v.update(vfields)
    if num(a.get("purchase_price")) is not None:
        STATE["product_costs"] = [c for c in STATE["product_costs"] if c["variant_id"] != v["id"]] + [{"variant_id": v["id"], "purchase_price": num(a["purchase_price"])}]
    qty = num(a.get("quantity"))
    if new_variant:
        if qty and qty > 0:
            await set_qty(v["id"], qty)
            push_movement(v["id"], qty, qty, "opening", "Opening stock", w["uid"])
        else:
            await set_qty(v["id"], 0)
    elif qty is not None and a.get("adjust_stock"):
        if not has_perm(w, "stock"):
            return err("permission_denied: stock", 403, "42501")
        cur = qty_of(v["id"])
        if qty != cur:
            await set_qty(v["id"], qty)
            push_movement(v["id"], qty - cur, qty, "adjustment", a.get("stock_note") or "", w["uid"])
    removed = [i["path"] for i in STATE["product_images"] if i["product_id"] == pid and i["path"] not in images]
    STATE["product_images"] = [i for i in STATE["product_images"] if not (i["product_id"] == pid and i["path"] in removed)]
    for n, path in enumerate(images, 1):
        row = next((i for i in STATE["product_images"] if i["path"] == path), None)
        if row:
            row["sort_order"] = n
        else:
            STATE["product_images"].append({"id": str(uuid.uuid4()), "product_id": pid, "path": path, "sort_order": n})
    if "images" in a:
        prod["image_path"] = images[0] if images else None
    was = prod["is_published"]
    prod["is_published"] = bool(a["publish"]) if "publish" in a else was
    if was and not prod["is_published"]:
        STATE["catalog_signal"][0]["changed_at"] = now()
        await emit("catalog_signal", "UPDATE")
    for t in ("products", "product_variants", "product_images"):
        await emit(t, "UPDATE")
    final = round(sell * (1 - (num(a.get("discount_percent"), 0.0)) / 100), 2)
    return JSONResponse({"product_id": pid, "variant_id": v["id"], "created": created, "published": prod["is_published"], "final_price": final, "removed_paths": removed})


async def rpc_save_product_with_bill(w: dict, args: dict) -> Response:
    """Same checks and order as public.save_product_with_bill: everything is checked before anything is written,
    because the database does it all in one transaction (a refusal leaves no product, supplier or stock behind)."""
    a = args["p"]
    if not has_perm(w, "products"):
        return err("permission_denied: products", 403, "42501")
    if not has_perm(w, "purchases"):
        return err("permission_denied: purchases", 403, "42501")
    supplier = str(a.get("supplier_name") or "").strip()
    if not 1 <= len(supplier) <= 120:
        return err("supplier_required")
    bill = str(a.get("bill_no") or "").strip() or None
    if bill and len(bill) > 60:
        return err("invalid_bill_no")
    today = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).date().isoformat()
    bill_date = a.get("bill_date") or today
    if bill_date > today:
        return err("bill_date_in_future")
    qty, cost = num(a.get("quantity")), num(a.get("purchase_price"))
    if qty is None or qty <= 0:
        return err("bill_quantity_required")
    if cost is None or cost <= 0:
        return err("bill_price_required")
    mfg, exp = a.get("mfg_date") or None, a.get("expiry_date") or None
    if mfg and exp and mfg > exp:
        return err("mfg_after_expiry")
    batch = str(a.get("batch_no") or "").strip() or None
    if mfg and not batch and not exp:
        batch = "MFG-" + mfg.replace("-", "")[2:]
    if exp and exp < today:
        return err("expiry_in_past")
    rid = a.get("request_id")
    note = f"product-form:{rid}" if rid else ""
    if rid:
        dup = next((p for p in STATE["purchases"] if p["note"] == note), None)
        if dup:
            return JSONResponse({"duplicate": True, "purchase_id": dup["id"], "removed_paths": []})
    rest = {k: v for k, v in a.items() if k not in ("quantity", "adjust_stock", "stock_note", "batch_no", "mfg_date", "expiry_date",
                                                    "supplier_name", "bill_no", "bill_date")}
    saved = await rpc_save_product(w, {"p": rest})
    if saved.status_code != 200:
        return saved
    res = json.loads(saved.body)
    vid = res["variant_id"]
    sup = next((s for s in STATE["suppliers"] if s["is_active"] and s["name"].strip().lower() == supplier.lower()), None)
    if sup is None:
        sup = {"id": str(uuid.uuid4()), "name": supplier, "phone": None, "gstin": None, "address": "", "is_active": True, "created_at": now()}
        STATE["suppliers"].append(sup)
    pu = {"id": str(uuid.uuid4()), "supplier_id": sup["id"], "kind": "purchase", "invoice_no": bill, "purchase_date": bill_date,
          "subtotal": round(qty * cost, 2), "gst_total": 0, "total": round(qty * cost, 2), "status": "confirmed", "note": note,
          "created_by": w["uid"], "confirmed_at": now(), "created_at": now()}
    STATE["purchases"].append(pu)
    STATE["purchase_items"].append({"id": str(uuid.uuid4()), "purchase_id": pu["id"], "variant_id": vid, "quantity": qty, "unit_cost": cost,
                                    "gst_rate": 0, "line_total": round(qty * cost, 2), "batch_no": batch, "mfg_date": mfg, "expiry_date": exp})
    if batch or exp:
        STATE["batches"].append({"id": str(uuid.uuid4()), "variant_id": vid, "batch_no": batch or "EXP-" + exp.replace("-", "")[2:],
                                 "mfg_date": mfg, "expiry_date": exp, "quantity_remaining": qty})
    cur = qty_of(vid)
    await set_qty(vid, cur + qty)
    push_movement(vid, qty, cur + qty, "purchase", bill or "", w["uid"])
    STATE["product_costs"] = [c for c in STATE["product_costs"] if c["variant_id"] != vid] + [{"variant_id": vid, "purchase_price": cost}]
    STATE["supplier_ledger"].append({"id": str(uuid.uuid4()), "supplier_id": sup["id"], "entry_type": "purchase", "amount": round(qty * cost, 2),
                                     "purchase_id": pu["id"], "note": bill or "", "created_by": w["uid"], "created_at": now()})
    res.update(purchase_id=pu["id"], supplier_id=sup["id"], bill_total=round(qty * cost, 2))
    return JSONResponse(res)


async def rpc_set_published(w: dict, a: dict) -> Response:
    if not has_perm(w, "products"):
        return err("permission_denied: products", 403, "42501")
    p = next((x for x in STATE["products"] if x["id"] == a["p_product_id"]), None)
    if not p:
        return err("item_not_found")
    if a["p_publish"] and not p.get("image_path"):
        return err("photo_required")
    p["is_published"] = bool(a["p_publish"])
    STATE["catalog_signal"][0]["changed_at"] = now()
    await emit("catalog_signal", "UPDATE")
    await emit("products", "UPDATE")
    return JSONResponse(None)


async def rpc_submit_review(w: dict, a: dict) -> Response:
    phone = re.sub(r"\D", "", str(a.get("p_phone", "")))
    if not re.fullmatch(r"[6-9]\d{9}", phone):
        return err("invalid_phone")
    if not 1 <= int(a.get("p_rating", 0)) <= 5:
        return err("invalid_rating")
    if any(c["product_id"] == a["p_product_id"] and c["phone"] == phone for c in STATE["product_review_contacts"]):
        return err("already_reviewed")
    rid = str(uuid.uuid4())
    STATE["product_reviews"].append({"id": rid, "product_id": a["p_product_id"], "reviewer_name": a["p_name"], "rating": int(a["p_rating"]),
                                     "comment": a.get("p_comment", ""), "verified_purchase": False, "status": "published", "created_at": now()})
    STATE["product_review_contacts"].append({"review_id": rid, "product_id": a["p_product_id"], "phone": phone})
    await emit("product_reviews", "INSERT")
    return JSONResponse(rid)


async def rpc_submit_enquiry(w: dict, a: dict) -> Response:
    phone = re.sub(r"\D", "", str(a.get("p_phone", "")))
    if not re.fullmatch(r"[6-9]\d{9}", phone):
        return err("invalid_phone")
    row = {"id": str(uuid.uuid4()), "customer_name": a["p_name"], "phone": phone, "product_id": a.get("p_product_id"),
           "variant_id": a.get("p_variant_id"), "message": a.get("p_message", ""), "status": "new", "created_at": now()}
    STATE["enquiries"].append(row)
    return JSONResponse(row["id"])


async def rpc_list_team(w: dict, a: dict) -> Response:
    if not w["team"]:
        return err("permission_denied", 403, "42501")
    out = []
    for p in STATE["profiles"]:
        if p["role"] not in ("owner", "staff"):
            continue
        s = next((x for x in STATE["staff"] if x["user_id"] == p["id"]), {})
        email = next((e for e, (_, u) in USERS.items() if u == p["id"]), "")
        base = {"user_id": p["id"], "full_name": p["full_name"], "login_id": email.split("@")[0].replace(".", " ") if w["owner"] else "",
                "role": p["role"], "is_active": p["is_active"]}
        for k in PERM_KEYS:
            base[f"can_{k}"] = bool(s.get(f"can_{k}")) if w["owner"] else False
        out.append(base)
    return JSONResponse(out)


def slug_of(login_id: str) -> str:
    return re.sub(r"[^a-z0-9._-]", "", re.sub(r"\s+", ".", login_id.strip().lower())).strip(".")


async def rpc_create_staff(w: dict, a: dict) -> Response:
    if not w["owner"]:
        return err("permission_denied: owner only", 403, "42501")
    if "@" in (a.get("p_login_id") or ""):
        return err("invalid_login_id")
    slug = slug_of(a.get("p_login_id") or "")
    if not 3 <= len(slug) <= 40:
        return err("invalid_login_id")
    if not 8 <= len(a.get("p_password") or "") <= 72:
        return err("weak_password")
    name = (a.get("p_full_name") or "").strip()
    if not 2 <= len(name) <= 120:
        return err("invalid_name")
    email = f"{slug}@{DOMAIN}"
    if email in USERS:
        return err("login_id_taken")
    uid = str(uuid.uuid4())
    USERS[email] = (a["p_password"], uid)
    perms = a.get("p_perms") or {}
    STATE["profiles"].append({"id": uid, "role": "staff", "full_name": name, "is_active": True})
    STATE["staff"].append({"user_id": uid, **{f"can_{k}": bool(perms.get(k)) for k in PERM_KEYS}})
    return JSONResponse(uid)


async def rpc_set_staff_permissions(w: dict, a: dict) -> Response:
    if not w["owner"]:
        return err("permission_denied: owner only", 403, "42501")
    row = next((s for s in STATE["staff"] if s["user_id"] == a["p_user_id"]), None)
    if not row:
        return err("staff_not_found")
    for k, v in (a.get("p_perms") or {}).items():
        if k in PERM_KEYS:
            row[f"can_{k}"] = bool(v)
    return JSONResponse(None)


async def rpc_set_staff_active(w: dict, a: dict) -> Response:
    if not w["owner"]:
        return err("permission_denied: owner only", 403, "42501")
    p = next((p for p in STATE["profiles"] if p["id"] == a["p_user_id"] and p["role"] == "staff"), None)
    if not p:
        return err("staff_not_found")
    p["is_active"] = bool(a["p_active"])
    return JSONResponse(None)


async def rpc_reset_staff_password(w: dict, a: dict) -> Response:
    if not w["owner"]:
        return err("permission_denied: owner only", 403, "42501")
    if not 8 <= len(a.get("p_password") or "") <= 72:
        return err("weak_password")
    for email, (_, uid) in list(USERS.items()):
        if uid == a["p_user_id"]:
            USERS[email] = (a["p_password"], uid)
            return JSONResponse(None)
    return err("staff_not_found")


PUBLIC_TEXT = ("shop_name_en", "shop_name_mr", "phone", "whatsapp_number", "address_en", "address_mr", "opening_hours")
PRIVATE_TEXT = ("gstin", "license_fertilizer", "license_pesticide", "license_seed")


async def rpc_save_settings(w: dict, a: dict) -> Response:
    if not w["owner"]:
        return err("permission_denied: owner only", 403, "42501")
    p = a.get("p") or {}
    for k, v in p.items():
        if k in PUBLIC_TEXT or k in PRIVATE_TEXT:
            val, pub = str(v or "").strip()[:300], k in PUBLIC_TEXT
        elif k in ("shop_lat", "shop_lng"):
            val, pub = str(v or "").strip(), True
            if val:
                try:
                    n = float(val)
                except ValueError:
                    return err("invalid_coordinates")
                if abs(n) > (90 if k == "shop_lat" else 180):
                    return err("invalid_coordinates")
                val = str(n)
        elif k == "show_public_stock_quantity":
            if not isinstance(v, bool):
                return err("invalid_settings")
            val, pub = v, False
        elif k == "expiry_alert_days":
            if not isinstance(v, int) or not 1 <= v <= 365:
                return err("invalid_settings")
            val, pub = v, False
        else:
            return err(f"unknown_setting: {k}")
        row = next((r for r in STATE["settings"] if r["key"] == k), None)
        if row:
            row.update(value=val, is_public=pub)
        else:
            STATE["settings"].append({"key": k, "value": val, "is_public": pub})
    await emit("settings", "UPDATE")
    await emit("public_stock", "UPDATE")
    return JSONResponse(None)



def balance_of(customer_id: str) -> float:
    return round(sum(float(l["amount"]) for l in STATE["customer_ledger"] if l["customer_id"] == customer_id), 2)


async def rpc_list_customers(w: dict, a: dict) -> Response:
    if not (has_perm(w, "customers") or has_perm(w, "billing") or has_perm(w, "credit")):
        return err("permission_denied: customers", 403, "42501")
    q = (a.get("p_search") or "").strip().lower()
    out = []
    for c in sorted(STATE["customers"], key=lambda x: x["name"].lower()):
        if not c.get("is_active", True):
            continue
        hay = " ".join(str(c.get(k) or "") for k in ("name", "phone", "village")).lower()
        if q and q not in hay:
            continue
        out.append({"id": c["id"], "customer_code": c.get("customer_code"), "name": c["name"], "phone": c.get("phone"),
                    "village": c.get("village"), "balance": balance_of(c["id"]),
                    "whatsapp_number": c.get("whatsapp_number"), "whatsapp_consent": bool(c.get("whatsapp_consent"))})
    return JSONResponse(out)


def money(x) -> Decimal:
    return Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


async def rpc_create_sale(w: dict, a: dict) -> Response:
    if not has_perm(w, "billing"):
        return err("permission_denied: billing", 403, "42501")
    key = a.get("p_idempotency_key")
    prev = next((x for x in STATE["sales"] if x["idempotency_key"] == key), None)
    if prev:
        return JSONResponse({"sale_id": prev["id"], "invoice_no": prev["invoice_no"], "total": prev["total"], "paid": prev["paid_amount"], "duplicate": True})
    items = a.get("p_items") or []
    if not items:
        return err("invalid_items")
    cust = a.get("p_customer_id")
    if cust and not any(c["id"] == cust and c.get("is_active", True) for c in STATE["customers"]):
        return err("customer_not_found")
    lines, total = [], Decimal(0)
    for it in sorted(items, key=lambda x: x["variant_id"]):
        q = Decimal(str(it["quantity"]))
        if q <= 0 or q != q.quantize(Decimal("0.001")):
            return err("invalid_item")
        v = next((x for x in STATE["product_variants"] if x["id"] == it["variant_id"] and x["is_active"]), None)
        if not v:
            return err("item_not_available")
        unit = (Decimal(str(v["selling_price"])) * (1 - Decimal(str(v["discount_percent"])) / 100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        lt = (unit * q).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        total += lt
        lines.append((v["id"], q, lt))
    total = total.quantize(Decimal(1), rounding=ROUND_HALF_UP)
    paid = sum((money(p["amount"]) for p in (a.get("p_payments") or [])), Decimal(0))
    if paid > total:
        return err("overpayment")
    credit = total - paid
    if credit > 0 and not cust:
        return err("customer_required_for_credit")
    if credit > 0 and not has_perm(w, "credit"):
        return err("permission_denied: credit", 403, "42501")
    for vid, q, _ in lines:  # all or nothing
        if Decimal(str(qty_of(vid))) < q:
            return err("insufficient_unexpired_stock")
    sale_id = str(uuid.uuid4())
    inv = f"INV-{len(STATE['sales']) + 1:04d}"
    STATE["sales"].append({"id": sale_id, "invoice_no": inv, "idempotency_key": key, "customer_id": cust, "sale_date": now(),
                           "total": float(total), "paid_amount": float(paid), "status": "completed", "cancelled_at": None,
                           "lines": [(vid, float(q)) for vid, q, _ in lines]})
    for vid, q, _ in lines:
        cur = qty_of(vid)
        await set_qty(vid, cur - float(q))
        push_movement(vid, -float(q), cur - float(q), "sale", inv, w["uid"])
    if cust:
        STATE["customer_ledger"].append({"customer_id": cust, "entry_type": "sale", "amount": float(total), "sale_id": sale_id})
        if paid > 0:
            STATE["customer_ledger"].append({"customer_id": cust, "entry_type": "payment", "amount": -float(paid), "sale_id": sale_id})
    return JSONResponse({"sale_id": sale_id, "invoice_no": inv, "total": float(total), "paid": float(paid), "credit": float(credit), "duplicate": False})


async def rpc_record_customer_payment(w: dict, a: dict) -> Response:
    if not has_perm(w, "credit"):
        return err("permission_denied: credit", 403, "42501")
    amount = Decimal(str(a.get("p_amount") or 0))
    if amount <= 0:
        return err("invalid_amount")
    cid = a["p_customer_id"]
    if not any(c["id"] == cid for c in STATE["customers"]):
        return err("customer_not_found")
    rid = a.get("p_request_id")
    if rid and any(l.get("request_id") == rid for l in STATE["customer_ledger"]):
        return JSONResponse({"duplicate": True})
    if float(amount) > balance_of(cid):
        return err("exceeds_outstanding")
    STATE["customer_ledger"].append({"customer_id": cid, "entry_type": "payment", "amount": -float(amount), "request_id": rid})
    return JSONResponse({"balance_after": balance_of(cid), "duplicate": False})


async def rpc_cancel_sale(w: dict, a: dict) -> Response:
    if not w["owner"]:
        return err("permission_denied: owner only", 403, "42501")
    if len((a.get("p_reason") or "").strip()) < 3:
        return err("reason_required")
    sale = next((x for x in STATE["sales"] if x["id"] == a["p_sale_id"]), None)
    if not sale:
        return err("sale_not_found")
    if sale["cancelled_at"]:
        return err("already_cancelled")
    sale["cancelled_at"], sale["status"] = now(), "cancelled"
    for vid, q in sale["lines"]:
        cur = qty_of(vid)
        await set_qty(vid, cur + q)
        push_movement(vid, q, cur + q, "sale_return", sale["invoice_no"], w["uid"])
    if sale["customer_id"]:
        STATE["customer_ledger"] = [l for l in STATE["customer_ledger"] if l.get("sale_id") != sale["id"]]
    return JSONResponse(None)


async def rpc_save_shop_location(w: dict, a: dict) -> Response:
    if not w["owner"]:
        return err("permission_denied: owner only", 403, "42501")
    lat, lng = a.get("p_latitude"), a.get("p_longitude")
    if (lat is None) != (lng is None):
        return err("invalid_coordinates")
    if lat is not None and (not -90 <= float(lat) <= 90 or not -180 <= float(lng) <= 180):
        return err("invalid_coordinates")
    row = STATE["shop_settings"][0]
    row.update(address=str(a.get("p_address") or "").strip()[:400], latitude=None if lat is None else round(float(lat), 6),
               longitude=None if lng is None else round(float(lng), 6), place_id=(a.get("p_place_id") or None), updated_at=now())
    for k, v in (("shop_lat", lat), ("shop_lng", lng)):
        val = "" if v is None else str(round(float(v), 6))
        cur = next((r for r in STATE["settings"] if r["key"] == k), None)
        if cur:
            cur.update(value=val, is_public=True)
        else:
            STATE["settings"].append({"key": k, "value": val, "is_public": True})
    await emit("shop_settings", "UPDATE")
    return JSONResponse(dict(row))


# --------------------------------------------------------------------------- invoices, payments, invoice settings
ONLINE_TYPES = ("upi", "google_pay", "phonepe", "paytm", "bank_transfer", "other")
UTR_RE = re.compile(r"[A-Z0-9][A-Z0-9/-]{5,34}")
IST = timezone(timedelta(hours=5, minutes=30))
SIGNED: dict[str, str] = {}


def today_ist() -> str:
    return datetime.now(IST).date().isoformat()


def fnum(d) -> float:
    return float(Decimal(str(d)))


def actor(w: dict) -> str:
    p = next((x for x in STATE["profiles"] if x["id"] == w["uid"]), {})
    return p.get("full_name") or ""


def audit(inv_id: str, action: str, w: dict, changes: dict | None = None, reason: str = "") -> None:
    STATE["invoice_audit"].append({"id": len(STATE["invoice_audit"]) + 100, "invoice_id": inv_id, "action": action, "reason": reason,
                                   "changes": changes or {}, "actor_id": w["uid"], "actor_name": actor(w), "created_at": now()})


def parse_payment(p: dict | None, due: Decimal | None, *, ignore_record: str = "") -> dict | Response:
    """Same checks (and error codes) as the database function."""
    p = p or {}
    try:
        cash, online = money(p.get("cash_amount") or 0), money(p.get("online_amount") or 0)
    except Exception:  # noqa: BLE001
        return err("invalid_payment")
    if cash < 0 or online < 0:
        return err("invalid_payment")
    typ, utr = p.get("online_type"), str(p.get("utr") or "").strip().upper()
    if online > 0:
        if typ not in ONLINE_TYPES:
            return err("online_type_required")
        if not utr:
            return err("utr_required")
        if not UTR_RE.fullmatch(utr):
            return err("invalid_utr")
        if any(r for r in STATE["payment_records"] if r["status"] == "active" and r["utr"] == utr and r["id"] != ignore_record):
            return err("duplicate_utr")
    else:
        typ, utr = None, ""
    date = str(p.get("payment_date") or today_ist())
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) or date > today_ist() or date < "2020-01-01":
        return err("invalid_payment_date")
    if due is not None and cash + online > due:
        return err("overpayment")
    return {"cash": cash, "online": online, "type": typ, "utr": utr, "date": date, "note": str(p.get("note") or "").strip()[:300]}


def new_record(inv: dict, pay: dict, w: dict, *, request_id=None, corrects=None) -> dict:
    STATE.setdefault("_seq", {"rcp": 0, "inv": 0})
    STATE["_seq"]["rcp"] += 1
    rec = {"id": str(uuid.uuid4()), "invoice_id": inv["id"], "receipt_no": f"RCP-{datetime.now(IST).year}-{STATE['_seq']['rcp']:05d}",
           "cash_amount": fnum(pay["cash"]), "online_amount": fnum(pay["online"]), "total_amount": fnum(pay["cash"] + pay["online"]),
           "online_type": pay["type"], "utr": pay["utr"], "note": pay["note"], "payment_date": pay["date"], "paid_at": now(),
           "status": "active", "voided_at": None, "voided_by": None, "void_reason": None, "request_id": request_id,
           "created_at": now(), "created_by": w["uid"], "created_by_name": actor(w), "corrects_record_id": corrects}
    STATE["payment_records"].append(rec)
    return rec


def recompute(inv: dict) -> None:
    act = [r for r in STATE["payment_records"] if r["invoice_id"] == inv["id"] and r["status"] == "active"]
    paid = sum((money(r["total_amount"]) for r in act), Decimal(0))
    cash = sum((money(r["cash_amount"]) for r in act), Decimal(0))
    online = sum((money(r["online_amount"]) for r in act), Decimal(0))
    bal = money(inv["grand_total"]) - paid
    inv.update(paid_amount=fnum(paid), balance_amount=fnum(bal), updated_at=now(),
               payment_status="paid" if bal <= 0 else ("partial" if paid > 0 else "unpaid"),
               payment_method="mixed" if cash > 0 and online > 0 else ("cash" if cash > 0 else ("online" if online > 0 else "credit")))


def ledger(cust, kind: str, amount: float, inv_id: str, request_id=None) -> None:
    if cust:
        STATE["customer_ledger"].append({"customer_id": cust, "entry_type": kind, "amount": amount, "sale_id": inv_id, "request_id": request_id})


async def rpc_get_invoice_settings(w: dict, a: dict) -> Response:
    if not has_perm(w, "billing"):
        return err("permission_denied: billing", 403, "42501")
    return JSONResponse(copy.deepcopy(STATE["invoice_settings"][0]))


async def rpc_save_invoice_settings(w: dict, a: dict) -> Response:
    if not w["owner"]:
        return err("permission_denied: owner only", 403, "42501")
    d = a.get("p_data")
    if not isinstance(d, dict):
        return err("invalid_settings")
    row = STATE["invoice_settings"][0]
    for k in ("shop_name", "shop_phone", "shop_address", "gstin", "invoice_prefix", "payment_details", "terms", "thank_you", "signature_label"):
        if k in d and (str(d[k]).strip() or k in ("shop_phone", "shop_address", "gstin", "payment_details", "terms", "thank_you")):
            row[k] = str(d[k]).strip().upper() if k in ("gstin", "invoice_prefix") else str(d[k]).strip()
    for k in ("gst_enabled", "price_includes_tax", "round_off"):
        if k in d:
            row[k] = bool(d[k])
    row["updated_at"] = now()
    return JSONResponse(copy.deepcopy(row))


async def rpc_create_invoice(w: dict, a: dict) -> Response:
    if not has_perm(w, "billing"):
        return err("permission_denied: billing", 403, "42501")
    key = a.get("p_idempotency_key")
    prev = next((x for x in STATE["invoices"] if x.get("idempotency_key") == key), None)
    if prev:
        return JSONResponse({"invoice_id": prev["id"], "invoice_no": prev["invoice_no"], "total": prev["grand_total"], "paid": prev["paid_amount"],
                             "credit": prev["balance_amount"], "duplicate": True})
    items = a.get("p_items") or []
    if not items:
        return err("invalid_items")
    cust_id = a.get("p_customer_id")
    cust = next((c for c in STATE["customers"] if c["id"] == cust_id and c.get("is_active", True)), None) if cust_id else None
    if cust_id and not cust:
        return err("customer_not_found")
    st = STATE["invoice_settings"][0]
    lines, subtotal, disc_total = [], Decimal(0), Decimal(0)
    for n, it in enumerate(items, 1):
        q = Decimal(str(it.get("quantity") or 0))
        if q <= 0 or q != q.quantize(Decimal("0.001")):
            return err("invalid_item")
        v = next((x for x in STATE["product_variants"] if x["id"] == it.get("variant_id") and x["is_active"]), None)
        if not v:
            return err("item_not_available")
        prod = next(x for x in STATE["products"] if x["id"] == v["product_id"])
        rate = (Decimal(str(v["selling_price"])) * (1 - Decimal(str(v["discount_percent"])) / 100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        disc = money(it.get("discount_amount") or 0)
        gross = (rate * q).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if disc < 0 or disc > gross:
            return err("invalid_discount")
        if disc > 0 and not has_perm(w, "discount"):
            return err("permission_denied: discount", 403, "42501")
        lines.append({"id": str(uuid.uuid4()), "line_no": n, "variant_id": v["id"], "product_name": prod["name"], "variant_label": v["label"],
                      "hsn_code": "", "unit": v.get("unit") or "piece", "quantity": float(q), "rate": fnum(rate), "discount_amount": fnum(disc),
                      "taxable_amount": fnum(gross - disc), "tax_rate": 0.0, "tax_amount": 0.0, "line_total": fnum(gross - disc), "_q": q})
        subtotal += gross
        disc_total += disc
    net = subtotal - disc_total
    grand = net.quantize(Decimal(1), rounding=ROUND_HALF_UP) if st["round_off"] else net
    round_off = grand - net
    pay = parse_payment(a.get("p_payment"), grand)
    if isinstance(pay, Response):
        return pay
    paid = pay["cash"] + pay["online"]
    credit = grand - paid
    if credit > 0 and not cust:
        return err("customer_required_for_credit")
    if credit > 0 and not has_perm(w, "credit"):
        return err("permission_denied: credit", 403, "42501")
    need: dict[str, Decimal] = {}
    for ln in lines:
        need[ln["variant_id"]] = need.get(ln["variant_id"], Decimal(0)) + ln["_q"]
    for vid, q in need.items():
        if Decimal(str(qty_of(vid))) < q:
            return err("insufficient_unexpired_stock")
    STATE.setdefault("_seq", {"rcp": 0, "inv": 0})
    STATE["_seq"]["inv"] += 1
    inv_id = str(uuid.uuid4())
    year = datetime.now(IST).year
    inv_no = f"{st['invoice_prefix']}-{year}-{STATE['_seq']['inv']:04d}"
    name = (a.get("p_customer_name") or "").strip() or (cust["name"] if cust else "")
    phone = (a.get("p_customer_phone") or "").strip() or ((cust or {}).get("phone") or "")
    inv = {"id": inv_id, "invoice_no": inv_no, "invoice_date": now(), "status": "issued", "sale_id": str(uuid.uuid4()), "revision": 0,
           "idempotency_key": key, "customer_id": cust_id, "customer_name": name, "customer_phone": phone,
           "customer_address": (a.get("p_customer_address") or "").strip(), "notes": (a.get("p_notes") or "").strip(), "terms": st["terms"],
           "subtotal": fnum(subtotal), "discount_total": fnum(disc_total), "taxable_total": fnum(net), "tax_total": 0.0, "round_off": fnum(round_off),
           "grand_total": fnum(grand), "paid_amount": 0.0, "balance_amount": fnum(grand), "payment_status": "unpaid", "payment_method": "credit",
           "payment_details": st["payment_details"], "shop_name": st["shop_name"], "shop_phone": st["shop_phone"], "shop_address": st["shop_address"],
           "shop_gstin": st["gstin"], "gst_enabled": st["gst_enabled"], "price_includes_tax": st["price_includes_tax"], "thank_you": st["thank_you"],
           "signature_label": st["signature_label"], "created_by": w["uid"], "created_by_name": actor(w), "created_at": now(), "updated_at": now(),
           "cancelled_at": None, "cancelled_by": None, "cancel_reason": None, "corrects_invoice_id": a.get("p_corrects_invoice_id"),
           "replaced_by_invoice_id": None, "_lines": [(ln["variant_id"], ln["quantity"]) for ln in lines]}
    STATE["invoices"].append(inv)
    for ln in lines:
        ln.pop("_q")
        STATE["invoice_items"].append({**ln, "invoice_id": inv_id})
    for vid, q in need.items():
        cur = qty_of(vid)
        await set_qty(vid, cur - float(q))
        push_movement(vid, -float(q), cur - float(q), "sale", inv_no, w["uid"])
    ledger(cust_id, "sale", fnum(grand), inv_id)
    if paid > 0:
        rec = new_record(inv, pay, w)
        ledger(cust_id, "payment", -fnum(paid), inv_id)
        recompute(inv)
        _ = rec
    audit(inv_id, "issued", w, {"items": len(lines), "grand_total": fnum(grand), "paid": fnum(paid), "cash": fnum(pay["cash"]), "online": fnum(pay["online"])})
    return JSONResponse({"invoice_id": inv_id, "invoice_no": inv_no, "total": fnum(grand), "paid": fnum(paid), "credit": fnum(credit), "duplicate": False})


def public_invoice(inv: dict) -> dict:
    out = {k: v for k, v in inv.items() if not k.startswith("_") and k != "idempotency_key"}
    prev = next((x for x in STATE["invoices"] if x["id"] == inv.get("corrects_invoice_id")), None)
    nxt = next((x for x in STATE["invoices"] if x["id"] == inv.get("replaced_by_invoice_id")), None)
    out.update(corrects_invoice_no=prev["invoice_no"] if prev else None, replaced_by_invoice_no=nxt["invoice_no"] if nxt else None)
    return out


async def rpc_get_invoice(w: dict, a: dict) -> Response:
    if not has_perm(w, "billing"):
        return err("permission_denied: billing", 403, "42501")
    inv = next((x for x in STATE["invoices"] if x["id"] == a.get("p_invoice_id")), None)
    if not inv:
        return err("invoice_not_found")
    return JSONResponse(copy.deepcopy({
        "invoice": public_invoice(inv),
        "items": sorted((x for x in STATE["invoice_items"] if x["invoice_id"] == inv["id"]), key=lambda x: x["line_no"]),
        "payments": sorted((x for x in STATE["payment_records"] if x["invoice_id"] == inv["id"]), key=lambda x: x["paid_at"]),
        "audit": [x for x in STATE["invoice_audit"] if x["invoice_id"] == inv["id"]]}))


def ist_date(ts: str) -> str:
    return datetime.fromisoformat(ts).astimezone(IST).date().isoformat()


async def rpc_list_invoices(w: dict, a: dict) -> Response:
    if not has_perm(w, "billing"):
        return err("permission_denied: billing", 403, "42501")
    st = a.get("p_status") or ""
    if st not in ("", "issued", "cancelled", "paid", "partial", "unpaid"):
        return err("invalid_status")
    q = (a.get("p_search") or "").strip().lower()
    rows = []
    for i in STATE["invoices"]:
        if q and not any(q in str(i.get(k) or "").lower() for k in ("invoice_no", "customer_name", "customer_phone")):
            continue
        if a.get("p_from") and ist_date(i["invoice_date"]) < a["p_from"]:
            continue
        if a.get("p_to") and ist_date(i["invoice_date"]) > a["p_to"]:
            continue
        if a.get("p_customer") and i["customer_id"] != a["p_customer"]:
            continue
        if st in ("issued", "cancelled") and i["status"] != st:
            continue
        if st in ("paid", "partial", "unpaid") and not (i["status"] == "issued" and i["payment_status"] == st):
            continue
        rows.append(i)
    rows.sort(key=lambda i: (i["invoice_date"], i["invoice_no"]), reverse=True)
    total = len(rows)
    lim, off = max(1, min(int(a.get("p_limit") or 50), 200)), max(0, int(a.get("p_offset") or 0))
    keys = ("id", "invoice_no", "invoice_date", "customer_id", "customer_name", "customer_phone", "grand_total", "paid_amount", "balance_amount",
            "payment_status", "payment_method", "status", "created_by_name")
    out = [{**{k: i[k] for k in keys}, "items_count": len([x for x in STATE["invoice_items"] if x["invoice_id"] == i["id"]]), "total_count": total}
           for i in rows[off: off + lim]]
    return JSONResponse(out)


def method_ok(r: dict, m: str) -> bool:
    return (not m or (m == "cash" and r["online_amount"] == 0) or (m == "online" and r["cash_amount"] == 0)
            or (m == "both" and r["cash_amount"] > 0 and r["online_amount"] > 0))


async def rpc_list_payments(w: dict, a: dict) -> Response:
    if not has_perm(w, "billing"):
        return err("permission_denied: billing", 403, "42501")
    m, ot, st = a.get("p_method") or "", a.get("p_online_type") or "", a.get("p_status") or ""
    if m not in ("", "cash", "online", "both") or st not in ("", "active", "voided") or ot not in ("",) + ONLINE_TYPES:
        return err("invalid_method")
    q = (a.get("p_search") or "").strip().lower()
    rows = []
    for r in STATE["payment_records"]:
        i = next(x for x in STATE["invoices"] if x["id"] == r["invoice_id"])
        hay = " ".join(str(x or "") for x in (r["receipt_no"], i["invoice_no"], i["customer_name"], i["customer_phone"], r["utr"], r["note"])).lower()
        if q and q not in hay:
            continue
        if (a.get("p_from") and r["payment_date"] < a["p_from"]) or (a.get("p_to") and r["payment_date"] > a["p_to"]):
            continue
        if not method_ok(r, m) or (ot and r["online_type"] != ot) or (st and r["status"] != st):
            continue
        rows.append((r, i))
    rows.sort(key=lambda t: (t[0]["paid_at"], t[0]["receipt_no"]), reverse=True)
    total = len(rows)
    lim, off = max(1, min(int(a.get("p_limit") or 50), 200)), max(0, int(a.get("p_offset") or 0))
    out = [{"id": r["id"], "receipt_no": r["receipt_no"], "invoice_id": i["id"], "invoice_no": i["invoice_no"], "invoice_status": i["status"],
            "customer_name": i["customer_name"], "customer_phone": i["customer_phone"], "cash_amount": r["cash_amount"],
            "online_amount": r["online_amount"], "total_amount": r["total_amount"], "online_type": r["online_type"], "utr": r["utr"],
            "payment_date": r["payment_date"], "paid_at": r["paid_at"], "received_by": r["created_by_name"], "note": r["note"],
            "status": r["status"], "total_count": total} for r, i in rows[off: off + lim]]
    return JSONResponse(out)


async def rpc_payment_summary(w: dict, a: dict) -> Response:
    if not has_perm(w, "billing"):
        return err("permission_denied: billing", 403, "42501")
    m = a.get("p_method") or ""
    if m not in ("", "cash", "online", "both"):
        return err("invalid_method")
    today = datetime.now(IST).date()
    frm = date.fromisoformat(a["p_from"]) if a.get("p_from") else today - timedelta(days=29)
    to = date.fromisoformat(a["p_to"]) if a.get("p_to") else today
    if frm > to or (to - frm).days > 400:
        return err("invalid_range")
    live = [r for r in STATE["payment_records"] if r["status"] == "active"
            and next(x for x in STATE["invoices"] if x["id"] == r["invoice_id"])["status"] == "issued"]

    def tot(rs, **extra):
        return {**extra, "cash": sum(r["cash_amount"] for r in rs), "online": sum(r["online_amount"] for r in rs),
                "total": sum(r["total_amount"] for r in rs), "count": len(rs)}

    in_range = [r for r in live if frm.isoformat() <= r["payment_date"] <= to.isoformat() and method_ok(r, m)]
    daily = []
    d = frm
    while d <= to:
        day = [r for r in in_range if r["payment_date"] == d.isoformat()]
        daily.append({"date": d.isoformat(), "cash": sum(r["cash_amount"] for r in day), "online": sum(r["online_amount"] for r in day)})
        d += timedelta(days=1)
    types: dict[str, list] = {}
    for r in in_range:
        if r["cash_amount"] > 0:
            t = types.setdefault("cash", [0.0, 0])
            t[0] += r["cash_amount"]; t[1] += 1
        if r["online_amount"] > 0:
            t = types.setdefault(r["online_type"], [0.0, 0])
            t[0] += r["online_amount"]; t[1] += 1
    owing = [i for i in STATE["invoices"] if i["status"] == "issued" and i["balance_amount"] > 0]
    return JSONResponse({
        "today": tot([r for r in live if r["payment_date"] == today.isoformat()]),
        "month": tot([r for r in live if today.replace(day=1).isoformat() <= r["payment_date"] <= today.isoformat()]),
        "range": tot(in_range, **{"from": frm.isoformat(), "to": to.isoformat()}), "daily": daily,
        "by_type": [{"type": k, "amount": v[0], "count": v[1]} for k, v in sorted(types.items(), key=lambda kv: -kv[1][0])],
        "outstanding": sum(i["balance_amount"] for i in owing), "outstanding_count": len(owing)})


async def rpc_get_payment_record(w: dict, a: dict) -> Response:
    if not has_perm(w, "billing"):
        return err("permission_denied: billing", 403, "42501")
    r = next((x for x in STATE["payment_records"] if x["id"] == a.get("p_record_id")), None)
    if not r:
        return err("payment_not_found")
    i = next(x for x in STATE["invoices"] if x["id"] == r["invoice_id"])
    old = next((x for x in STATE["payment_records"] if x["id"] == r.get("corrects_record_id")), None)
    new = next((x for x in STATE["payment_records"] if x.get("corrects_record_id") == r["id"]), None)
    return JSONResponse(copy.deepcopy({
        "record": {**r, "corrects_receipt_no": old["receipt_no"] if old else None, "replaced_by_receipt_no": new["receipt_no"] if new else None},
        "invoice": {k: i[k] for k in ("id", "status", "invoice_no", "grand_total", "paid_amount", "customer_name", "balance_amount", "customer_phone", "payment_status")},
        "audit": [x for x in STATE["invoice_audit"] if x["invoice_id"] == i["id"] and r["id"] in [(x["changes"] or {}).get(k) for k in ("record_id", "old_record_id", "new_record_id")]]}))


async def rpc_record_invoice_payment(w: dict, a: dict) -> Response:
    if not has_perm(w, "credit"):
        return err("permission_denied: credit", 403, "42501")
    rid = a.get("p_request_id")
    if rid:
        ex = next((r for r in STATE["payment_records"] if r.get("request_id") == rid), None)
        if ex:
            inv = next(x for x in STATE["invoices"] if x["id"] == ex["invoice_id"])
            return JSONResponse({"duplicate": True, "record_id": ex["id"], "receipt_no": ex["receipt_no"], "balance_after": inv["balance_amount"]})
    inv = next((x for x in STATE["invoices"] if x["id"] == a.get("p_invoice_id")), None)
    if not inv:
        return err("invoice_not_found")
    if inv["status"] != "issued":
        return err("invoice_cancelled")
    pay = parse_payment(a.get("p_payment"), money(inv["balance_amount"]))
    if isinstance(pay, Response):
        return pay
    if pay["cash"] + pay["online"] <= 0:
        return err("invalid_payment")
    rec = new_record(inv, pay, w, request_id=rid)
    recompute(inv)
    ledger(inv["customer_id"], "payment", -rec["total_amount"], inv["id"])
    audit(inv["id"], "payment", w, {"cash": rec["cash_amount"], "online": rec["online_amount"], "online_type": rec["online_type"], "utr": rec["utr"],
                                    "record_id": rec["id"], "receipt_no": rec["receipt_no"]})
    return JSONResponse({"duplicate": False, "record_id": rec["id"], "receipt_no": rec["receipt_no"], "balance_after": inv["balance_amount"]})


def reason_ok(a: dict) -> bool:
    return len((a.get("p_reason") or "").strip()) >= 3


async def rpc_void_payment_record(w: dict, a: dict) -> Response:
    if not w["owner"]:
        return err("permission_denied: owner only", 403, "42501")
    if not reason_ok(a):
        return err("reason_required")
    r = next((x for x in STATE["payment_records"] if x["id"] == a.get("p_record_id")), None)
    if not r:
        return err("payment_not_found")
    if r["status"] != "active":
        return err("payment_voided")
    inv = next(x for x in STATE["invoices"] if x["id"] == r["invoice_id"])
    r.update(status="voided", voided_at=now(), voided_by=w["uid"], void_reason=a["p_reason"].strip())
    recompute(inv)
    ledger(inv["customer_id"], "payment_void", r["total_amount"], inv["id"])
    audit(inv["id"], "payment_voided", w, {"record_id": r["id"], "receipt_no": r["receipt_no"], "total": r["total_amount"]}, a["p_reason"].strip())
    return JSONResponse({"status": "voided", "record_id": r["id"], "receipt_no": r["receipt_no"]})


async def rpc_correct_payment_record(w: dict, a: dict) -> Response:
    if not w["owner"]:
        return err("permission_denied: owner only", 403, "42501")
    if not reason_ok(a):
        return err("reason_required")
    r = next((x for x in STATE["payment_records"] if x["id"] == a.get("p_record_id")), None)
    if not r:
        return err("payment_not_found")
    if r["status"] != "active":
        return err("payment_voided")
    inv = next(x for x in STATE["invoices"] if x["id"] == r["invoice_id"])
    if inv["status"] != "issued":
        return err("invoice_cancelled")
    pay = parse_payment(a.get("p_payment"), money(inv["balance_amount"]) + money(r["total_amount"]), ignore_record=r["id"])
    if isinstance(pay, Response):
        return pay
    if pay["cash"] + pay["online"] <= 0:
        return err("invalid_payment")
    r.update(status="voided", voided_at=now(), voided_by=w["uid"], void_reason=a["p_reason"].strip())
    new = new_record(inv, pay, w, corrects=r["id"])
    recompute(inv)
    ledger(inv["customer_id"], "payment_void", r["total_amount"], inv["id"])
    ledger(inv["customer_id"], "payment", -new["total_amount"], inv["id"])
    audit(inv["id"], "payment_corrected", w, {"old_record_id": r["id"], "old_receipt_no": r["receipt_no"], "new_record_id": new["id"], "new_receipt_no": new["receipt_no"],
                                              "old": {"cash": r["cash_amount"], "online": r["online_amount"], "utr": r["utr"]},
                                              "new": {"cash": new["cash_amount"], "online": new["online_amount"], "utr": new["utr"]}}, a["p_reason"].strip())
    return JSONResponse({"status": "active", "record_id": new["id"], "receipt_no": new["receipt_no"]})


async def rpc_update_invoice_details(w: dict, a: dict) -> Response:
    if not has_perm(w, "edit_invoice"):
        return err("permission_denied: edit_invoice", 403, "42501")
    if not reason_ok(a):
        return err("reason_required")
    inv = next((x for x in STATE["invoices"] if x["id"] == a.get("p_invoice_id")), None)
    if not inv:
        return err("invoice_not_found")
    if inv["status"] != "issued":
        return err("invoice_cancelled")
    diff = {}
    for k, v in (a.get("p_changes") or {}).items():
        v = str(v or "").strip()
        if k == "customer_name" and not 1 <= len(v) <= 120:
            return err("invalid_name")
        if k == "customer_phone" and v and not re.fullmatch(r"[6-9][0-9]{9}", v):
            return err("invalid_phone")
        if k not in ("customer_name", "customer_phone", "customer_address", "notes"):
            return err("invalid_field")
        if v != (inv.get(k) or ""):
            diff[k] = {"old": inv.get(k) or "", "new": v}
    if not diff:
        return err("no_changes")
    inv.update({k: v["new"] for k, v in diff.items()}, revision=inv["revision"] + 1, updated_at=now())
    audit(inv["id"], "edited", w, diff, a["p_reason"].strip())
    return JSONResponse({"invoice_id": inv["id"], "revision": inv["revision"]})


async def rpc_cancel_invoice(w: dict, a: dict) -> Response:
    if not w["owner"]:
        return err("permission_denied: owner only", 403, "42501")
    if not reason_ok(a):
        return err("reason_required")
    inv = next((x for x in STATE["invoices"] if x["id"] == a.get("p_invoice_id")), None)
    if not inv:
        return err("invoice_not_found")
    if inv["status"] != "issued":
        return err("already_cancelled")
    inv.update(status="cancelled", cancelled_at=now(), cancelled_by=w["uid"], cancel_reason=a["p_reason"].strip(), updated_at=now())
    for vid, q in inv["_lines"]:
        cur = qty_of(vid)
        await set_qty(vid, cur + q)
        push_movement(vid, q, cur + q, "sale_return", inv["invoice_no"], w["uid"])
    STATE["customer_ledger"] = [l for l in STATE["customer_ledger"] if l.get("sale_id") != inv["id"]]
    audit(inv["id"], "cancelled", w, {}, a["p_reason"].strip())
    return JSONResponse({"invoice_id": inv["id"], "status": "cancelled"})


async def rpc_receive_customer_payment(w: dict, a: dict) -> Response:
    if not has_perm(w, "credit"):
        return err("permission_denied: credit", 403, "42501")
    cid = a.get("p_customer_id")
    if not any(c["id"] == cid for c in STATE["customers"]):
        return err("customer_not_found")
    rid = a.get("p_request_id")
    if rid and any(r.get("request_id") == rid for r in STATE["payment_records"]):
        return JSONResponse({"duplicate": True, "balance_after": balance_of(cid)})
    due = money(balance_of(cid))
    pay = parse_payment(a.get("p_payment"), due)
    if isinstance(pay, Response):
        return pay
    cash, online = pay["cash"], pay["online"]
    if cash + online <= 0:
        return err("invalid_payment")
    owing = sorted((i for i in STATE["invoices"] if i["customer_id"] == cid and i["status"] == "issued" and i["balance_amount"] > 0),
                   key=lambda i: i["invoice_date"])
    first = True
    for inv in owing:
        if cash + online <= 0:
            break
        take = min(money(inv["balance_amount"]), cash + online)
        c = min(cash, take)
        o = take - c
        cash -= c
        online -= o
        part = {**pay, "cash": c, "online": o, "type": pay["type"] if o > 0 else None, "utr": pay["utr"] if o > 0 else ""}
        rec = new_record(inv, part, w, request_id=rid if first else None)
        first = False
        recompute(inv)
        ledger(cid, "payment", -rec["total_amount"], inv["id"])
        audit(inv["id"], "payment", w, {"cash": rec["cash_amount"], "online": rec["online_amount"], "online_type": rec["online_type"], "utr": rec["utr"],
                                        "record_id": rec["id"], "receipt_no": rec["receipt_no"]})
    return JSONResponse({"duplicate": False, "balance_after": balance_of(cid)})


# --------------------------------------------------------------------------- gallery
async def bump_gallery() -> None:
    STATE["gallery_signal"][0]["changed_at"] = now()
    await emit("gallery_signal", "UPDATE")


async def rpc_reorder_gallery(w: dict, a: dict) -> Response:
    if not has_perm(w, "gallery"):
        return err("permission_denied: gallery", 403, "42501")
    ids = a.get("p_ids") or []
    if not ids or len(ids) > 2000:
        return err("invalid_order")
    for n, pid in enumerate(ids, 1):
        for r in STATE["gallery_images"]:
            if r["id"] == pid:
                r["display_order"] = n
    await bump_gallery()
    return JSONResponse(None)


def published_paths() -> set[str]:
    live_cats = {c["id"] for c in STATE["gallery_categories"] if c["is_active"]}
    out: set[str] = set()
    for r in STATE["gallery_images"]:
        if r["is_published"] and r["category_id"] in live_cats:
            out |= {r["storage_path"], r["thumb_path"]}
    return out


async def gal_upload(request: Request) -> Response:
    w = who(request)
    path = request.path_params["path"]
    if not has_perm(w, "gallery") or not path.startswith("gallery/"):
        return JSONResponse({"error": "Unauthorized", "message": "new row violates row-level security policy"}, status_code=403)
    key = f"mas-gallery/{path}"
    if key in STORAGE:
        return JSONResponse({"error": "Duplicate", "message": "The resource already exists"}, status_code=409)
    STORAGE[key] = (await request.body(), request.headers.get("content-type", "application/octet-stream"))
    return JSONResponse({"Key": key})


async def gal_remove(request: Request) -> Response:
    w = who(request)
    if not has_perm(w, "gallery"):
        return JSONResponse({"message": "denied"}, status_code=403)
    for p in (await request.json()).get("prefixes", []):
        STORAGE.pop(f"mas-gallery/{p}", None)
    return JSONResponse([])


async def gal_sign(request: Request) -> Response:
    w = who(request)
    body = await request.json()
    pub = published_paths()
    out = []
    for p in body.get("paths", []):
        key = f"mas-gallery/{p}"
        if key in STORAGE and (has_perm(w, "gallery") or p in pub):
            tok = uuid.uuid4().hex
            SIGNED[tok] = key
            out.append({"path": p, "signedURL": f"/object/sign/mas-gallery/{p}?token={tok}", "error": None})
        else:
            out.append({"path": p, "signedURL": None, "error": "Object not found"})
    return JSONResponse(out)


async def gal_signed_get(request: Request) -> Response:
    key = f"mas-gallery/{request.path_params['path']}"
    if SIGNED.get(request.query_params.get("token", "")) != key or key not in STORAGE:
        return JSONResponse({"error": "InvalidJWT"}, status_code=400)
    data, ctype = STORAGE[key]
    return Response(data, media_type=ctype, headers={"Access-Control-Allow-Origin": "*"})



# --------------------------------------------------------------------------- WhatsApp invoices (fake Meta + the Edge Function)
E164_RE = re.compile(r"^\+[1-9][0-9]{7,14}$")
WA = {"mode": "ok", "sent": [], "hang_seconds": 6.0, "counter": 0}  # mode: ok | token_missing | token_invalid | template_problem | recipient_not_on_whatsapp | rate_limited | hang
WA_RANK = {"sending": 1, "sent": 2, "delivered": 3, "read": 4}
WA_SETTING_KEYS = ("business_phone", "phone_number_id", "waba_id", "api_version", "invoice_template", "receipt_template", "template_language",
                   "auto_invoice", "auto_receipt")


def wa_settings() -> dict:
    return STATE["whatsapp_settings"][0]


async def rpc_get_whatsapp_settings(w: dict, a: dict) -> Response:
    if not w["owner"]:
        return err("permission_denied: owner only", 403, "42501")
    return JSONResponse({k: v for k, v in wa_settings().items() if k != "id"})


async def rpc_get_whatsapp_status(w: dict, a: dict) -> Response:
    if not (has_perm(w, "billing") or has_perm(w, "customers")):
        return err("permission_denied: billing", 403, "42501")
    s = wa_settings()
    ok = s["connection_status"] == "connected"
    return JSONResponse({"configured": s["phone_number_id"] != "", "connected": ok, "auto_invoice": bool(s["auto_invoice"] and ok),
                         "auto_receipt": bool(s["auto_receipt"] and ok)})


async def rpc_save_whatsapp_settings(w: dict, a: dict) -> Response:
    if not w["owner"]:
        return err("permission_denied: owner only", 403, "42501")
    d = a.get("p_data")
    if not isinstance(d, dict):
        return err("invalid_whatsapp_settings: data")
    s = wa_settings()
    n = dict(s)
    for k in ("business_phone", "phone_number_id", "waba_id"):
        if d.get(k) is not None:
            n[k] = str(d[k]).strip()
    for k in ("api_version", "invoice_template", "receipt_template", "template_language"):
        if str(d.get(k) or "").strip():
            n[k] = str(d[k]).strip()
    for k in ("auto_invoice", "auto_receipt"):
        if d.get(k) is not None:
            n[k] = bool(d[k])
    if n["business_phone"] and not E164_RE.match(n["business_phone"]):
        return err("invalid_whatsapp_settings: business_phone")
    if n["phone_number_id"] and not re.fullmatch(r"[0-9]{5,25}", n["phone_number_id"]):
        return err("invalid_whatsapp_settings: phone_number_id")
    if n["waba_id"] and not re.fullmatch(r"[0-9]{5,25}", n["waba_id"]):
        return err("invalid_whatsapp_settings: waba_id")
    if not re.fullmatch(r"v[0-9]{2}\.[0-9]", n["api_version"]):
        return err("invalid_whatsapp_settings: api_version")
    if not re.fullmatch(r"[a-z0-9_]{1,100}", n["invoice_template"]) or not re.fullmatch(r"[a-z0-9_]{1,100}", n["receipt_template"]):
        return err("invalid_whatsapp_settings: template")
    if not re.fullmatch(r"[a-z]{2,3}(_[A-Z]{2})?", n["template_language"]):
        return err("invalid_whatsapp_settings: language")
    changed = any(n[k] != s[k] for k in ("phone_number_id", "api_version", "invoice_template", "receipt_template", "template_language"))
    if changed:
        n.update(connection_status="not_configured" if n["phone_number_id"] == "" else "failed", connection_detail="", connection_checked_at=None)
        if d.get("auto_invoice") is None:
            n["auto_invoice"] = False
        if d.get("auto_receipt") is None:
            n["auto_receipt"] = False
    if (n["auto_invoice"] or n["auto_receipt"]) and n["connection_status"] != "connected":
        return err("whatsapp_not_connected")
    s.update(n)
    return await rpc_get_whatsapp_settings(w, {})


async def rpc_set_customer_whatsapp(w: dict, a: dict) -> Response:
    if not (has_perm(w, "customers") or has_perm(w, "billing")):
        return err("permission_denied: customers", 403, "42501")
    num = re.sub(r"[^0-9+]", "", str(a.get("p_number") or "")) or None
    if num and not E164_RE.match(num):
        return err("invalid_whatsapp_number")
    consent = bool(a.get("p_consent"))
    if consent and not num:
        return err("invalid_whatsapp_number")
    c = next((x for x in STATE["customers"] if x["id"] == a.get("p_customer_id") and x.get("is_active", True)), None)
    if not c:
        return err("customer_not_found")
    c["whatsapp_number"], c["whatsapp_consent"] = num, consent
    c["whatsapp_consent_at"] = now() if consent else None
    return JSONResponse({"whatsapp_number": num, "whatsapp_consent": consent})


def wa_row_view(m: dict) -> dict:
    stale = m["status"] == "sending" and datetime.fromisoformat(m["created_at"]) < datetime.now(timezone.utc) - timedelta(minutes=3)
    rec = next((r for r in STATE["payment_records"] if r["id"] == m.get("payment_record_id")), None)
    return {"id": m["id"], "kind": m["kind"], "source": m["source"], "to": m["to_number"], "status": "failed" if stale else m["status"], "stale": stale,
            "attempt": m["attempt"], "wa_message_id": m.get("wa_message_id"), "error_code": m.get("error_code"), "error_text": m.get("error_text"),
            "created_at": m["created_at"], "sent_at": m.get("sent_at"), "delivered_at": m.get("delivered_at"), "read_at": m.get("read_at"),
            "failed_at": m.get("failed_at"), "sent_by_name": m.get("sent_by_name"), "consent_basis": m["consent_basis"],
            "payment_record_id": m.get("payment_record_id"), "receipt_no": rec["receipt_no"] if rec else None}


async def rpc_whatsapp_history(w: dict, a: dict) -> Response:
    if not has_perm(w, "billing"):
        return err("permission_denied: billing", 403, "42501")
    rows = [m for m in STATE["whatsapp_messages"] if m.get("invoice_id") == a.get("p_invoice_id")]
    rows.sort(key=lambda m: m["created_at"], reverse=True)
    return JSONResponse([wa_row_view(m) for m in rows[:50]])


def wa_apply(m: dict, status: str, error: dict | None = None) -> None:
    """Same rules as app_private.wa_apply: never backwards, failed never overrides delivered/read."""
    at = now()
    if status == "failed":
        if m["status"] in ("delivered", "read"):
            return
        m.update(status="failed", failed_at=m.get("failed_at") or at)
        if error:
            m.update(error_code=error.get("code"), error_text=error.get("text"))
        return
    if WA_RANK.get(status, 0) <= WA_RANK.get(m["status"], 0):
        return
    m["status"] = status
    if WA_RANK[status] >= 2:
        m["sent_at"] = m.get("sent_at") or at
    if WA_RANK[status] >= 3:
        m["delivered_at"] = m.get("delivered_at") or at
    if WA_RANK[status] >= 4:
        m["read_at"] = m.get("read_at") or at


def wa_fail_reply(code: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"ok": False, "error": code}, status_code=status)


def wa_meta_error(mode: str) -> tuple[str, str] | None:
    return {
        "token_invalid": ("token_invalid", "[190] Invalid OAuth access token"),
        "template_problem": ("template_problem", "[132001] Template name does not exist in the translation"),
        "recipient_not_on_whatsapp": ("recipient_not_on_whatsapp", "[131026] Message undeliverable"),
        "rate_limited": ("rate_limited", "[130429] Rate limit hit"),
    }.get(mode)


async def wa_deliver(m: dict, extra: dict, mode: str | None = None) -> JSONResponse:
    """The part after the database said yes: talk to (fake) Meta and write the outcome."""
    mode = mode or WA["mode"]
    if mode == "hang":  # the caller gives up before this returns; the message still goes out afterwards, as in real life
        async def later() -> JSONResponse:
            await asyncio.sleep(WA["hang_seconds"])
            return await wa_deliver(m, extra, "ok")
        return await asyncio.shield(asyncio.ensure_future(later()))
    if mode == "token_missing":
        m.update(status="failed", failed_at=now(), error_code="token_missing", error_text="WHATSAPP_ACCESS_TOKEN is not set in the Edge Function secrets.")
        return JSONResponse({"ok": False, "status": "failed", "error": "token_missing", "detail": m["error_text"], "message_id": m["id"]})
    meta = wa_meta_error(mode)
    if meta:
        m.update(status="failed", failed_at=now(), error_code=meta[0], error_text=meta[1])
        return JSONResponse({"ok": False, "status": "failed", "error": meta[0], "detail": meta[1], "message_id": m["id"]})
    WA["counter"] += 1
    m.update(wa_message_id=f"wamid.FAKE{WA['counter']:06d}", status="sent", sent_at=now(), error_code=None, error_text=None)
    WA["sent"].append({"to": m["to_number"], "kind": m["kind"], "source": m["source"], "invoice_id": m.get("invoice_id"), "template": m["template_name"],
                       "wa_message_id": m["wa_message_id"], **extra})
    return JSONResponse({"ok": True, "status": "sent", "message_id": m["id"], "wa_message_id": m["wa_message_id"]})


async def fn_whatsapp_send(request: Request) -> Response:
    if request.method == "OPTIONS":
        return Response("ok")
    w = who(request)
    CALLS.append("FN whatsapp-send")
    if not w["uid"]:
        return wa_fail_reply("not_authenticated", 401)
    body = await request.json()
    action = str(body.get("action") or "")
    s = wa_settings()
    if action == "test_connection":
        if not w["owner"]:
            return wa_fail_reply("permission_denied", 403)
        if not s["phone_number_id"]:
            return wa_fail_reply("whatsapp_not_configured", 409)
        mode = WA["mode"]
        if mode == "token_missing" or wa_meta_error(mode) and mode == "token_invalid":
            code = "token_missing" if mode == "token_missing" else "token_invalid"
            s.update(connection_status="failed", connection_detail="Meta refused the token." if code == "token_invalid" else "WHATSAPP_ACCESS_TOKEN is not set in the Edge Function secrets.",
                     connection_checked_at=now(), auto_invoice=False, auto_receipt=False)
            return JSONResponse({"ok": False, "connected": False, "error": code})
        s.update(connection_status="connected", connection_checked_at=now(),
                 connection_detail="Connected: +91 77740 67302 (Mahalaxmi Agro Services), quality GREEN. Templates: invoice_pdf_en APPROVED, payment_receipt_en APPROVED.")
        return JSONResponse({"ok": True, "connected": True, "display_phone_number": "+91 77740 67302", "verified_name": "Mahalaxmi Agro Services"})
    if action == "test_message":
        if not w["owner"]:
            return wa_fail_reply("permission_denied", 403)
        to = str(body.get("to") or "")
        if not E164_RE.match(to):
            return wa_fail_reply("invalid_whatsapp_number")
        if not s["phone_number_id"]:
            return wa_fail_reply("whatsapp_not_configured", 409)
        m = {"id": str(uuid.uuid4()), "request_id": body.get("request_id"), "kind": "test", "source": "manual", "invoice_id": None, "customer_id": None,
             "payment_record_id": None, "to_number": to, "consent_basis": "owner_test", "template_name": "hello_world", "status": "sending", "attempt": 1,
             "created_at": now(), "sent_by_name": actor(w)}
        STATE["whatsapp_messages"].append(m)
        return await wa_deliver(m, {})
    if action != "send":
        return wa_fail_reply("unknown_action")

    kind = "receipt" if body.get("kind") == "receipt" else ("invoice" if body.get("kind") == "invoice" else "")
    if not kind:
        return wa_fail_reply("invalid_kind")
    uuid_re = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
    if not uuid_re.match(str(body.get("invoice_id") or "")) or not uuid_re.match(str(body.get("request_id") or "")):
        return wa_fail_reply("invalid_request")
    to = str(body.get("to") or "")
    if not E164_RE.match(to):
        return wa_fail_reply("invalid_whatsapp_number")
    source = body.get("source")
    if source not in ("auto", "manual", "resend", "retry"):
        return wa_fail_reply("invalid_source")
    import base64
    try:
        pdf = base64.b64decode(str(body.get("pdf_base64") or ""), validate=True)
    except Exception:  # noqa: BLE001
        pdf = b""
    if not pdf.startswith(b"%PDF-"):
        return wa_fail_reply("invalid_pdf")
    if len(pdf) > 5 * 1024 * 1024:
        return wa_fail_reply("pdf_too_large")
    filename = re.sub(r"[^A-Za-z0-9._ -]", "", str(body.get("filename") or "")) or "invoice.pdf"

    # --- what whatsapp_begin_send decides
    if not has_perm(w, "billing"):
        return wa_fail_reply("permission_denied", 403)
    dup = next((m for m in STATE["whatsapp_messages"] if m.get("request_id") == body["request_id"]), None)
    if dup:
        if dup.get("invoice_id") != body["invoice_id"]:
            return wa_fail_reply("request_id_conflict", 409)
        return JSONResponse({"ok": True, "duplicate": True, "status": dup["status"], "message_id": dup["id"], "wa_message_id": dup.get("wa_message_id")})
    if not s["phone_number_id"]:
        return wa_fail_reply("whatsapp_not_configured", 409)
    inv = next((x for x in STATE["invoices"] if x["id"] == body["invoice_id"]), None)
    if not inv:
        return wa_fail_reply("invoice_not_found", 404)
    if inv["status"] == "cancelled":
        return wa_fail_reply("invoice_cancelled", 409)
    cust = next((c for c in STATE["customers"] if c["id"] == inv.get("customer_id")), None)
    if cust and cust.get("whatsapp_consent") and cust.get("whatsapp_number") == to:
        basis = "customer_consent"
    elif body.get("consent_confirmed") is True:
        basis = "staff_confirmed"
    else:
        return wa_fail_reply("consent_required", 409)
    rec = None
    if kind == "receipt":
        recs = [r for r in STATE["payment_records"] if r["invoice_id"] == inv["id"] and r["status"] == "active"
                and (not body.get("payment_record_id") or r["id"] == body["payment_record_id"])]
        if not recs:
            return wa_fail_reply("payment_not_found", 404)
        rec = sorted(recs, key=lambda r: r["paid_at"])[-1]
    same = [m for m in STATE["whatsapp_messages"] if m.get("invoice_id") == inv["id"] and m["kind"] == kind and m.get("payment_record_id") == (rec["id"] if rec else None)]
    fresh = datetime.now(timezone.utc) - timedelta(minutes=2)
    if any(m["status"] == "sending" and datetime.fromisoformat(m["created_at"]) > fresh for m in same):
        return wa_fail_reply("send_in_progress", 409)
    if not body.get("force") and any(m["status"] in ("sent", "delivered", "read") for m in same):
        return wa_fail_reply("already_sent", 409)
    m = {"id": str(uuid.uuid4()), "request_id": body["request_id"], "kind": kind, "source": source, "invoice_id": inv["id"], "customer_id": inv.get("customer_id"),
         "payment_record_id": rec["id"] if rec else None, "to_number": to, "consent_basis": basis,
         "template_name": s["invoice_template"] if kind == "invoice" else s["receipt_template"], "status": "sending", "attempt": len(same) + 1,
         "created_at": now(), "sent_by_name": actor(w), "document_name": filename}
    STATE["whatsapp_messages"].append(m)
    return await wa_deliver(m, {"filename": filename, "pdf_bytes": len(pdf), "pdf_ok": True, "invoice_no": inv["invoice_no"],
                                "total": inv["grand_total"], "paid": inv["paid_amount"], "balance": inv["balance_amount"],
                                "receipt_no": rec["receipt_no"] if rec else None, "consent_basis": basis})

# The live database functions' argument names (tests/rpc_signatures.json, read from pg_proc). PostgREST answers 404
# PGRST202 when a call names an argument the function does not have, or leaves out one that has no default. The mock
# does the same, so a wrongly shaped call fails here and not first on the shop's real database.
SIGNATURES = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "rpc_signatures.json"), encoding="utf-8"))["functions"]


def signature_problem(name: str, a) -> str:
    sig = SIGNATURES.get(name)
    if sig is None:
        return ""
    allowed, required = {x["name"] for x in sig}, {x["name"] for x in sig if x["required"]}
    if not isinstance(a, dict):
        return f"Could not find the function public.{name} (the body must be a JSON object of named arguments)"
    if set(a) - allowed or required - set(a):
        return f"Could not find the function public.{name}({','.join(sorted(a))}) in the schema cache"
    return ""


async def rpc(request: Request) -> Response:
    name = request.path_params["name"]
    w = who(request)
    a = await request.json() if await request.body() else {}
    CALLS.append(f"RPC {name}")
    bad = signature_problem(name, a)
    if bad:
        CALLS.append(f"RPC-BAD-SIGNATURE {name}")
        return err(bad, 404, "PGRST202")
    table = {
        "change_stock": rpc_change_stock, "save_product": rpc_save_product, "save_product_with_bill": rpc_save_product_with_bill, "set_product_published": rpc_set_published,
        "submit_review": rpc_submit_review, "submit_enquiry": rpc_submit_enquiry, "list_team": rpc_list_team,
        "create_staff": rpc_create_staff, "set_staff_permissions": rpc_set_staff_permissions, "set_staff_active": rpc_set_staff_active,
        "reset_staff_password": rpc_reset_staff_password, "save_settings": rpc_save_settings,
        "list_customers": rpc_list_customers, "create_sale": rpc_create_sale,
        "record_customer_payment": rpc_record_customer_payment, "cancel_sale": rpc_cancel_sale,
        "save_shop_location": rpc_save_shop_location,
        "get_invoice_settings": rpc_get_invoice_settings, "save_invoice_settings": rpc_save_invoice_settings, "create_invoice": rpc_create_invoice,
        "get_invoice": rpc_get_invoice, "list_invoices": rpc_list_invoices, "list_payments": rpc_list_payments, "payment_summary": rpc_payment_summary,
        "get_payment_record": rpc_get_payment_record, "record_invoice_payment": rpc_record_invoice_payment,
        "void_payment_record": rpc_void_payment_record, "correct_payment_record": rpc_correct_payment_record,
        "update_invoice_details": rpc_update_invoice_details, "cancel_invoice": rpc_cancel_invoice,
        "receive_customer_payment": rpc_receive_customer_payment, "reorder_gallery": rpc_reorder_gallery,
        "get_whatsapp_settings": rpc_get_whatsapp_settings, "get_whatsapp_status": rpc_get_whatsapp_status,
        "save_whatsapp_settings": rpc_save_whatsapp_settings, "set_customer_whatsapp": rpc_set_customer_whatsapp,
        "whatsapp_history": rpc_whatsapp_history,
    }
    if name in table:
        return await table[name](w, a)
    if name == "get_best_sellers":
        return JSONResponse([])
    if name in ("dashboard_summary", "sales_trend"):
        if not w["owner"]:
            return err("forbidden", 403, "42501")
        return JSONResponse({"today_sales": 0, "today_bills": 0, "month_sales": 0, "total_products": len(STATE["products"])} if name == "dashboard_summary" else [])
    if name == "log_login":
        return JSONResponse(None)
    return err(f"unknown rpc {name}", 404, "PGRST202")


# --------------------------------------------------------------------------- storage + control
async def storage_upload(request: Request) -> Response:
    w = who(request)
    path = request.path_params["path"]
    if not has_perm(w, "products") or not path.startswith("products/"):
        return JSONResponse({"error": "Unauthorized", "message": "new row violates row-level security policy"}, status_code=403)
    if path in STORAGE:
        return JSONResponse({"error": "Duplicate", "message": "The resource already exists"}, status_code=409)
    STORAGE[path] = (await request.body(), request.headers.get("content-type", "application/octet-stream"))
    return JSONResponse({"Key": f"shop-images/{path}"})


async def storage_public(request: Request) -> Response:
    item = STORAGE.get(request.path_params["path"])
    if not item:
        return Response(status_code=404)
    return Response(item[0], media_type=item[1], headers={"Access-Control-Allow-Origin": "*"})


async def storage_remove(request: Request) -> Response:
    w = who(request)
    if not has_perm(w, "products"):
        return JSONResponse({"message": "denied"}, status_code=403)
    for p in (await request.json()).get("prefixes", []):
        STORAGE.pop(p, None)
    return JSONResponse([])


async def control(request: Request) -> Response:
    name = request.path_params["name"]
    if name == "reset":
        reset(); STORAGE.clear(); CALLS.clear(); TOKENS.clear(); REFRESH.clear(); SIGNED.clear()
        WA.update(mode="ok", sent=[], counter=0, hang_seconds=6.0)
        return JSONResponse({"ok": True})
    if name == "wa_mode":  # how the fake Meta behaves: ok | token_missing | token_invalid | template_problem | recipient_not_on_whatsapp | rate_limited | hang
        WA["mode"] = request.query_params.get("mode", "ok")
        if request.query_params.get("hang"):
            WA["hang_seconds"] = float(request.query_params["hang"])
        return JSONResponse({"mode": WA["mode"]})
    if name == "wa_sent":  # what the fake Meta was asked to deliver
        return JSONResponse(WA["sent"])
    if name == "wa_status":  # a delivery status from Meta's webhook: ?wa_id=<id>&status=delivered|read|failed
        m = next((x for x in STATE["whatsapp_messages"] if x.get("wa_message_id") == request.query_params.get("wa_id")), None)
        if not m:
            return JSONResponse({"matched": False})
        wa_apply(m, request.query_params.get("status", ""), {"code": "131026", "text": "Message undeliverable"})
        return JSONResponse({"matched": True, "status": m["status"]})
    if name == "ws_drop":
        for s in list(SOCKETS):
            await s["ws"].close(code=1012)
        return JSONResponse({"closed": True})
    if name == "ws_block":
        BLOCK_WS["on"] = request.query_params.get("on") == "1"
        return JSONResponse(BLOCK_WS)
    if name == "calls":
        return JSONResponse(CALLS)
    if name == "sockets":
        return JSONResponse(len(SOCKETS))
    if name == "storage":
        return JSONResponse(sorted(STORAGE))
    if name.startswith("db_"):
        return JSONResponse(STATE.get(name[3:], []))
    if name == "price":  # change a variant's selling price as if another device did it
        for v in STATE["product_variants"]:
            if v["id"] == request.query_params["variant"]:
                v["selling_price"] = float(request.query_params["price"])
        await emit("product_variants", "UPDATE")
        return JSONResponse({"ok": True})
    if name == "stock":  # set a variant's quantity as if another device did it
        await set_qty(request.query_params["variant"], float(request.query_params["qty"]))
        return JSONResponse({"ok": True})
    return JSONResponse({"unknown": name}, status_code=404)


async def options(request: Request) -> Response:
    return Response(status_code=204)


async def cors(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "*"
    resp.headers["Access-Control-Allow-Methods"] = "*"
    return resp


from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware

app = Starlette(
    middleware=[Middleware(BaseHTTPMiddleware, dispatch=cors)],
    routes=[
        Route("/auth/v1/token", auth_token, methods=["POST"]),
        Route("/auth/v1/user", auth_user, methods=["PUT"]),
        Route("/auth/v1/logout", lambda r: Response(status_code=204), methods=["POST"]),
        Route("/rest/v1/rpc/{name}", rpc, methods=["POST"]),
        Route("/functions/v1/whatsapp-send", fn_whatsapp_send, methods=["POST", "OPTIONS"]),
        Route("/rest/v1/{table}", rest, methods=["GET", "POST", "PATCH", "DELETE"]),
        Route("/storage/v1/object/shop-images/{path:path}", storage_upload, methods=["POST"]),
        Route("/storage/v1/object/shop-images", storage_remove, methods=["DELETE"]),
        Route("/storage/v1/object/public/shop-images/{path:path}", storage_public, methods=["GET"]),
        Route("/storage/v1/object/sign/mas-gallery/{path:path}", gal_signed_get, methods=["GET"]),
        Route("/storage/v1/object/sign/mas-gallery", gal_sign, methods=["POST"]),
        Route("/storage/v1/object/mas-gallery/{path:path}", gal_upload, methods=["POST"]),
        Route("/storage/v1/object/mas-gallery", gal_remove, methods=["DELETE"]),
        WebSocketRoute("/realtime/v1/websocket", realtime),
        Route("/__{name}", control, methods=["GET", "POST"]),
    ],
)

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else 54321, log_level="warning")
