"""Production start for a small host (for example Render's 512 MB plan).

The phone-screen part of the app (the JavaScript bundle) is built once, while the Docker image
is built (see Dockerfile). Building it again on every start would need more memory than a small
host has, so this script only:

  1. points the already-built bundle at this site's public address, and
  2. starts the Python backend, which also serves the bundle (one address, one port).

Environment:
  PORT        port to listen on (the host sets this)
  SITE_URL    public address, e.g. https://mahalaxmi-agro.onrender.com
              (Render also provides RENDER_EXTERNAL_URL, which is used when SITE_URL is empty)
  GOOGLE_SITE_VERIFICATION
              optional: the code from Google Search Console ("HTML tag" method), only the content value.
              It is added to the home page when the server starts.
  RENDER_GIT_COMMIT
              provided by Render; its first 10 characters become the app version that phones compare
              (/version.json). Without it a fingerprint of the built files is used.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

BUILD_DIR = Path(".web/build/client")
# The bundle is built with Reflex's default address (http://localhost:8000, ws://localhost:8000).
# Any localhost port is accepted so a different build port cannot leave the old address behind.
BAKED = re.compile(r"\b(ws|http)://localhost:\d+")


def public_origin() -> str:
    raw = (os.environ.get("SITE_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
    if not raw:
        return ""
    if "://" not in raw:
        raw = "https://" + raw
    return raw


def point_bundle_at(origin: str) -> int:
    """Rewrite the backend address inside the built JavaScript. Returns the number of files changed."""
    if not origin:
        return 0
    parsed = urlparse(origin)
    ws_scheme = "wss" if parsed.scheme == "https" else "ws"
    changed = 0
    for path in list(BUILD_DIR.rglob("reflex-env-*.js")) + list(BUILD_DIR.glob("sitemap.xml")):
        text = path.read_text(encoding="utf-8")
        new = BAKED.sub(lambda m: f"{ws_scheme}://{parsed.netloc}" if m.group(1) == "ws" else origin, text)
        if new != text:
            path.write_text(new, encoding="utf-8")
            changed += 1
        # pre-compressed copies would still carry the old address
        for ext in (".gz", ".br", ".zst"):
            sibling = path.with_name(path.name + ext)
            if sibling.exists():
                sibling.unlink()
    return changed


def prepare_search_files(origin: str, verification: str) -> int:
    """robots.txt, the shop details for Google, the Search Console code and the real public address,
    written into the pages that were built into the image. Returns the number of files written."""
    from mahalaxmi_agro import seo

    written = 0
    robots = BUILD_DIR / "robots.txt"
    robots.write_text(seo.robots_txt(origin), encoding="utf-8")
    written += 1
    for path in BUILD_DIR.rglob("*.html"):
        text = path.read_text(encoding="utf-8")
        new = seo.transform_html(text, origin, is_home=(path == BUILD_DIR / "index.html"), verification=verification)
        if new != text:
            path.write_text(new, encoding="utf-8")
            written += 1
            for ext in (".gz", ".br", ".zst"):
                sibling = path.with_name(path.name + ext)
                if sibling.exists():
                    sibling.unlink()
    return written


def prepare_version_files(version: str) -> int:
    """/version.json and the version id inside every built page. Returns the number of files written."""
    from mahalaxmi_agro import appversion

    (BUILD_DIR / "version.json").write_text(appversion.version_json(version), encoding="utf-8")
    written = 1
    for path in BUILD_DIR.rglob("*.html"):
        text = path.read_text(encoding="utf-8")
        new = appversion.transform_html(text, version)
        if new != text:
            path.write_text(new, encoding="utf-8")
            written += 1
            for ext in (".gz", ".br", ".zst"):
                sibling = path.with_name(path.name + ext)
                if sibling.exists():
                    sibling.unlink()
    return written


def main() -> None:
    if not BUILD_DIR.exists():
        sys.exit("The frontend is not built. Run `reflex export --frontend-only --no-zip` first (the Dockerfile does).")
    origin = public_origin()
    n = point_bundle_at(origin)
    print(f"serve.py: bundle points at {origin or 'the address it was built with (SITE_URL not set)'} ({n} files updated)", flush=True)
    verification = (os.environ.get("GOOGLE_SITE_VERIFICATION") or "").strip()
    from mahalaxmi_agro import seo

    if verification and not seo.valid_verification_token(verification):
        print("serve.py: GOOGLE_SITE_VERIFICATION is not a valid Search Console code and was ignored", flush=True)
        verification = ""
    m = prepare_search_files(origin, verification)
    print(f"serve.py: search files ready ({m} files written, Search Console code {'added' if verification else 'not set'})", flush=True)
    from mahalaxmi_agro import appversion

    version = appversion.compute_version(BUILD_DIR, os.environ.get("RENDER_GIT_COMMIT", ""))
    k = prepare_version_files(version)
    print(f"serve.py: app version {version} ({k} files written)", flush=True)
    port = int(os.environ.get("PORT", "8000"))

    from reflex_base import constants
    from reflex.utils import exec as rexec

    rexec.run_backend_prod("0.0.0.0", port, constants.LogLevel.WARNING, True)


if __name__ == "__main__":
    main()
