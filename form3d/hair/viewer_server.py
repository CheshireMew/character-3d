"""Local HTTP transport shared by the procedural lock and hairstyle viewers."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit


class ViewerHandler(BaseHTTPRequestHandler):
    def send_data(self, data, mime, status=200):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlsplit(self.path)
        try:
            if url.path in ("/", "/index.html"):
                self.send_data(self.server.page, "text/html; charset=utf-8")
            elif url.path == "/favicon.ico":
                self.send_data(b"", "image/x-icon", 204)
            else:
                self.handle_request(url)
        except ValueError as exc:
            self.bad_request(exc)
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            pass

    def bad_request(self, exc):
        self.send_data(str(exc).encode(), "text/plain; charset=utf-8", 400)


def serve(handler, options, render, suffix=""):
    with ThreadingHTTPServer(("127.0.0.1", options.port), handler) as server:
        server.page = render()
        if options.save:
            with options.save.open("xb") as f:
                f.write(server.page)
        print(f"http://127.0.0.1:{server.server_port}/{suffix}", flush=True)
        server.serve_forever()
