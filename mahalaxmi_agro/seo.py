"""Search-engine helpers. Plain Python: no Reflex, no network, so serve.py and the tests can use it.

serve.py runs these once when the server starts, on the pages that were built into the Docker image:

  * writes robots.txt (with the sitemap address of this site),
  * adds the shop's details (schema.org "Store") to the home page for Google,
  * adds the Google Search Console code, when GOOGLE_SITE_VERIFICATION is set,
  * replaces the address that was used while building with the real public address.

Only facts the owner gave are used: name, phone, address. No opening hours, ratings or coordinates.
"""
from __future__ import annotations

import json
import re

from . import config

# The address used while building the pages (config.PREVIEW_BASE default). Replaced at start-up.
BUILD_ORIGIN = "https://mahalaxmi-agro-shop.onrender.com"

STREET = "Wathar Phata, Wathar Ni."
LOCALITY = "Satara"
REGION = "Maharashtra"
COUNTRY = "IN"
DESCRIPTION_EN = "Fertilizers, pesticides, seeds and farm supplies."

_TOKEN = re.compile(r"^[A-Za-z0-9_-]{16,128}$")
JSONLD_MARK = 'data-seo="store"'
VERIFY_MARK = 'name="google-site-verification"'


def robots_txt(origin: str) -> str:
    """Public pages may be crawled. Owner pages may not. /login stays crawlable so a search engine can
    read its `noindex` tag (a page that is blocked in robots.txt can never show that tag)."""
    lines = ["User-agent: *", "Allow: /", "Disallow: /admin", ""]
    if origin:
        lines.append(f"Sitemap: {origin.rstrip('/')}/sitemap.xml")
        lines.append("")
    return "\n".join(lines)


def store_json_ld(origin: str) -> dict:
    base = origin.rstrip("/")
    return {
        "@context": "https://schema.org",
        "@type": "Store",
        "name": config.SHOP_NAME_EN,
        "alternateName": config.SHOP_NAME_MR,
        "description": DESCRIPTION_EN,
        "url": f"{base}/",
        "image": f"{base}/og-image.jpg",
        "logo": f"{base}/icon-512.png",
        "telephone": config.SHOP_PHONE,
        "address": {
            "@type": "PostalAddress",
            "streetAddress": STREET,
            "addressLocality": LOCALITY,
            "addressRegion": REGION,
            "addressCountry": COUNTRY,
        },
    }


def json_ld_tag(origin: str) -> str:
    # "<" is escaped so no value can ever close the script tag.
    body = json.dumps(store_json_ld(origin), ensure_ascii=False, indent=2).replace("<", "\\u003c")
    return f'<script type="application/ld+json" {JSONLD_MARK}>{body}</script>'


def valid_verification_token(token: str) -> bool:
    return bool(_TOKEN.match(token or ""))


def verification_tag(token: str) -> str:
    if not valid_verification_token(token):
        return ""
    return f'<meta {VERIFY_MARK} content="{token}"/>'


def _insert_in_head(html: str, fragment: str) -> str:
    if not fragment:
        return html
    if "</head>" in html:
        return html.replace("</head>", fragment + "</head>", 1)
    if "<head>" in html:
        return html.replace("<head>", "<head>" + fragment, 1)
    return html


def transform_html(html: str, origin: str, *, is_home: bool, verification: str = "") -> str:
    """Return the page with the real public address, and (home page only) the shop details and the
    Search Console code. Running it twice gives the same result."""
    if origin and origin.rstrip("/") != BUILD_ORIGIN:
        html = html.replace(BUILD_ORIGIN, origin.rstrip("/"))
    if is_home:
        if JSONLD_MARK not in html:
            html = _insert_in_head(html, json_ld_tag(origin or BUILD_ORIGIN))
        if VERIFY_MARK not in html:
            html = _insert_in_head(html, verification_tag(verification))
    return html
