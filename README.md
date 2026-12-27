# Skeletrix Island for the web

`dist/Skeletrix Island.html` is the whole game in one file (Godot 4.7.2 compiled to WASM + the game's pack).
Open it with a double click or put it on any web host. Opened like that it has everything but online play.

## Online play and signing in

The game server only lets in players who are signed in, and knows them by an `X-Key` header, which a web page cannot send.
`play.py` does that for the page:

1. Unpack `Skeletrix Island online.zip` from the releases (or run `build.py` here).
2. Start `Play online.bat`, or `python play.py` on a Mac or Linux. Python 3.8 or newer is needed, nothing else.
3. Sign in with a password account or Steam, and press PLAY. To use another browser, open http://127.0.0.1:47762/ in it.

It only listens on this computer, talks to nobody but the game server, only answers the game's own page, and never stores or
prints keys. The key stays in the browser, as it stays in the player's own file with the download.

It does not bring Easy Anti-Cheat. The game says so to the server, and the server decides which games such a player may join.

### Updates

`play.py` looks for a newer build when it starts, whenever the page is opened, and when the game server turns an old build
away. It uses the game's own updates (`/patch/latest.txt`), checks the makers' signature as `boot.gd` does, lays the update
over `base.pck` and puts the finished page in place of the old one. If anything goes wrong the old page stays.
It cannot bring a new Godot version, and if an update rewrites one of the places `build.py` changes, it says so and
`PATCHES` needs a look. `Skeletrix Island.html` on its own never updates.

## Build it again

    python build.py "path/to/Skeletrix Island for Windows.zip"

It lays the newest update over the zip and writes the page and the online zip to `dist/`.

Only Python is needed. If the game moves to another Godot version, replace `runtime/` with the files of
`web_nothreads_release.zip` from that version's official export templates.

## What differs from the Windows download

- It starts at `web_boot.tscn`, which shows the sign-in when `play.py` is there. `boot.tscn` (updater and anti-cheat
  launcher) is for the download only, so this file
  does not update itself, `play.py` does that.
- No Easy Anti-Cheat; it does not exist for browsers. The game tells the server so, and the server decides who may play.
- `guard.txt` (anti-cheat client secret), `guard.dll` and the native WebRTC add-on are left out. Browsers have WebRTC.
- The project name is "Skeletrix Island" and not "Battle Royale V3", because browsers show it on the tab.

All changes to the game's own files are in the list `PATCHES` in `build.py`. The new files are in `game/`.

## How it works

`shell.html` holds the page. `build.py` puts the engine and the pack into it as gzip in base64 pieces. When Godot
asks for `game.wasm` and `game.pck`, the page hands them over from itself, so nothing is downloaded.

Licenses of the engine and libraries: `licenses/`.
