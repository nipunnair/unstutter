"""Play a file over HTTP on this computer and count what the player had to ask for."""
from __future__ import annotations

import re
import threading
from collections import Counter
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .fix import run


@dataclass(frozen=True)
class Played:
    requests: int
    sent: float  # bytes sent, as a multiple of the file size


def play(path: Path) -> Played:
    """ffmpeg is the player: it reads sound and picture in time order over one connection, as simple players do."""
    size, seen, lock = path.stat().st_size, Counter(), threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args: object) -> None:
            pass

        def do_GET(self) -> None:
            wanted = re.match(r"bytes=(\d+)-", self.headers.get("Range", ""))
            start = min(int(wanted[1]), size) if wanted else 0
            with lock:
                seen["requests"] += 1
            self.send_response(206 if wanted else 200)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(size - start))
            if wanted:
                self.send_header("Content-Range", f"bytes {start}-{size - 1}/{size}")
            self.end_headers()
            try:
                with path.open("rb") as f:
                    f.seek(start)
                    while data := f.read(65536):
                        self.wfile.write(data)
                        with lock:
                            seen["bytes"] += len(data)
            except OSError:  # the player hung up to ask for another place
                self.close_connection = True

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = False  # so that closing waits for the last bytes to be counted
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        run("ffmpeg", "-v", "error", "-i", f"http://127.0.0.1:{server.server_port}/video", "-map", "0:v:0", "-map", "0:a:0?",
            "-c", "copy", "-f", "null", "-")
    finally:
        server.shutdown()
        server.server_close()
    return Played(seen["requests"], seen["bytes"] / size)
