"""Plays Skeletrix Island in a browser, with sign-in, online play and updates.

    python play.py [--port 47762] [--server https://skeletrixisland.com] [--no-browser]

Hands out the game on this computer only and passes on what it asks the game server. It does the two things a web page
cannot: it sends the player's key as X-Key, and it is the door the sign-in comes back to. It also keeps the game up to date: at the start, and whenever the page is
opened, it looks for a newer build and lays it over base.pck, if the makers of the game have signed it. Keys are never stored or printed here.
Needs only Python 3.8+.
"""
import argparse, http.client, json, os, queue, re, socket, ssl, struct, sys, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import build

HERE = Path(__file__).resolve().parent
HEAD = b"<head>"
KEY = re.compile(r"key\.([0-9a-f]{64})")
CODE = re.compile(r"[0-9a-f]{64}")
WAIT = 20  # seconds the sign-in page waits for the game


class Door:  # the sign-in on its way from the browser to the game
    codes = queue.Queue(1)
    answers = queue.Queue(1)

    @staticmethod
    def put(box, what):
        try:
            box.get_nowait()
        except queue.Empty:
            pass
        box.put_nowait(what)


class Game:
    """The page, and the newest build in it."""

    every = 60  # seconds between two looks for a newer one

    def __init__(self, server):
        self.base = next((at for at in (HERE / build.BASE, HERE / "dist" / build.BASE) if at.is_file()), None)
        if not self.base:
            sys.exit(f'"{build.BASE}" is missing. Unpack the whole download, or run build.py first.')
        self.page, self.server, self.lock, self.looked = self.base.with_name(build.PAGE), server, threading.Lock(), -1e9
        files = build.read_pck(self.base.read_bytes())[1]
        self.mine, self.pem = int(files["build.txt"]), files["patch.pub"].decode()

    def has(self):  # which build the page is, 0 for none
        try:
            with self.page.open("rb") as file:
                found = re.search(rb'<meta name="build" content="(\d+)">', file.read(4096))
            return int(found[1]) if found else 0
        except FileNotFoundError:
            return 0

    def refresh(self):
        with self.lock:
            if time.monotonic() - self.looked < self.every:
                return
            has, news = self.has(), None
            try:
                news = build.newest(self.server, self.mine, self.pem)
                if (news[0] if news else self.mine) > has:
                    print(f"Bringing build {news[0] if news else self.mine}, this takes a moment ...", flush=True)
                    self.make(news)
            except (build.Trouble, OSError, ValueError, KeyError, struct.error, http.client.HTTPException) as why:
                print("No update:", why, flush=True)
                if not has:  # better the one that came with this than none
                    self.make(None)
            self.looked = time.monotonic()

    def make(self, news):
        godot, files = build.read_pck(self.base.read_bytes())
        build.write_page(godot, build.lay_over(files, self.server, *news) if news else files, self.page)
        print(f"The game is build {self.has()} now.", flush=True)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def answer(self, code, body=b"", kind="text/plain; charset=utf-8", **more):
        self.send_response(code)
        for name, value in {"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store", **more}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    # Only the game's own page may use this, no other website the player has open.
    def ours(self):
        own = {f"127.0.0.1:{self.server.server_port}"}
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in own and (origin is None or urlsplit(origin).netloc in own)

    def do_GET(self):
        if self.headers.get("Host") == f"localhost:{self.server.server_port}":
            return self.answer(302, Location=f"http://127.0.0.1:{self.server.server_port}/")
        if not self.ours():
            return self.answer(403)
        at = urlsplit(self.path)
        if self.headers.get("Upgrade", "").lower() == "websocket":
            return self.line(at) if at.path == "/play" and self.headers.get("Origin") else self.answer(403)
        if at.path == "/" and at.query:
            return self.back(parse_qs(at.query))
        if at.path == "/":
            return self.page()
        if at.path == "/favicon.ico":
            return self.answer(404)
        if at.path.startswith("/_wrapper/"):
            return self.game_asks(at.path[10:])
        self.pass_on("GET")

    def do_POST(self):
        if not self.ours() or not self.headers.get("Origin"):
            self.close_connection = True
            return self.answer(403)
        self.pass_on("POST", self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 1 << 20)))

    def page(self):
        self.server.game.refresh()
        words = b"<script>window.SKELETRIX=" + json.dumps({"home": self.server.home}).encode() + b"</script>"
        with self.server.game.page.open("rb") as file:
            size = os.fstat(file.fileno()).st_size
            start = file.read(4096)
            cut = start.index(HEAD) + len(HEAD)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(size + len(words)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(start[:cut] + words + start[cut:])
            while part := file.read(1 << 20):
                self.wfile.write(part)

    # The browser is back from signing in. It hears how that went as soon as the game knows.
    def back(self, said):
        code = said.get("code", [""])[0]
        if not CODE.fullmatch(code) and said.get("no") != ["1"]:
            return self.answer(404)
        Door.put(Door.answers, None)
        Door.answers.get_nowait()
        Door.put(Door.codes, code or "no")
        try:
            how = Door.answers.get(timeout=WAIT)
        except queue.Empty:
            how = "not"
        self.answer(302, Location=f"{self.server.home}/signin/{how}")

    def game_asks(self, what):
        if self.headers.get("X-Wrapper") != "1":
            return self.answer(403)
        if what in ("done", "not"):
            Door.put(Door.answers, what)
            return self.answer(200)
        if what != "code":
            return self.answer(404)
        try:
            self.answer(200, Door.codes.get_nowait().encode())
        except queue.Empty:
            self.answer(204)

    def pass_on(self, method, body=None):
        home = urlsplit(self.server.home)
        kind = http.client.HTTPSConnection if home.scheme == "https" else http.client.HTTPConnection
        way = kind(home.netloc, timeout=20)
        try:
            way.request(method, self.path, body, {"Content-Type": self.headers.get("Content-Type", "")} if body else {})
            got = way.getresponse()
            code, words, called = got.status, got.read(), got.getheader("Content-Type") or "text/plain"
        except (OSError, http.client.HTTPException) as why:
            print("The game server does not answer:", why)
            return self.answer(502)
        finally:
            way.close()
        self.answer(code, words, called)

    # The WebSocket of the game. Only its first words are changed, everything after that goes through as it is.
    def line(self, at):
        self.close_connection = True
        home = urlsplit(self.server.home)
        key = KEY.fullmatch(self.headers.get("Sec-WebSocket-Protocol", "").strip())
        words = [f"GET {self.path} HTTP/1.1", f"Host: {home.netloc}", "Upgrade: websocket", "Connection: Upgrade"]
        words += [f"{name}: {self.headers[name]}" for name in ("Sec-WebSocket-Key", "Sec-WebSocket-Version", "Sec-WebSocket-Extensions") if name in self.headers]
        if key:
            words.append("X-Key: " + key[1])
        try:
            there = socket.create_connection((home.hostname, home.port or (443 if home.scheme == "https" else 80)), 10)
            if home.scheme == "https":
                there = ssl.create_default_context().wrap_socket(there, server_hostname=home.hostname)
            there.sendall(("\r\n".join(words) + "\r\n\r\n").encode("latin-1"))
            got = b""
            while b"\r\n\r\n" not in got and len(got) < 65536:
                part = there.recv(4096)
                if not part:
                    raise OSError("the line was closed")
                got += part
        except OSError as why:
            print("The game server does not answer:", why)
            return self.answer(502)
        head, rest = got.split(b"\r\n\r\n", 1)
        if key and head.split(b" ", 2)[1] == b"101":  # a browser hangs up unless its protocol is agreed to
            head += b"\r\nSec-WebSocket-Protocol: " + key[0].encode()
        here = self.connection
        here.sendall(head + b"\r\n\r\n" + rest)
        there.settimeout(None)
        for one in (here, there):
            one.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

        def pour(a, b):
            try:
                while part := a.recv(65536):
                    b.sendall(part)
            except OSError:
                pass
            for one in (a, b):
                try:
                    one.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

        up = threading.Thread(target=pour, args=(here, there), daemon=True)
        up.start()
        pour(there, here)
        up.join()
        there.close()


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False  # on Windows two of them could share the port otherwise

    def handle_error(self, *_):  # a tab that was closed
        if not isinstance(sys.exc_info()[1], OSError):
            super().handle_error(*_)


def main():
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("--port", type=int, default=47762, help="the browser keeps the character for this port, so leave it as it is")
    ask.add_argument("--server", default="https://skeletrixisland.com")
    ask.add_argument("--no-browser", action="store_true")
    said = ask.parse_args()
    address = f"http://127.0.0.1:{said.port}/"
    try:
        server = Server(("127.0.0.1", said.port), Handler)
    except OSError:
        print(f"It seems to be running already: {address}")
        return said.no_browser or webbrowser.open(address)
    server.home = said.server.rstrip("/")
    server.game = Game(server.home)
    server.game.refresh()
    print(f"Skeletrix Island: {address}\nOpen that address in any browser. Keep this window open while you play, close it to stop.", flush=True)
    if not said.no_browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
