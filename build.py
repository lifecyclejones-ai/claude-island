"""Turns the Windows download of Skeletrix Island into one .html file.

    python build.py "path/to/Skeletrix Island for Windows.zip"

brings the game's own newest update (what boot.gd does in the download), only takes it with the right signature, and writes
    dist/Skeletrix Island.html         the game, for playing without the game server
    dist/Skeletrix Island online.zip   the same with sign-in, online play and updates (play.py)

Needs only Python 3.8+. runtime/ is Godot's official web_nothreads_release template and has to be
the same Godot version as the game (4.7.2).
"""
import base64, gzip, hashlib, json, re, os, struct, sys, time, urllib.request, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERVER = "https://skeletrixisland.com"
PAGE = "Skeletrix Island.html"
BASE = "base.pck"  # the game as it was downloaded, for play.py to lay updates over
PIECE = 6 * 1024 * 1024  # bytes per <script>, a multiple of 3 so every piece is whole base64

# Windows-only parts. guard.txt holds the anti-cheat client secret: it must never be in a web page.
LEAVE_OUT = ("guard.txt", "addons/", ".godot/extension_list.cfg")

WRAPPER = 'const Wrapper := preload("res://classic/online/wrapper.gd")\n'
OURS, ACCOUNT, SIGNIN = "classic/online/ours.gd", "classic/online/account.gd", "classic/signin.gd"
NOTES = "classic/online/notes.gd"
# (file, what stands there, what comes instead). Everything about Wrapper only happens with play.py.
PATCHES = [
    ("project.godot", 'run/main_scene="res://classic/boot.tscn"', 'run/main_scene="res://classic/web_boot.tscn"'),
    ("project.godot", 'config/name="Battle Royale V3"', 'config/name="Skeletrix Island"'),  # what the browser tab says
    # The server is reached through play.py. It takes the key out of the WebSocket protocol and sends it on as X-Key.
    (OURS, "static var address := _find()", WRAPPER + "static var address := _find()"),
    (OURS, "static func _find() -> String:\n", "static func _find() -> String:\n\tif Wrapper.on: return Wrapper.here\n"),
    (OURS, "\tvar build := ", '\tif key and Wrapper.on: ws.supported_protocols = PackedStringArray(["key."+key])\n\tvar build := '),
    (OURS, 'if Engine.has_meta(&"build") else ""', 'if Engine.has_meta(&"build") else "&build="+FileAccess.get_file_as_string("res://build.txt").strip_edges() if Wrapper.on else ""'),
    # Signing in: the browser comes back to play.py, and the game asks there for the code.
    (ACCOUNT, "signal spoke ", WRAPPER + "var turn := 0\nsignal spoke "),
    (ACCOUNT, 'if door.listen(0,"127.0.0.1") == OK', 'if Wrapper.on or door.listen(0,"127.0.0.1") == OK'),
    (ACCOUNT, "browse.call(server.path_join(", "browse.call((Wrapper.home if Wrapper.on else server).path_join("),
    (ACCOUNT, "[way,door.get_local_port(),own.sha256_text()]))\n", "[way,Wrapper.port if Wrapper.on else door.get_local_port(),own.sha256_text()]))\n\tif Wrapper.on: _fetch()\n" + """
func _fetch() -> void:
	turn += 1
	var mine := turn
	while mine == turn:
		await get_tree().create_timer(.7).timeout
		if mine != turn: return
		var got := await _ask("_wrapper/code")
		if mine != turn: return
		if got[0] != 200: continue
		var said: Variant = await _enter(got[1]) if got[1].length() == 64 and got[1].is_valid_hex_number() else null
		if mine != turn: return
		var fine := said is Dictionary
		await _ask("_wrapper/"+("done" if fine else "not"))
		if mine != turn: return
		stop()
		says = "" if fine else "TRY AGAIN"
		ring("signed" if fine else "again")
		if fine: entered.emit(with,key,str(said.get("name","")))
		spoke.emit()
"""),
    (ACCOUNT, "func stop() -> void:\n", "func stop() -> void:\n\tturn += 1\n"),
    (ACCOUNT, '["Content-Type: application/json"],', '["Content-Type: application/json"]+(Wrapper.MARK if Wrapper.on else []),'),
    # The page stays as large as it is, the sign-in stands in the middle of it.
    ("classic/patcher.gd", "w.content_scale_size = Vector2i(board.size)\n\tif room.size.y <= 0: return", 'w.content_scale_size = Vector2i(board.size)\n\tif room.size.y <= 0 or OS.has_feature("web"): return'),
    # What the game tells its makers (build 8 and later). A tab that is closed would look like a crash, and the build would be 0.
    (NOTES, "if not one or not one.is_inside_tree(): return", 'if OS.has_feature("web") or not one or not one.is_inside_tree(): return'),
    (NOTES, '"build":Engine.get_meta(&"build",0)', '"build":Engine.get_meta(&"build",FileAccess.get_file_as_string("res://build.txt").to_int())'),
    # The server wants a newer build: play.py brings it when the page is asked for again.
    ("classic/online/friends.gd", 'if why == "update":', 'if why == "update" and preload("res://classic/online/wrapper.gd").on:\n\t\tJavaScriptBridge.eval("location.reload()",true)\n\t\treturn\n\tif why == "update":'),
    # Signed out, or not known to the server any more: the page starts anew, with the sign-in. The browser needs a moment to save first.
    (SIGNIN, "const WIDE := 420.", WRAPPER + "const WIDE := 420."),
    (SIGNIN, 'OS.has_feature("web") or', 'OS.has_feature("web") and not Wrapper.on or'),
    (SIGNIN, "func open() -> void:\n", 'func open() -> void:\n\tif Wrapper.on:\n\t\tawait get_tree().create_timer(1.5).timeout\n\t\tJavaScriptBridge.eval("location.reload()",true)\n\t\treturn\n'),
]


