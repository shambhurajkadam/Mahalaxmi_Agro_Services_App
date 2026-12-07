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
import re
import sys
import time
import uuid
from datetime import datetime, timezone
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
CAT_NAMES = ["Fertilizers", "Water Soluble Fertilizers", "Pesticides", "Insecticides", "Fungicides", "Herbicides", "Seeds",
             "Micronutrients", "Plant Growth Regulators", "Bio Fertilizers", "Bio Pesticides", "Drip Irrigation", "Agricultural Equipment"]
CAT_MR = ["रासायनिक खते", "पाण्यात विरघळणारी खते", "कीडनाशके", "कीटकनाशके", "बुरशीनाशके", "तणनाशके", "बियाणे", "सूक्ष्म अन्नद्रव्ये",
          "वाढ नियंत्रक", "जैविक खते", "जैविक कीडनाशके", "ठिबक सिंचन", "शेती अवजारे"]

STATE: dict = {}
SOCKETS: list[dict] = []
BLOCK_WS = {"on": False}
TOKENS: dict[str, str] = {}
REFRESH: dict[str, str] = {}
STORAGE: dict[str, tuple[bytes, str]] = {}
CALLS: list[str] = []


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def reset() -> None:
    STATE.clear()
    cats = [{"id": f"cat-{i}", "name_en": n, "name_mr": CAT_MR[i], "name_hi": n, "icon": "", "sort_order": i, "is_active": True} for i, n in enumerate(CAT_NAMES)]
    STATE.update(
        categories=cats, brands=[], products=[], product_variants=[], inventory=[], product_costs=[], product_images=[],
        product_reviews=[], product_review_contacts=[], customers=[], sales=[], customer_ledger=[], stock_movements=[], batches=[], enquiries=[], notifications=[],
        catalog_signal=[{"id": 1, "changed_at": now()}],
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
            {"user_id": STAFF_STOCK_ID, "can_products": False, "can_stock": True, "can_billing": False, "can_customers": False, "can_purchases": False, "can_credit": False},
            {"user_id": STAFF_PROD_ID, "can_products": True, "can_stock": False, "can_billing": False, "can_customers": False, "can_purchases": False, "can_credit": False},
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


ANON_TABLES = {"catalog_view", "categories", "settings", "product_images", "product_reviews", "catalog_signal", "public_stock", "brands"}


def table_rows(name: str, w: dict) -> list[dict] | None:
    """Rows this caller may see (None = no access at all)."""
    if name == "catalog_view":
        return catalog_view()
    if name == "public_stock":
        return public_stock()
    if name not in STATE:
        return None
    rows = STATE[name]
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
              "brands": "products", "settings": None, "enquiries": None, "product_reviews": None}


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
            if table == "categories":  # column defaults of the real table
                r.setdefault("is_active", True)
                r.setdefault("icon", "package")
                r.setdefault("sort_order", 100)
            STATE[table].append(r)
        await emit(table, "INSERT")
        return JSONResponse(rows, status_code=201)
    if request.method == "PATCH":
        body = await request.json()
        changed = []
        for r in STATE[table]:
            if all(match(r, k, c) for k, c in params.items() if k not in ("select",)):
                r.update(body)
                changed.append(r)
        await signal_if_hidden(table, changed, body)
        await emit(table, "UPDATE")
        return JSONResponse(copy.deepcopy(changed))
    if request.method == "DELETE":
        gone = [r for r in STATE[table] if all(match(r, k, c) for k, c in params.items() if k != "select")]
        STATE[table] = [r for r in STATE[table] if r not in gone]
        await emit(table, "DELETE")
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


async def rpc_save_product(w: dict, a: dict) -> Response:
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
        for k in ("products", "stock", "billing", "customers", "purchases", "credit"):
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
    STATE["staff"].append({"user_id": uid, **{f"can_{k}": bool(perms.get(k)) for k in ("products", "stock", "billing", "customers", "purchases", "credit")}})
    return JSONResponse(uid)


async def rpc_set_staff_permissions(w: dict, a: dict) -> Response:
    if not w["owner"]:
        return err("permission_denied: owner only", 403, "42501")
    row = next((s for s in STATE["staff"] if s["user_id"] == a["p_user_id"]), None)
    if not row:
        return err("staff_not_found")
    for k, v in (a.get("p_perms") or {}).items():
        if k in ("products", "stock", "billing", "customers", "purchases", "credit"):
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
                    "village": c.get("village"), "balance": balance_of(c["id"])})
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


async def rpc(request: Request) -> Response:
    name = request.path_params["name"]
    w = who(request)
    a = await request.json() if await request.body() else {}
    CALLS.append(f"RPC {name}")
    table = {
        "change_stock": rpc_change_stock, "save_product": rpc_save_product, "set_product_published": rpc_set_published,
        "submit_review": rpc_submit_review, "submit_enquiry": rpc_submit_enquiry, "list_team": rpc_list_team,
        "create_staff": rpc_create_staff, "set_staff_permissions": rpc_set_staff_permissions, "set_staff_active": rpc_set_staff_active,
        "reset_staff_password": rpc_reset_staff_password, "save_settings": rpc_save_settings,
        "list_customers": rpc_list_customers, "create_sale": rpc_create_sale,
        "record_customer_payment": rpc_record_customer_payment, "cancel_sale": rpc_cancel_sale,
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
        reset(); STORAGE.clear(); CALLS.clear(); TOKENS.clear(); REFRESH.clear()
        return JSONResponse({"ok": True})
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
        Route("/rest/v1/{table}", rest, methods=["GET", "POST", "PATCH", "DELETE"]),
        Route("/storage/v1/object/shop-images/{path:path}", storage_upload, methods=["POST"]),
        Route("/storage/v1/object/shop-images", storage_remove, methods=["DELETE"]),
        Route("/storage/v1/object/public/shop-images/{path:path}", storage_public, methods=["GET"]),
        WebSocketRoute("/realtime/v1/websocket", realtime),
        Route("/__{name}", control, methods=["GET", "POST"]),
    ],
)

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else 54321, log_level="warning")
