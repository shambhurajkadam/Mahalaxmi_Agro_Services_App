"""Settings for one shop. A second shop (Shambhuraj Krushi Seva Kendra) uses the
same code with different environment values and its own Supabase project."""

import os
import re

try:  # optional: read a local .env file when running on a server or PC
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover - dotenv is optional
    pass


def _env(name: str, default: str = "") -> str:
    value = os.environ.get(name)
    return value.strip() if value and value.strip() else default


# --- Supabase (publishable key only; the service key is never used here) ---
SUPABASE_URL = _env("SUPABASE_URL", "https://ucfxsnquidfjmbytjmrc.supabase.co").rstrip("/")
SUPABASE_PUBLISHABLE_KEY = _env(
    "SUPABASE_PUBLISHABLE_KEY", "sb_publishable_P4RpGaXO33DnBYR6GLYAgQ_K4-blatG"
)
IMAGE_BUCKET = "shop-images"
GALLERY_BUCKET = "mas-gallery"  # private; farmers only get short-lived links to published photos

# People sign in with a Login ID (for example "jayvantrao nevse"), not an email address.
# The ID is turned into a private address on this name so Supabase Auth can store it.
LOGIN_EMAIL_DOMAIN = _env("LOGIN_EMAIL_DOMAIN", "login.mahalaxmi-agro.app").lower()

# Public address of this app, e.g. https://mahalaxmi-agro.onrender.com (no slash at the end).
# Needed for the password-reset and email-confirmation links to come back here.
SITE_URL = _env("SITE_URL", "").rstrip("/")
# Address used inside link previews (WhatsApp, Facebook), which must be a full address.
PREVIEW_BASE = SITE_URL or "https://mahalaxmi-agro-shop.onrender.com"

# --- Shop identity: fallbacks used until the public `settings` table is read ---
SHOP_NAME_MR = _env("SHOP_NAME_MR", "महालक्ष्मी ॲग्रो सर्व्हिसेस")
SHOP_NAME_EN = _env("SHOP_NAME_EN", "Mahalaxmi Agro Services")
SHOP_PHONE = _env("SHOP_PHONE", "+91 7774067302")
SHOP_WHATSAPP = _env("SHOP_WHATSAPP", "917774067302")
SHOP_ADDRESS_MR = _env("SHOP_ADDRESS_MR", "वाठार फाटा")
SHOP_ADDRESS_EN = _env("SHOP_ADDRESS_EN", "Wathar Phata")

# --- Map: the owner can paste exact coordinates in Settings; until then Google Maps searches
# for the shop name and address, so no pin is invented.
SHOP_LAT = _env("SHOP_LAT", "")
SHOP_LNG = _env("SHOP_LNG", "")
SHOP_MAP_QUERY = _env("SHOP_MAP_QUERY", "Mahalaxmi Agro Services, Wathar Phata, Wathar Nimbalkar, Satara, Maharashtra")

# --- Google Maps (browser key). Set GOOGLE_MAPS_API_KEY on the host (VITE_GOOGLE_MAPS_API_KEY is accepted too).
# It must be a key restricted to this site's address and to the Maps JavaScript API + Geocoding API.
# It is read when the server starts and sent to the visitor's browser, never saved in the code.
# With no key the page shows the plain Google Maps embed, so the shop is still easy to find.
GOOGLE_MAPS_API_KEY = _env("GOOGLE_MAPS_API_KEY") or _env("VITE_GOOGLE_MAPS_API_KEY")
GOOGLE_MAPS_MAP_ID = _env("GOOGLE_MAPS_MAP_ID", "DEMO_MAP_ID")

# Live updates (Supabase Realtime) use the same project; tests can point this elsewhere.
REALTIME_BASE = _env("REALTIME_BASE", "")

DEFAULT_LANGUAGE = "mr"
LANGUAGES = ("mr", "hi", "en")

# How often the open catalogue page re-reads live stock and prices (seconds).
CATALOG_REFRESH_SECONDS = 10
DASHBOARD_REFRESH_SECONDS = 60
GALLERY_REFRESH_SECONDS = 45 * 60  # also renews the short-lived photo links (valid for 2 hours)
HTTP_TIMEOUT_SECONDS = 8.0
# Sending an invoice on WhatsApp (PDF upload + message) can take longer than an ordinary database call.
FUNCTION_TIMEOUT_SECONDS = float(_env("FUNCTION_TIMEOUT_SECONDS", "60"))
# How long a signed-in team member's role and permissions are trusted before they are read again,
# so a change made by the owner reaches staff who are already signed in.
PROFILE_REFRESH_SECONDS = float(_env("PROFILE_REFRESH_SECONDS", "20"))


def image_url(path: str | None) -> str:
    """Public link of an uploaded product image, or '' when there is none."""
    if not path:
        return ""
    return f"{SUPABASE_URL}/storage/v1/object/public/{IMAGE_BUCKET}/{path.lstrip('/')}"


def login_email(login_id: str) -> str:
    """'Jayvantrao Nevse' -> 'jayvantrao.nevse@login.mahalaxmi-agro.app'. A real email address
    (anything with an @) is used as typed."""
    raw = (login_id or "").strip().lower()
    if "@" in raw:
        return raw
    slug = re.sub(r"[^a-z0-9._-]", "", re.sub(r"\s+", ".", raw)).strip(".")
    return f"{slug}@{LOGIN_EMAIL_DOMAIN}" if slug else ""