class Trouble(Exception):
    pass


def read_pck(data):
    magic, version, major, minor, patch, flags, base = struct.unpack_from("<4s5IQ", data)
    if magic != b"GDPC" or version != 2 or flags & 1:
        raise Trouble(f"Unexpected pack: {magic} version {version} flags {flags}")
    at = 32 + 64
    (count,) = struct.unpack_from("<I", data, at)
    at += 4
    files = {}
    for _ in range(count):
        (n,) = struct.unpack_from("<I", data, at)
        name = data[at + 4 : at + 4 + n].rstrip(b"\0").decode().replace("res://", "", 1)
        at += 4 + n
        offset, size = struct.unpack_from("<QQ", data, at)
        at += 36  # offset, size, md5, flags
        files[name] = data[base + offset : base + offset + size]
    return (major, minor, patch), files


def write_pck(godot, files):
    pad = lambda n: -n % 16
    names = {name: (lambda b: b + b"\0" * (-len(b) % 4))(("res://" + name).encode()) for name in files}
    head = 32 + 64 + 4 + sum(4 + len(n) + 36 for n in names.values())
    base = head + pad(head)
    index, body, at = [], [], 0
    for name, data in files.items():
        index.append(struct.pack("<I", len(names[name])) + names[name] + struct.pack("<QQ", at, len(data)) + hashlib.md5(data).digest() + bytes(4))
        body.append(data + bytes(pad(len(data))))
        at += len(data) + pad(len(data))
    start = struct.pack("<4s5IQ", b"GDPC", 2, *godot, 0, base) + bytes(64) + struct.pack("<I", len(files))
    return b"".join([start, *index, bytes(pad(head)), *body])


def replace_once(files, name, old, new):
    text = files[name].decode()
    if text.count(old) != 1:
        raise Trouble(f"{name} has changed, cannot find: {old}")
    files[name] = text.replace(old, new).encode()


def for_the_web(files):
    files = {n: d for n, d in files.items() if not n.startswith(LEAVE_OUT)}
    # boot.tscn is the updater and anti-cheat launcher of the download. A browser starts with web_boot.tscn.
    files["classic/online/wrapper.gd"] = (HERE / "game/wrapper.gd").read_bytes()
    files["classic/web_boot.gd"] = (HERE / "game/web_boot.gd").read_bytes()
    files["classic/web_boot.tscn"] = (HERE / "game/web_boot.tscn").read_bytes()
    for name, old, new in PATCHES:
        if name != NOTES or name in files:
            replace_once(files, name, old, new)
    return files


def signed(body, signature, pem):
    """RSA with PKCS #1 v1.5 and SHA-256, as boot.gd checks it."""
    der = base64.b64decode("".join(line for line in pem.split("\n") if "-----" not in line))

    def part(at):  # what is in the DER value at this place, and where the next one is
        size, at = der[at + 1], at + 2
        if size & 0x80:
            n = size & 0x7F
            size, at = int.from_bytes(der[at : at + n], "big"), at + n
        return at, at + size

    inside, _ = part(0)
    _, bits = part(inside)
    pair, _ = part(part(bits)[0] + 1)
    a, b = part(pair)
    c, d = part(b)
    n, e = int.from_bytes(der[a:b], "big"), int.from_bytes(der[c:d], "big")
    size = (n.bit_length() + 7) // 8
    end = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(body).digest()
    right = b"\0\1" + b"\xff" * (size - len(end) - 3) + b"\0" + end
    return len(signature) == size and pow(int.from_bytes(signature, "big"), e, n).to_bytes(size, "big") == right


