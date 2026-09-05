"""Crafted fixture sites served over localhost, each exercising one failure mode
the engine has to handle correctly. Local-only: no external network involved."""
from __future__ import annotations

import gzip
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

Route = tuple[int, str, bytes]   # status, content-type, body


def _html(title: str, body: str, head: str = "") -> bytes:
    return (
        f"<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>{title}</title>{head}</head><body>{body}</body></html>"
    ).encode()


# ---------------------------------------------------------------- good shop
def build_good() -> dict[str, Route]:
    routes: dict[str, Route] = {}
    categories = ["running", "trail", "walking"]
    products = [(f"{c}-{i:02d}", c) for c in categories for i in range(1, 11)]

    nav = "".join(f"<a href='/c/{c}'>{c}</a> " for c in categories)
    routes["/"] = (200, "text/html", _html(
        "Garuda Footwear — running shoes made in India",
        f"<header>{nav}<a href='/about'>About</a> <a href='/contact'>Contact</a>"
        f"<form action='/search'><input type='search' name='q' aria-label='Search'></form></header>"
        "<main><h1>Garuda Footwear</h1><p>Garuda Footwear makes road and trail running "
        "shoes in Chennai. Every model is priced between Rs 3,499 and Rs 5,999 and ships "
        "across India within four working days. We have manufactured running shoes since 2011.</p>"
        f"<nav>{''.join(f'<a href=/p/{s}>{s}</a> ' for s, _ in products[:6])}</nav></main>",
    ))

    for cat in categories:
        listing = "".join(f"<li><a href='/p/{s}'>{s}</a></li>" for s, c in products if c == cat)
        routes[f"/c/{cat}"] = (200, "text/html", _html(
            f"{cat} shoes",
            f"<nav aria-label='breadcrumb'><a href='/'>Home</a> / {cat}</nav>"
            f"<h1>{cat.title()} shoes</h1><p>Ten {cat} models, all under Rs 6,000.</p><ul>{listing}</ul>",
        ))

    for slug, cat in products:
        price = 3499 + (hash(slug) % 25) * 100
        ld = json.dumps({
            "@context": "https://schema.org",
            "@type": "Product",
            "name": f"Garuda {slug}",
            "category": f"{cat} running shoe",
            "offers": {"@type": "Offer", "price": str(price), "priceCurrency": "INR",
                       "availability": "https://schema.org/InStock"},
        })
        routes[f"/p/{slug}"] = (200, "text/html", _html(
            f"Garuda {slug}",
            f"<nav aria-label='breadcrumb'><a href='/'>Home</a> / <a href='/c/{cat}'>{cat}</a></nav>"
            f"<h1>Garuda {slug}</h1><p>The Garuda {slug} is a {cat} running shoe priced at "
            f"Rs {price}. It weighs 240 grams in size UK 8 and uses a 6 mm heel drop. "
            f"In stock and shipped within four working days.</p>"
            f"<a href='/c/{cat}'>More {cat} shoes</a> <a href='/'>Home</a>",
            head=f"<script type='application/ld+json'>{ld}</script>",
        ))

    routes["/about"] = (200, "text/html", _html("About", "<h1>About</h1><p>Founded 2011 in Chennai.</p><a href='/'>Home</a>"))
    routes["/contact"] = (200, "text/html", _html("Contact", "<h1>Contact</h1><p>support@example.test</p><a href='/'>Home</a>"))
    routes["/logo.png"] = (200, "image/png", b"\x89PNG\r\n\x1a\n" + b"0" * 64)
    # UTF-8 content served WITHOUT a charset in the Content-Type header - the case
    # where requests' ISO-8859-1 default would silently mangle the text.
    routes["/utf8"] = (200, "text/html", _html(
        "मूल्य", "<h1>मूल्य सूची</h1><p>Garuda Velocity X9 की कीमत ₹5,499 है। "
                 "यह जूता चेन्नई में बनाया जाता है।</p>"))

    # Listed in the sitemap, linked from nowhere. A real and common condition:
    # reachable by a crawler reading the sitemap, unreachable by a visitor
    # navigating the site.
    routes["/orphan-page"] = (200, "text/html", _html(
        "Orphan", "<h1>Orphan page</h1><p>Present in the sitemap, linked from no page on the site.</p>"))

    urls = "".join(
        f"<url><loc>http://HOST/p/{s}</loc><lastmod>2026-08-0{(i % 9) + 1}</lastmod></url>"
        for i, (s, _) in enumerate(products)
    ) + "".join(f"<url><loc>http://HOST/c/{c}</loc><lastmod>2026-07-15</lastmod></url>" for c in categories) \
      + "<url><loc>http://HOST/orphan-page</loc><lastmod>2026-06-01</lastmod></url>"
    routes["/sitemap.xml"] = (200, "application/xml", (
        f"<?xml version='1.0'?><urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>"
        f"<url><loc>http://HOST/</loc><lastmod>2026-08-20T10:00:00Z</lastmod></url>{urls}</urlset>"
    ).encode())
    routes["/robots.txt"] = (200, "text/plain", b"User-agent: *\nAllow: /\nSitemap: http://HOST/sitemap.xml\n")
    return routes


