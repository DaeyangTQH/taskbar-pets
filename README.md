# Taskbar Pets

A small desktop pet for Windows 10/11 that walks, runs, sleeps and jumps on top of your taskbar.

![Taskbar Pets demo: a pet walking and jumping on the Windows taskbar](docs/demo.gif)

- Transparent, always-on-top window with no taskbar button; clicks on empty areas pass through to the apps behind it
- Drag the pet around, click it for a reaction, right-click to make it jump
- Now and then the pet says something in a speech bubble, in its own voice or with a classic quote or proverb
- Tells you which song is playing (Spotify, YouTube Music, YouTube in a browser, any app that shows up in the Windows media controls)
- Settings window opened from the system tray icon
- Walks across taskbars on multiple monitors (per-monitor DPI aware)
- 7 bundled pixel-art skins, plus support for [Codex pets](https://codex-pets.net/)
- English and Vietnamese UI
- Fully offline: no network access, no telemetry, no admin rights needed

## Requirements

- Windows 10 or 11
- [Python 3.11 or 3.12](https://www.python.org/downloads/) (tick **"Add python.exe to PATH"** when installing). Tested with Python 3.11.9.

## Run from source

The easiest way is to double-click **`run.bat`**. On the first run it creates a virtual environment in `.venv` and installs the dependencies; after that it just starts the pet.

Or do it manually:

```powershell
git clone https://github.com/DaeyangTQH/taskbar-pets.git
cd taskbar-pets
py -3 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\pythonw main.py
```

Use `python main.py` instead of `pythonw main.py` if you want to see log output in the console.

Only one instance can run at a time. To stop the pet, right-click its tray icon and choose **Quit**.

## Build a standalone EXE

`build.bat` installs the build dependencies from `requirements-dev.txt` and runs PyInstaller. There are two modes:

| Command | Output | Notes |
|---|---|---|
| `build.bat release` | `dist\TaskbarPets.exe` | One self-contained file (~47 MB), the one to publish. Starts in about 3 seconds because it unpacks itself to a temporary folder on every launch. |
| `build.bat` | `dist\TaskbarPets\TaskbarPets.exe` | A folder; starts in about 1 second. Ship the **whole `dist\TaskbarPets` folder**, not just the exe: it needs the `_internal` folder next to it. |

Single-file builds made with PyInstaller are sometimes flagged by antivirus software as a false positive. Signing the exe avoids most of that.

### Releases

Official releases are built by GitHub Actions (`.github/workflows/release.yml`), not on a developer's machine. Pushing a tag such as `v1.0.1` (it must match `__version__` in `pet/__init__.py`) builds `TaskbarPets.exe`, signs it when signing is configured, and publishes it on the [Releases](https://github.com/DaeyangTQH/taskbar-pets/releases) page.

## Usage

| Action | What it does |
|---|---|
| Drag with the left mouse button | Pick the pet up and drop it; it falls back onto the taskbar |
| Left click | The pet reacts |
| Right click | The pet jumps |

Everything else is in the system tray icon (bottom-right corner of the taskbar; it may be hidden under the **^** arrow).

Click the tray icon, or right-click it and choose **Settings…**, to open the settings window, where you can:

- change skin, import a skin, or import a Codex pet
- change size (64–160 px) and speed (0.5×–2×)
- switch language: Auto (follows the Windows display language), English or Tiếng Việt
- allow or prevent walking to other screens
- choose how often the pet talks: off, rarely (10–20 min), sometimes (3–8 min) or often (1–3 min)
- write your own lines with **Edit lines…**, for all pets or only the current one
- turn **Say which song is playing** on or off (on by default): the pet says the song title (without the artist or channel name) each time it changes and notices when the music stops
- start the pet with Windows

Changes apply immediately. The tray icon's right-click menu also has **Sleep / Wake up**, **Pause / Resume**, **Bring pet back to the main screen** (useful if the pet gets lost) and **Quit**.

## Codex pets

The app can read pets made for the Codex desktop pet format (`pet.json` + a spritesheet atlas, v1 and v2).

- Pets installed for Codex in `%USERPROFILE%\.codex\pets` (or `%CODEX_HOME%\pets`) are detected automatically.
- To add a pet downloaded from [codex-pets.net](https://codex-pets.net/), open **Settings…** from the tray icon and click **Import Codex pet (.zip)…**. Imported pets are stored in `%LOCALAPPDATA%\TaskbarPets\codex-pets`.
- You can also import an unpacked pet folder with **Import skin from folder…**.
- Every atlas row is used: idle, running left/right (walk and run), waving (click), jumping, failed (drag), waiting (sleep). While standing still the pet sometimes plays the **Running** (working) and **Review** rows, and on v2 atlases the **Look around** rows, turning its head the way it faces.

No Codex pets are included in this repository. Each pet belongs to its creator, so check its license before sharing it.

## Making your own skin

A skin is a folder containing a `manifest.json` and one sub-folder of PNG frames per animation:

```
my_cat/
  manifest.json
  idle/000.png, 001.png, ...
  walk/000.png, ...
  run/ sleep/ jump/ fall/ drag/ react/
```

```json
{
  "id": "my_cat",
  "name": { "en": "My cat", "vi": "Mèo của tôi" },
  "frame_size": [64, 64],
  "foot_anchor": [32, 62],
  "facing": "right",
  "pixel_art": true,
  "animations": {
    "idle":  { "fps": 8,  "loop": true },
    "walk":  { "fps": 10, "loop": true },
    "react": { "fps": 8,  "loop": false }
  }
}
```

- `id`: letters, digits, `_` or `-` only.
- `name`: a plain string, or a map of language code to name.
- `frame_size`: every PNG must be exactly this size (max 1024 px, max 64 frames per animation).
- `foot_anchor`: the point (in frame pixels) that should rest on the taskbar. An animation can override it with its own `"anchor"`.
- `facing`: the direction the sprites face; the app mirrors them when walking the other way.
- `pixel_art`: `true` keeps pixels sharp when scaling.
- Only `idle` is required. Missing animations fall back to similar ones (for example `run` → `walk` → `idle`).
- Optional `work`, `review` and `look` animations are played now and then instead of `idle` while the pet stands still.
- Frames are sorted naturally (`2.png` comes before `10.png`).

### Giving a pet its own voice

Put a `quotes.json` next to `manifest.json` (or next to `pet.json` for a Codex pet):

```json
{
  "en": ["Awoooo!", "Is the moon out yet?"],
  "vi": ["Huuuu!", "Trăng lên chưa nhỉ?"]
}
```

About 70% of what the pet says then comes from this file and the rest from the shared lines in `assets/quotes.json`. A language missing from the file uses only the shared lines. Each line can be up to 160 characters. The file is copied along when you import the skin, and `scripts/convert_packs.py` keeps it when it rebuilds a bundled skin.

Import the folder with **Import skin from folder…**, or copy it into `%LOCALAPPDATA%\TaskbarPets\skins` yourself.

## Where data is stored

Everything the app writes lives in `%LOCALAPPDATA%\TaskbarPets`:

| Path | Content |
|---|---|
| `settings.json` | size, speed, skin, language, last position… Delete it to reset all settings. |
| `logs\desktop_pet.log` | log file, useful when reporting a bug |
| `skins\` | skins you imported |
| `codex-pets\` | Codex pets you imported |
| `quotes\all.txt` | your own lines for every pet, one per line |
| `quotes\pets\<skin id>.txt` | your own lines for one pet |

"Start with Windows" adds a value named `TaskbarPets` under `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`; turning the option off removes it.

Versions up to 1.1.0 were called `DesktopPet`. On first start, a newer version moves `%LOCALAPPDATA%\DesktopPet` to `%LOCALAPPDATA%\TaskbarPets` (or copies it, if the old version is still running) and replaces the old `DesktopPet` startup entry with the new one. Quit the old version before starting the new one, then delete the old `DesktopPet.exe`.

## Project structure

```
main.py                 entry point: logging, single instance, starts the window
pet/
  window.py             transparent window, drawing, mouse, tray icon
  settings_window.py    settings window opened from the tray
  bubble.py             speech bubble window
  quotes.py             quote loading, user lines, no-repeat picking and when to speak
  quotes_window.py      editor for the user's own lines
  media.py              song that is playing, read from the Windows media controls
  behavior.py           state machine (idle, walk, run, sleep, jump, fall, drag, react, fidget)
  physics.py            movement, gravity and taskbar bounds
  animation.py          frame timing
  skins.py              manifest skins: loading, discovery, import
  codex.py              Codex pet loader and .zip import
  settings.py           settings file (validated, written atomically)
  i18n.py               UI strings for every language
  platform_windows.py   Win32 window styles and "start with Windows"
  paths.py              resource and user-data paths
assets/
  icon.ico              app icon
  quotes.json           shared lines every pet can say, per language
  skins/                bundled skins (each with a CREDITS.txt)
scripts/                developer tools (see below)
```

### Developer scripts

These need the dev dependencies: `.venv\Scripts\python -m pip install -r requirements-dev.txt`.

- `scripts/convert_packs.py` rebuilds the bundled skins from the original sprite packs placed in a `downloads/` folder (not included in the repo).
- `scripts/preview_sheet.py <skin folder>` renders every frame of a skin into one image for visual checking.
- `scripts/win_check.py` inspects the running pet window on Windows (window styles, taskbar alignment, click-through).

### Adding a language

Add a new table to `STRINGS` in `pet/i18n.py` with the same keys and `{placeholders}` as the English one, and add the language to `LANGUAGES`. Add a list of lines for the new language code in `assets/quotes.json` too (languages without one use the English lines). Skin names can get a translation by adding the language code to their `name` map.

## Credits

The bundled skins are free assets released under CC0, adapted (cropped and re-packed) for this app:

- **Pet Cats Pack** by [LuizMelo](https://luizmelo.itch.io/pet-cat-pack): `pixel_cat_1`
- **Animated Wild Animals** by [ScratchIO](https://opengameart.org/content/animated-wild-animals): fox, bear, deer, boar, rabbit, wolf

## Privacy

This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it. It makes no network connections at all. The song title shown in the speech bubble is read locally from Windows and is never stored or sent anywhere.

## Code signing policy

Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org) (once the project is approved; until then releases are unsigned).

- Committers and reviewers: [DaeyangTQH](https://github.com/DaeyangTQH)
- Approvers: [DaeyangTQH](https://github.com/DaeyangTQH)

Only release builds produced by the GitHub Actions workflow from this repository are signed.

## License

The source code is released under the [MIT License](LICENSE). The bundled skins keep their own CC0 license, see the `CREDITS.txt` file in each skin folder.
