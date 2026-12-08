"""Search helpers and page set-up (no browser, no network):  python tests/test_seo.py"""
import json, os, re, sys, tempfile, pathlib, importlib.util
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from mahalaxmi_agro import seo

n = 0
def check(name, cond):
    global n
    assert cond, "FAILED: " + name
    n += 1

ORIGIN = "https://shop.example.org"

# robots.txt
r = seo.robots_txt(ORIGIN)
check("robots allows the public site", "User-agent: *" in r and "Allow: /" in r)
check("robots blocks owner pages", "Disallow: /admin" in r)
check("robots keeps /login crawlable so its noindex tag can be read", "Disallow: /login" not in r)
check("robots names the sitemap", f"Sitemap: {ORIGIN}/sitemap.xml" in r)
check("robots without an address has no sitemap line", "Sitemap" not in seo.robots_txt(""))
check("shipped assets/robots.txt matches the no-address version", open(os.path.join(ROOT, "assets", "robots.txt"), encoding="utf-8").read() == seo.robots_txt(""))

# shop details
data = seo.store_json_ld(ORIGIN)
check("store type", data["@type"] == "Store" and data["@context"] == "https://schema.org")
check("name and phone are the shop's", data["name"] == "Mahalaxmi Agro Services" and data["telephone"] == "+91 7774067302")
check("marathi name kept", "महालक्ष्मी" in data["alternateName"])
check("address is what the owner gave", data["address"]["streetAddress"] == "Wathar Phata, Wathar Ni." and data["address"]["addressLocality"] == "Satara")
check("no invented facts", not ({"geo", "openingHours", "openingHoursSpecification", "aggregateRating", "review", "priceRange"} & set(data)))
check("urls use the public address", data["url"] == ORIGIN + "/" and data["image"] == ORIGIN + "/og-image.jpg")
tag = seo.json_ld_tag(ORIGIN)
body = re.search(r"<script[^>]*>(.*)</script>", tag, re.S).group(1)
check("tag is valid JSON", json.loads(body)["name"] == "Mahalaxmi Agro Services")
check("marathi is written as is", "महालक्ष्मी" in body)

# Search Console code
check("good code accepted", seo.valid_verification_token("abcDEF123_-abcDEF123_-abcDEF123_-xyz"))
for bad in ["", "short", 'a"onload="x', "<script>", "has space aaaaaaaaaaaaaaaaaa", "x" * 200]:
    check(f"bad code refused: {bad[:12]!r}", not seo.valid_verification_token(bad) and seo.verification_tag(bad) == "")
check("meta tag shape", seo.verification_tag("abcDEF123_-abcDEF123_-abcDEF123_-xyz") == '<meta name="google-site-verification" content="abcDEF123_-abcDEF123_-abcDEF123_-xyz"/>')

# page rewrite
HOME = '<!DOCTYPE html><html><head><title>t</title><meta content="%s/og-image.jpg" property="og:image"/></head><body>x</body></html>' % seo.BUILD_ORIGIN
CODE = "abcDEF123_-abcDEF123_-abcDEF123_-xyz"
out = seo.transform_html(HOME, ORIGIN, is_home=True, verification=CODE)
check("address swapped", seo.BUILD_ORIGIN not in out.replace(ORIGIN, "") and ORIGIN + "/og-image.jpg" in out)
check("details added once in the head", out.count("application/ld+json") == 1 and out.index("application/ld+json") < out.index("</head>"))
check("code added once in the head", out.count("google-site-verification") == 1 and out.index("google-site-verification") < out.index("</head>"))
check("running twice changes nothing", seo.transform_html(out, ORIGIN, is_home=True, verification=CODE) == out)
other = seo.transform_html(HOME, ORIGIN, is_home=False, verification=CODE)
check("other pages get the address only", "ld+json" not in other and "google-site-verification" not in other and ORIGIN in other)
check("no code set: no tag", "google-site-verification" not in seo.transform_html(HOME, ORIGIN, is_home=True, verification=""))
check("same address as the build: page unchanged apart from the shop details", seo.transform_html(HOME, seo.BUILD_ORIGIN, is_home=False) == HOME)
check("page without a head is left alone", seo.transform_html("<p>x</p>", ORIGIN, is_home=True, verification=CODE) == "<p>x</p>")

# serve.py writes the files
spec = importlib.util.spec_from_file_location("serve_mod", os.path.join(ROOT, "serve.py"))
serve = importlib.util.module_from_spec(spec); spec.loader.exec_module(serve)
with tempfile.TemporaryDirectory() as d:
    b = pathlib.Path(d) / "client"; (b / "find-shop").mkdir(parents=True)
    (b / "index.html").write_text(HOME, encoding="utf-8"); (b / "index.html.gz").write_bytes(b"old")
    (b / "find-shop" / "index.html").write_text(HOME, encoding="utf-8")
    serve.BUILD_DIR = b
    w = serve.prepare_search_files(ORIGIN, CODE)
    check("files written", w >= 3)
    check("robots.txt written with the sitemap", f"Sitemap: {ORIGIN}/sitemap.xml" in (b / "robots.txt").read_text(encoding="utf-8"))
    check("home page has details and code", "ld+json" in (b / "index.html").read_text(encoding="utf-8") and "google-site-verification" in (b / "index.html").read_text(encoding="utf-8"))
    check("inner page has neither", "ld+json" not in (b / "find-shop" / "index.html").read_text(encoding="utf-8"))
    check("old compressed copy removed", not (b / "index.html.gz").exists())
    check("second start writes only robots.txt", serve.prepare_search_files(ORIGIN, CODE) == 1)

# page set-up in the app file
src = open(os.path.join(ROOT, "mahalaxmi_agro", "mahalaxmi_agro.py"), encoding="utf-8").read()
routes = re.findall(r'app\.add_page\((?:.|\n)*?\)\n(?=app\.add_page|\Z)', src)
check("every page call was read", len(routes) == len(re.findall(r"app\.add_page\(", src)) and len(routes) >= 18)
for call in routes:
    route = re.search(r'route="([^"]+)"', call).group(1)
    if route.startswith("/admin"):
        check(f"{route} hidden from search and sitemap", "meta=NOINDEX" in call and "context=HIDE_FROM_SITEMAP" in call)
    check(f"{route} has the preview image", "image=OG_IMAGE" in call)
check("login hidden from search and sitemap", 'route="/login"' in src and "NOINDEX_LOGIN" in src)
check("no second og:image in the shared head", 'property="og:image",' not in src)
cfg = open(os.path.join(ROOT, "rxconfig.py"), encoding="utf-8").read()
check("sitemap lists the final (trailing slash) addresses", 'SitemapPlugin(trailing_slash="always")' in cfg)
print(f"test_seo: {n} checks passed")
