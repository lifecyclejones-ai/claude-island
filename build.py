"""Turns the Windows download of Skeletrix Island into one .html file.

    python build.py "path/to/Skeletrix Island for Windows.zip"

Needs only Python 3.9+. runtime/ is Godot's official web_nothreads_release template and has to be
the same Godot version as the game (4.7.2). The result is dist/Skeletrix Island.html.
"""
import base64, gzip, hashlib, json, re, struct, sys, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PIECE = 6 * 1024 * 1024  # bytes per <script>, a multiple of 3 so every piece is whole base64

# Windows-only parts. guard.txt holds the anti-cheat client secret: it must never be in a web page.
LEAVE_OUT = ("guard.txt", "addons/", ".godot/extension_list.cfg")


def read_pck(data):
    magic, version, major, minor, patch, flags, base = struct.unpack_from("<4s5IQ", data)
    if magic != b"GDPC" or version != 2 or flags & 1:
        sys.exit(f"Unexpected pack: {magic} version {version} flags {flags}")
    at = 32 + 64
    (count,) = struct.unpack_from("<I", data, at)
    at += 4
    files = {}
    for _ in range(count):
        (n,) = struct.unpack_from("<I", data, at)
        name = data[at + 4 : at + 4 + n].rstrip(b"\0").decode().removeprefix("res://")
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
        sys.exit(f"{name} has changed, cannot find: {old}")
    files[name] = text.replace(old, new).encode()


def for_the_web(files):
    files = {n: d for n, d in files.items() if not n.startswith(LEAVE_OUT)}
    # boot.tscn is the updater and anti-cheat launcher of the download. A browser starts with the game itself.
    replace_once(files, "project.godot", 'run/main_scene="res://classic/boot.tscn"', 'run/main_scene="res://classic/company.tscn"')
    replace_once(files, "project.godot", 'config/name="Battle Royale V3"', 'config/name="Skeletrix Island"')  # what the browser tab says
    return files


def inline_js(text):
    return re.sub(r"<(?=/script|!--|script)", r"\\x3C", text, flags=re.I)


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with zipfile.ZipFile(sys.argv[1]) as z:
        godot, files = read_pck(z.read(next(n for n in z.namelist() if n.endswith(".pck"))))
    icon = files["icon.png"]
    parts = {"game.wasm": (HERE / "runtime/godot.wasm").read_bytes(), "game.pck": write_pck(godot, for_the_web(files))}

    data = []
    for name, raw in parts.items():
        packed = gzip.compress(raw, 9, mtime=0)
        print(f"{name}: {len(raw):,} -> {len(packed):,}")
        data += [f'<script type="text/plain" data-file="{name}">{base64.b64encode(packed[i:i + PIECE]).decode()}</script>' for i in range(0, len(packed), PIECE)]
    worklets = {f"game.{w}.js": (HERE / f"runtime/godot.{w}.js").read_text("utf-8") for w in ("audio.worklet", "audio.position.worklet")}
    fill = {
        "ICON": base64.b64encode(icon).decode(),
        "ENGINE": inline_js((HERE / "runtime/godot.js").read_text("utf-8")),
        "DATA": "\n".join(data),
        "SIZES": json.dumps({n: len(d) for n, d in parts.items()}),
        "WORKLETS": inline_js(json.dumps(worklets)),
    }
    page = re.sub(r"@([A-Z]+)@", lambda m: fill[m[1]], (HERE / "shell.html").read_text("utf-8"))
    out = HERE / "dist/Skeletrix Island.html"
    out.parent.mkdir(exist_ok=True)
    out.write_bytes(page.encode())
    print(f"{out}: {out.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
