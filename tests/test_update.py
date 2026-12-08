"""'A new version is ready' (no browser, no network):  python tests/test_update.py"""
import importlib.util, json, os, re, sys, tempfile, pathlib
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from mahalaxmi_agro import appversion, i18n

n = 0
def check(name, cond, extra=None):
    global n
    assert cond, "FAILED: " + name + (f"  [{extra}]" if extra else "")
    n += 1

# version id
check("a Render commit gives its first 10 characters", appversion.compute_version(pathlib.Path("/nonexistent"), "0123456789abcdef0123456789abcdef01234567") == "0123456789")
check("a commit in capitals is accepted", appversion.compute_version(pathlib.Path("/nonexistent"), "ABCDEF1234567890") == "abcdef1234")
check("a junk commit is ignored", appversion.compute_version(pathlib.Path("/nonexistent"), "not-a-commit!").startswith("b"))
with tempfile.TemporaryDirectory() as d:
    b = pathlib.Path(d); (b / "assets").mkdir()
    (b / "assets" / "entry-AAA111.js").write_text("a"); (b / "assets" / "root-BBB222.js").write_text("b")
    v1 = appversion.compute_version(b, "")
    check("without a commit a fingerprint of the built files is used", v1.startswith("b") and len(v1) == 10 and appversion.valid_version(v1), v1)
    check("the same build gives the same id every start", appversion.compute_version(b, "") == v1)
    (b / "assets" / "entry-AAA111.js.gz").write_bytes(b"x")
    check("compressed copies do not change the id", appversion.compute_version(b, "") == v1)
    (b / "assets" / "entry-CCC333.js").write_text("c")
    check("a changed build gives a new id", appversion.compute_version(b, "") != v1)
check("an id must be plain letters, digits, dot, dash, underscore", all(appversion.valid_version(v) for v in ("abc123", "v1.2_3-x")) and not any(appversion.valid_version(v) for v in ("", "a b", "a/b", "<x>", "x" * 65, None)))
check("version.json is a small JSON with the id", json.loads(appversion.version_json("abc123")) == {"version": "abc123"})

# pages
HEAD = '<html><head><title>x</title><script src="/update.js" defer=""></script></head><body>hi</body></html>'
out = appversion.transform_html(HEAD, "abc123")
check("the page gets the version meta tag", '<meta name="app-version" content="abc123"/>' in out and out.count("app-version") == 1)
check("the checker's address carries the version (a phone never keeps an old checker)", 'src="/update.js?v=abc123"' in out)
check("running it twice gives the same page", appversion.transform_html(out, "abc123") == out)
out2 = appversion.transform_html(out, "def456")
check("a newer version replaces the old one (one meta tag, one address)", out2.count("app-version") == 1 and 'content="def456"' in out2 and "/update.js?v=def456" in out2 and "abc123" not in out2)
check("a page with no head tag is left alone", appversion.transform_html("<p>x</p>", "abc123") == "<p>x</p>")
check("a bad id changes nothing", appversion.transform_html(HEAD, "a b") == HEAD)

# serve.py writes the files
spec = importlib.util.spec_from_file_location("serve", os.path.join(ROOT, "serve.py"))
serve = importlib.util.module_from_spec(spec); spec.loader.exec_module(serve)
with tempfile.TemporaryDirectory() as d:
    b = pathlib.Path(d); (b / "find-shop").mkdir()
    (b / "index.html").write_text(HEAD, encoding="utf-8"); (b / "index.html.gz").write_bytes(b"old")
    (b / "find-shop" / "index.html").write_text(HEAD, encoding="utf-8")
    serve.BUILD_DIR = b
    w = serve.prepare_version_files("abc123")
    check("version.json and both pages written", w == 3 and json.loads((b / "version.json").read_text())["version"] == "abc123", w)
    check("every page carries the version", all("app-version" in p.read_text(encoding="utf-8") for p in b.rglob("*.html")))
    check("the old compressed copy of a changed page was removed", not (b / "index.html.gz").exists())
    check("a second start rewrites only version.json", serve.prepare_version_files("abc123") == 1)

# the checker script
js = open(os.path.join(ROOT, "assets", "update.js"), encoding="utf-8").read()
m = re.search(r"/\*texts\*/(\{.*?\})/\*end\*/", js, re.S)
check("the checker's texts can be read", m is not None)
T = json.loads(m.group(1))
keys = {"checking", "latest", "error", "ready", "hint", "now", "later"}
check("the checker has all its texts in Marathi, Hindi and English", set(T) == {"mr", "hi", "en"} and all(set(T[l]) == keys and all(T[l][k].strip() for k in keys) for l in T), {l: set(T[l]) ^ keys for l in T})
check("the Marathi and Hindi texts really are Devanagari", all(re.search(r"[ऀ-ॿ]", T[l][k]) for l in ("mr", "hi") for k in keys))
check("the checker reads the app's saved language", '"mah_lang"' in js)
check("the checker asks for /version.json without using the cache", "/version.json?t=" in js and 'cache: "no-store"' in js)
check("the checker never reloads by itself (only the Update now button does)", js.count("location.reload()") == 1 and js.index("location.reload()") > js.index('"upd-now"') and js.index("location.reload()") < js.index('"upd-later"'))
check("the checker only trusts a plain version id", "A-Za-z0-9._-" in js and "bad version" in js)
check("the checker offers the button's entry point", "window.mahCheckUpdate" in js)

# where it is used
app = open(os.path.join(ROOT, "mahalaxmi_agro", "mahalaxmi_agro.py"), encoding="utf-8").read()
check("every page loads the checker", 'rx.el.script(src="/update.js", defer=True)' in app)
shell = open(os.path.join(ROOT, "mahalaxmi_agro", "components", "shell.py"), encoding="utf-8").read()
check("the button asks the checker", "window.mahCheckUpdate" in shell and "refresh-cw" in shell and '"check-update"' in shell)
for rel in ("components/admin.py", "pages/catalog.py", "pages/product.py"):
    check(f"{rel} has the Check for updates button", "check_update_button" in open(os.path.join(ROOT, "mahalaxmi_agro", rel), encoding="utf-8").read())
check("the button text exists in all three languages", len(i18n._T["upd_check"]) == 3 and all(i18n._T["upd_check"]))
css = open(os.path.join(ROOT, "assets", "theme.css"), encoding="utf-8").read()
check("the bar and the message are styled with the brand colours and hidden when printing", ".upd-bar" in css and "var(--mah-green)" in css.split(".upd-bar {")[1][:300] and ".upd-bar, .upd-toast { display: none" in css)

print(f"{n} checks passed")
