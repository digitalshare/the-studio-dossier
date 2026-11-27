"""A provider endpoint that does not answer, for S1-122, S1-124, S1-155 and S1-156.

Runs in a plain python container (standard library only). Environment:
  UPSTREAM   mock base URL, e.g. http://editor-web:8080 (needed for forwarded calls)
  FAIL       comma list of methods that get no answer: search,extract,research (default all)
  MODE       drop (close the connection) | hang (never answer; record when the client gives up)
             | garbage (answer 200 with a body that is not JSON)
  RESEARCH_SECONDS  a research run stays queued this long after it is created
  FORWARD    1: a failed call is first sent upstream, so the provider did receive and serve it

GET /_log lists every billable attempt with its table price and, for hang, how long the
client waited. GET /_reset clears it. Calls that are not failed are forwarded to UPSTREAM.
"""
import json
import os
import select
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UPSTREAM = os.environ.get("UPSTREAM", "")
FAIL = set(os.environ.get("FAIL", "search,extract,research").split(","))
MODE = os.environ.get("MODE", "drop")
FORWARD = os.environ.get("FORWARD") == "1"
RESEARCH_SECONDS = float(os.environ.get("RESEARCH_SECONDS", "0"))
RUNS = {}   # research run id -> when it was created
LOG, LOCK = [], threading.Lock()


def classify(path, body):
    """(provider, method, price) of a billable call, per stage-1.md section 9."""
    provider = path.split("/")[1]
    if provider == "nimble":
        if path.endswith("/v2/search"):
            depth = "deep" if body.get("full_content") else (
                "fast" if body.get("search_depth") == "standard" else "lite")
            return provider, "search", {"lite": 1, "fast": 5, "deep": 15}[depth]
        if path.endswith("/v2/extract"):
            return provider, "extract", 3 if body.get("render") is True else 1
        if path.endswith("/v2/agents/runs"):
            return provider, "research", 25
    if provider == "tavily":
        if path.endswith("/search"):
            lite = body.get("search_depth") != "advanced" and not body.get("include_raw_content")
            return provider, "search", 8 if lite else 16
        if path.endswith("/extract"):
            urls = body.get("urls")
            return provider, "extract", 2 * (1 if isinstance(urls, str) else len(urls or []))
    return provider, None, 0


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def reply(self, status, data):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def upstream(self, raw):
        headers = {k: v for k, v in self.headers.items()
                   if k.lower() not in ("host", "content-length", "connection", "accept-encoding")}
        req = urllib.request.Request(UPSTREAM + self.path, data=raw, headers=headers,
                                     method=self.command)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()

    def do_GET(self):
        if self.path == "/_log":
            with LOCK:
                return self.reply(200, json.dumps(LOG).encode())
        if self.path == "/_reset":
            with LOCK:
                LOG.clear()
            return self.reply(200, b"{}")
        status, data = self.upstream(None)
        parts = self.path.split("?")[0].split("/")
        run = parts[parts.index("runs") + 1] if "runs" in parts[:-1] else None
        if run in RUNS and time.monotonic() - RUNS[run] < RESEARCH_SECONDS:
            if self.path.split("?")[0].endswith("/result"):
                return self.reply(409, b'{"error": {"code": "409", "message": "the run has not completed"}}')
            body = json.loads(data)
            body.update(status="queued", is_active=True, completed_at=None)
            data = json.dumps(body).encode()
        return self.reply(status, data)

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            body = {}
        provider, method, price = classify(self.path, body)
        entry = {"provider": provider, "method": method, "price": price, "path": self.path,
                 "query": body.get("query") or body.get("input"), "failed": method in FAIL,
                 "waited": None, "at": time.time()}
        with LOCK:
            LOG.append(entry)
        if not entry["failed"]:
            status, data = self.upstream(raw)
            if method == "research" and status == 200:
                RUNS[json.loads(data)["id"]] = time.monotonic()
            return self.reply(status, data)
        if FORWARD:
            self.upstream(raw)
        if MODE == "garbage":
            return self.reply(200, b"<html>upstream proxy error</html>")
        if MODE == "hang":
            started = time.monotonic()
            while time.monotonic() - started < 600:
                ready, _, _ = select.select([self.connection], [], [], 1)
                if ready and not self.connection.recv(1, 2):  # 2: MSG_PEEK; empty = closed
                    break
                if ready:
                    time.sleep(1)
            entry["waited"] = round(time.monotonic() - started, 1)
        self.close_connection = True
        return None


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128


if __name__ == "__main__":
    Server(("0.0.0.0", 8080), Handler).serve_forever()