def newest(server, mine, pem):
    """(build, piece) of the newest update for a download of this build, or None if there is none."""
    with urllib.request.urlopen(f"{server}/patch/latest.txt", timeout=8) as line:
        signature, _, body = line.read(1 << 20).partition(b"\n")
    try:
        fine = signed(body, base64.b64decode(signature), pem)
    except ValueError:
        fine = False
    if not fine:
        raise Trouble("The list of updates is not signed by the makers of the game.")
    news = json.loads(body)
    if news["build"] <= mine:
        return None
    piece = news["from"].get(str(mine))
    if not piece:
        raise Trouble(f"Build {news['build']} is out, but it cannot be laid over build {mine} any more. A new download is needed.")
    if not re.fullmatch(r"[\w-]+\.pck", piece["file"]):
        raise Trouble("Unexpected name of an update.")
    return news["build"], piece


def lay_over(files, server, build, piece):
    with urllib.request.urlopen(f"{server}/patch/{piece['file']}", timeout=60) as line:
        data = line.read(piece["size"] + 1)
    if hashlib.sha256(data).hexdigest() != piece["sha256"]:
        raise Trouble("The update did not arrive whole.")
    return {**files, **read_pck(data)[1], "build.txt": str(build).encode()}


def inline_js(text):
    return re.sub(r"<(?=/script|!--|script)", r"\\x3C", text, flags=re.I)


def write_page(godot, files, out):
    parts = {"game.wasm": (HERE / "runtime/godot.wasm").read_bytes(), "game.pck": write_pck(godot, for_the_web(files))}
    data = []
    for name, raw in parts.items():
        packed = gzip.compress(raw, 6, mtime=0)
        data += [f'<script type="text/plain" data-file="{name}">{base64.b64encode(packed[i:i + PIECE]).decode()}</script>' for i in range(0, len(packed), PIECE)]
    worklets = {f"game.{w}.js": (HERE / f"runtime/godot.{w}.js").read_text("utf-8") for w in ("audio.worklet", "audio.position.worklet")}
    fill = {
        "BUILD": files["build.txt"].decode().strip(),
        "ICON": base64.b64encode(files["icon.png"]).decode(),
        "ENGINE": inline_js((HERE / "runtime/godot.js").read_text("utf-8")),
        "DATA": "\n".join(data),
        "SIZES": json.dumps({n: len(d) for n, d in parts.items()}),
        "WORKLETS": inline_js(json.dumps(worklets)),
    }
    page = re.sub(r"@([A-Z]+)@", lambda m: fill[m[1]], (HERE / "shell.html").read_text("utf-8"))
    # The old one stays until the new one is whole.
    fresh = out.with_suffix(".new")
    fresh.write_bytes(page.encode())
    for left in range(20, -1, -1):
        try:
            return os.replace(fresh, out)
        except PermissionError:  # Windows, while a browser is still reading the old one
            if not left:
                fresh.unlink()
                raise Trouble("The old page is in use, try again.")
            time.sleep(0.5)


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with zipfile.ZipFile(sys.argv[1]) as z:
        godot, files = read_pck(z.read(next(n for n in z.namelist() if n.endswith(".pck"))))
    files = {n: d for n, d in files.items() if not n.startswith(LEAVE_OUT)}
    dist = HERE / "dist"
    dist.mkdir(exist_ok=True)
    (dist / BASE).write_bytes(write_pck(godot, files))
    mine = int(files["build.txt"])
    news = newest(SERVER, mine, files["patch.pub"].decode())
    if news:
        files = lay_over(files, SERVER, *news)
    write_page(godot, files, dist / PAGE)
    print(f"Build {news[0] if news else mine}, laid over {mine}: {dist / PAGE}")
    mine = [HERE / n for n in ("play.py", "Play online.bat", "build.py", "shell.html", "README.md")]
    mine += [p for d in ("runtime", "game", "licenses") for p in sorted((HERE / d).iterdir())]
    with zipfile.ZipFile(dist / "Skeletrix Island online.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for path in mine:
            z.write(path, "Skeletrix Island online/" + path.relative_to(HERE).as_posix())
        z.write(dist / BASE, "Skeletrix Island online/" + BASE)
    print(f"To pass on: {dist / 'Skeletrix Island online.zip'}")


if __name__ == "__main__":
    try:
        main()
    except Trouble as why:
        sys.exit(str(why))
