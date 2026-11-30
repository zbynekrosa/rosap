#!/usr/bin/env python3

from http.server import (
    BaseHTTPRequestHandler,
    ThreadingHTTPServer
)

VERSION = "0.1.0"

PAGE = """<!DOCTYPE html>
<html lang="cs">
<head>
<meta charset="utf-8">
<meta name="viewport"
      content="width=device-width, initial-scale=1">
<title>ROSAP</title>
<style>
:root {
    color-scheme: light dark;
}
body {
    font-family: system-ui, sans-serif;
    margin: 0;
    padding: 24px;
}
header {
    background: #315a60;
    color: white;
    padding: 24px;
    border-radius: 12px;
}
h1 {
    font-size: 34px;
    margin: 0;
}
section {
    border: 1px solid #8886;
    border-radius: 12px;
    padding: 20px;
    margin-top: 20px;
}
.status {
    color: #22a06b;
    font-weight: bold;
}
small {
    opacity: .8;
}
</style>
</head>
<body>
<header>
<h1>ROSAP</h1>
<p>Správce aplikací / Application Manager</p>
<small>Verze 0.1.0</small>
</header>

<section>
<h2>Přehled</h2>
<p class="status">ROSAP je spuštěn.</p>
<p>Test základního administračního rozhraní.</p>
</section>

<section>
<h2>Aplikace</h2>
<p>Katalog aplikací zatím není nakonfigurován.</p>
</section>

<section>
<h2>Lokality a servery</h2>
<p>Konfigurace lokality bude doplněna.</p>
</section>

<section>
<h2>Diagnostika</h2>
<p>HTTP server: OK</p>
<p>Verze: 0.1.0</p>
<p>Režim: základní instalační test.</p>
</section>

</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):

    def do_GET(self):

        if self.client_address[0] != "172.30.32.2":
            self.send_error(403)
            return

        if self.path not in ("/", "/index.html"):
            self.send_error(404)
            return

        body = PAGE.encode("utf-8")

        self.send_response(200)
        self.send_header(
            "Content-Type",
            "text/html; charset=utf-8"
        )
        self.send_header(
            "Content-Length",
            str(len(body))
        )
        self.send_header(
            "Cache-Control", "no-store"
        )
        self.send_header(
            "X-Content-Type-Options", "nosniff"
        )
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":

    print("ROSAP " + VERSION)
    print("Ingress server port 8099")
    print("Installation test mode")

    ThreadingHTTPServer(
        ("0.0.0.0", 8099),
        Handler
    ).serve_forever()