# ------------------------------------------------------------------ SPA shell
def build_spa() -> dict[str, Route]:
    scripts = "".join(f"<script src='/static/chunk-{i}.js'></script>" for i in range(12))
    shell = _html("App", f"<div id='root'></div>{scripts}<noscript>You need JavaScript to view this site. "
                         "Enable it and reload the page to browse our catalogue.</noscript>")
    routes = {
        "/": (200, "text/html", shell),
        "/products": (200, "text/html", shell),
        "/robots.txt": (200, "text/plain", b"User-agent: *\nAllow: /\n"),
    }
    for i in range(12):
        routes[f"/static/chunk-{i}.js"] = (200, "application/javascript", b"var x=1;" * 400)
    return routes


# ------------------------------------------------------------ robots-blocked
def build_blocked() -> dict[str, Route]:
    return {
        "/": (200, "text/html", _html("Home", "<h1>Home</h1><a href='/private/secret'>Secret</a> <a href='/ok'>Ok</a>")),
        "/ok": (200, "text/html", _html("Ok", "<h1>Public page</h1><p>Anyone may read this page.</p>")),
        "/private/secret": (200, "text/html", _html("Secret", "<h1>SHOULD NEVER BE FETCHED</h1>")),
        "/old": (301, "text/html", b""),          # -> /ok
        "/trap": (302, "text/html", b""),         # -> /private/secret
        "/robots.txt": (200, "text/plain", b"User-agent: *\nDisallow: /private/\n"),
    }


# ------------------------------------------------------ hostile / broken data
def build_broken() -> dict[str, Route]:
    bomb = (b"<?xml version='1.0'?><!DOCTYPE lolz [<!ENTITY lol 'lol'>"
            b"<!ENTITY lol2 '&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;'>]>"
            b"<urlset><url><loc>http://HOST/&lol2;</loc></url></urlset>")
    return {
        "/": (200, "text/html", _html(
            "Broken", "<h1>Broken markup</h1><p>Product page with malformed structured data.</p>",
            head="<script type='application/ld+json'>{\"@type\": \"Product\", name: MISSING_QUOTES}</script>"
                 "<script type='application/ld+json'>{\"@context\":\"https://schema.org\","
                 "\"@type\":\"Organization\",\"name\":\"Valid Co\"}</script>",
        )),
        "/sitemap.xml": (200, "application/xml", bomb),
        "/robots.txt": (200, "text/plain", b"User-agent: *\nAllow: /\nSitemap: http://HOST/sitemap.xml\n"),
    }


# -------------------------------------------------- unreadable robots (5xx)
def build_robots_5xx() -> dict[str, Route]:
    return {
        "/": (200, "text/html", _html("Home", "<h1>Should not be reachable</h1>")),
        "/robots.txt": (503, "text/plain", b"upstream unavailable"),
    }


# --------------------------------------------------------- gzipped sitemap
def build_gzip_sitemap() -> dict[str, Route]:
    xml = (b"<?xml version='1.0'?><urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>"
           b"<url><loc>http://HOST/a</loc><lastmod>2026-01-02</lastmod></url>"
           b"<url><loc>http://HOST/b</loc></url></urlset>")
    return {
        "/": (200, "text/html", _html("Home", "<h1>Home</h1><a href='/a'>a</a>")),
        "/a": (200, "text/html", _html("A", "<h1>A</h1><p>Page A with enough words to count as content here.</p>")),
        "/b": (200, "text/html", _html("B", "<h1>B</h1><p>Page B with enough words to count as content here.</p>")),
        "/sitemap.xml.gz": (200, "application/gzip", gzip.compress(xml)),
        "/robots.txt": (200, "text/plain", b"User-agent: *\nAllow: /\nSitemap: http://HOST/sitemap.xml.gz\n"),
    }


REDIRECTS = {"/old": "/ok", "/trap": "/private/secret"}


class _Handler(BaseHTTPRequestHandler):
    routes: dict[str, Route] = {}
    hits: list[str] = []

    def do_GET(self):  # noqa: N802
        path = self.path.split("?")[0]
        type(self).hits.append(path)
        route = self.routes.get(path)
        if route is None:
            self.send_response(404)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<html><body>not found</body></html>")
            return
        status, ctype, body = route
        body = body.replace(b"HOST", f"{self.server.server_address[0]}:{self.server.server_address[1]}".encode())
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        if status in (301, 302) and path in REDIRECTS:
            self.send_header("Location", REDIRECTS[path])
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Last-Modified", "Wed, 20 Aug 2026 10:00:00 GMT")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # silence
        pass


def serve(routes: dict[str, Route]) -> tuple[str, ThreadingHTTPServer, type]:
    handler = type("H", (_Handler,), {"routes": routes, "hits": []})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host, port = server.server_address
    return f"http://{host}:{port}", server, handler
