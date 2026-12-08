"""Which version of the app is running, so a phone that kept an old copy can tell the owner and the farmer
"a newer version is ready". Plain Python (no Reflex, no network), used by serve.py and the tests.

serve.py runs this once when the server starts, on the pages that were built into the Docker image:

  * works out a version id for this deploy (the Git commit Render provides, else a fingerprint of the built files),
  * writes /version.json  ({"version": "<id>"}) which the phone asks for,
  * puts the same id into every page (<meta name="app-version">), so a phone knows which version it loaded,
  * adds the id to the address of /update.js so a phone never keeps an old copy of the checker itself.

The checker is assets/update.js. It never reloads by itself: it shows "New version ready - Update now".
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

META_MARK = 'name="app-version"'
_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_HEX = re.compile(r"^[0-9a-f]{7,40}$")
_SCRIPT = re.compile(r"/update\.js(?:\?v=[A-Za-z0-9._-]*)?(?=[\"'])")


def valid_version(value: str) -> bool:
    return bool(_ID.match(value or ""))


def compute_version(build_dir: Path, commit: str = "") -> str:
    """The Git commit (first 10 characters) when the host gives one; otherwise a fingerprint of the names of
    the built files (Reflex puts a content hash in every name, so a changed build gives a new id)."""
    commit = (commit or "").strip().lower()
    if _HEX.match(commit):
        return commit[:10]
    names = sorted(
        str(p.relative_to(build_dir)).replace("\\", "/")
        for p in (build_dir / "assets").rglob("*")
        if p.is_file() and not p.name.endswith((".gz", ".br", ".zst"))
    ) if (build_dir / "assets").exists() else []
    return "b" + hashlib.sha1("\n".join(names).encode("utf-8")).hexdigest()[:9]


def version_json(version: str) -> str:
    return json.dumps({"version": version})


def transform_html(html: str, version: str) -> str:
    """The page with this version's meta tag and the versioned address of /update.js. Running it twice gives
    the same result."""
    if not valid_version(version):
        return html
    html = _SCRIPT.sub(f"/update.js?v={version}", html)
    tag = f'<meta {META_MARK} content="{version}"/>'
    if META_MARK in html:
        html = re.sub(r'<meta name="app-version" content="[^"]*"\s*/?>', tag, html, count=1)
    elif "</head>" in html:
        html = html.replace("</head>", tag + "</head>", 1)
    elif "<head>" in html:
        html = html.replace("<head>", "<head>" + tag, 1)
    return html
