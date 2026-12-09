"""Small async client for Supabase Auth and the REST (PostgREST) API.

Only the publishable key plus the signed-in user's own token are ever sent.
Row Level Security in the database decides what each caller may read or change,
so nothing here trusts a role sent by the browser."""

from __future__ import annotations

from typing import Any

import httpx

from . import config


class SupabaseError(Exception):
    """A failed Supabase call. `code` is a short machine-friendly string."""

    def __init__(self, message: str, *, status: int = 0, code: str = ""):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


_client: httpx.AsyncClient | None = None
_transport: httpx.AsyncBaseTransport | None = None


def set_transport(transport: httpx.AsyncBaseTransport | None) -> None:
    """Tests only: route every call through a fake transport."""
    global _client, _transport
    _transport = transport
    _client = None


def _http() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(config.HTTP_TIMEOUT_SECONDS, connect=5.0),
            transport=_transport,
        )
    return _client


def _headers(token: str | None, extra: dict[str, str] | None = None) -> dict[str, str]:
    headers = {"apikey": config.SUPABASE_PUBLISHABLE_KEY, "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if extra:
        headers.update(extra)
    return headers


def _raise(resp: httpx.Response) -> None:
    try:
        body = resp.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    # PostgREST: {code, message}. GoTrue: {error_code, msg}.
    code = str(body.get("error_code") or body.get("code") or "")
    message = str(body.get("message") or body.get("msg") or body.get("error_description") or resp.text[:200])
    raise SupabaseError(message, status=resp.status_code, code=code)


async def _request(
    method: str,
    path: str,
    *,
    token: str | None = None,
    params: dict[str, Any] | None = None,
    json: Any = None,
    content: bytes | None = None,
    extra_headers: dict[str, str] | None = None,
) -> Any:
    try:
        resp = await _http().request(
            method,
            f"{config.SUPABASE_URL}{path}",
            params=params,
            json=json if content is None else None,
            content=content,
            headers=_headers(token, extra_headers),
        )
    except httpx.HTTPError as exc:  # timeouts, DNS, connection resets
        raise SupabaseError(str(exc) or exc.__class__.__name__, status=0, code="network") from exc
    if resp.status_code >= 400:
        _raise(resp)
    if not resp.content:
        return None
    try:
        return resp.json()
    except ValueError:
        return None


# ----------------------------------------------------------------- database
async def select(table: str, params: dict[str, Any], token: str | None = None) -> list[dict[str, Any]]:
    data = await _request("GET", f"/rest/v1/{table}", token=token, params=params)
    return data if isinstance(data, list) else []


async def rpc(name: str, args: dict[str, Any] | None = None, token: str | None = None) -> Any:
    return await _request("POST", f"/rest/v1/rpc/{name}", token=token, json=args or {})


async def insert(table: str, rows: Any, token: str | None = None) -> list[dict[str, Any]]:
    data = await _request(
        "POST", f"/rest/v1/{table}", token=token, json=rows, extra_headers={"Prefer": "return=representation"}
    )
    return data if isinstance(data, list) else []


async def update(table: str, params: dict[str, Any], values: dict[str, Any], token: str | None = None) -> list[dict[str, Any]]:
    """PATCH rows matching `params` (PostgREST filters). Returns the changed rows, so an
    empty list means Row Level Security (or the filter) matched nothing."""
    data = await _request(
        "PATCH", f"/rest/v1/{table}", token=token, params=params, json=values,
        extra_headers={"Prefer": "return=representation"},
    )
    return data if isinstance(data, list) else []


async def delete(table: str, params: dict[str, Any], token: str | None = None) -> list[dict[str, Any]]:
    data = await _request(
        "DELETE", f"/rest/v1/{table}", token=token, params=params, extra_headers={"Prefer": "return=representation"}
    )
    return data if isinstance(data, list) else []


# ----------------------------------------------------------- Edge Functions
async def call_function(name: str, body: dict[str, Any], token: str | None = None, timeout: float | None = None) -> dict[str, Any]:
    """POST to one of our Supabase Edge Functions as the signed-in person.

    A function answers with JSON even when it refuses (`{"ok": false, "error": "<code>"}`), so a 4xx answer is returned to the
    caller, not raised. Only a network failure raises (SupabaseError code 'network'): the caller then does not know whether the
    function did its work, and must look at the log before doing it again."""
    try:
        resp = await _http().request(
            "POST", f"{config.SUPABASE_URL}/functions/v1/{name}", json=body, headers=_headers(token), timeout=timeout or config.FUNCTION_TIMEOUT_SECONDS
        )
    except httpx.HTTPError as exc:
        raise SupabaseError(str(exc) or exc.__class__.__name__, status=0, code="network") from exc
    try:
        data = resp.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        return {"ok": False, "error": "server_error", "http_status": resp.status_code}
    if resp.status_code == 401 and data.get("error") in (None, "", "not_authenticated"):
        data["error"] = "not_authenticated"
    data.setdefault("ok", resp.status_code < 400)
    return data


# ------------------------------------------------------------------ storage
async def storage_upload(path: str, data: bytes, content_type: str, token: str, bucket: str | None = None) -> None:
    """Upload one object (the shop-images bucket unless another is named). The bucket's policies decide who may."""
    await _request(
        "POST",
        f"/storage/v1/object/{bucket or config.IMAGE_BUCKET}/{path}",
        token=token,
        content=data,
        extra_headers={"Content-Type": content_type, "x-upsert": "false", "Cache-Control": "max-age=31536000"},
    )


async def storage_remove(paths: list[str], token: str, bucket: str | None = None) -> None:
    if paths:
        await _request(
            "DELETE", f"/storage/v1/object/{bucket or config.IMAGE_BUCKET}", token=token, json={"prefixes": paths}
        )


async def storage_sign(bucket: str, paths: list[str], token: str | None = None, expires: int = 7200) -> dict[str, str]:
    """Temporary links for private files, as {path: full URL}. The bucket's policy decides which paths the
    caller may get (a farmer only gets published photos); refused or missing paths are simply left out."""
    paths = [p for p in dict.fromkeys(paths) if p]
    if not paths:
        return {}
    data = await _request(
        "POST", f"/storage/v1/object/sign/{bucket}", token=token, json={"expiresIn": expires, "paths": paths}
    )
    out: dict[str, str] = {}
    for item in data if isinstance(data, list) else []:
        link = item.get("signedURL") or item.get("signedUrl")
        if item.get("path") and link and not item.get("error"):
            out[str(item["path"])] = f"{config.SUPABASE_URL}/storage/v1{link}" if str(link).startswith("/") else str(link)
    return out


# --------------------------------------------------------------------- auth
async def sign_in_password(email: str, password: str) -> dict[str, Any]:
    return await _request(
        "POST", "/auth/v1/token", params={"grant_type": "password"}, json={"email": email, "password": password}
    )


async def refresh_session(refresh_token: str) -> dict[str, Any]:
    return await _request(
        "POST", "/auth/v1/token", params={"grant_type": "refresh_token"}, json={"refresh_token": refresh_token}
    )


async def sign_up(email: str, password: str, redirect_to: str = "") -> dict[str, Any]:
    params = {"redirect_to": redirect_to} if redirect_to else None
    return await _request("POST", "/auth/v1/signup", params=params, json={"email": email, "password": password})


async def send_password_reset(email: str, redirect_to: str = "") -> None:
    params = {"redirect_to": redirect_to} if redirect_to else None
    await _request("POST", "/auth/v1/recover", params=params, json={"email": email})


async def update_password(recovery_token: str, new_password: str) -> None:
    await _request("PUT", "/auth/v1/user", token=recovery_token, json={"password": new_password})


async def sign_out(token: str) -> None:
    try:
        await _request("POST", "/auth/v1/logout", token=token, params={"scope": "local"})
    except SupabaseError:
        pass  # the local session is cleared either way
