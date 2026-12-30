"""Shared loopback server for the desktop window and browser preview."""
from http.server import ThreadingHTTPServer


class EditorServer(ThreadingHTTPServer):
    # WebView2 can request scripts, styles, thumbnails and audio simultaneously.
    # The stock five-slot accept queue can refuse scripts during a quick reload.
    request_queue_size = 64
