# Skeletrix Island for the web

`dist/Skeletrix Island.html` is the whole game in one file (Godot 4.7.2 compiled to WASM + the game's pack).
Open it with a double click or put it on any web host.

## Build it again

    python build.py "path/to/Skeletrix Island for Windows.zip"

Only Python is needed. If the game moves to another Godot version, replace `runtime/` with the files of
`web_nothreads_release.zip` from that version's official export templates.

## What differs from the Windows download

- It starts at `company.tscn`. `boot.tscn` (updater and anti-cheat launcher) is for the download only, so this file
  does not update itself: build and upload it again for each release.
- No Easy Anti-Cheat; it does not exist for browsers. The game tells the server so, and the server decides who may play.
- `guard.txt` (anti-cheat client secret), `guard.dll` and the native WebRTC add-on are left out. Browsers have WebRTC.
- The project name is "Skeletrix Island" and not "Battle Royale V3", because browsers show it on the tab.

## How it works

`shell.html` holds the page. `build.py` puts the engine and the pack into it as gzip in base64 pieces. When Godot
asks for `game.wasm` and `game.pck`, the page hands them over from itself, so nothing is downloaded.

Licenses of the engine and libraries: `licenses/`.
