![More Captains for SoW Banner](assets/More_Captains_for_SOW_Banner_1300x372.png)

# More Captains for SoW — 11 Playable Bosses & Allied Captains

*Boss Captains Unified (`v113` Oodle 5 + `CaptainForms.dll v0.14.20 Release`)*

![More Captains for SoW Thumbnail](assets/More_Captains_for_SOW_Thumbnail_1920x1080.png)

Source code, GameDB build scripts, invariant/static verification suite, and optional plain-text Windows installer scripts for **More Captains for SoW (Boss Captains Unified)** — a mod for *Middle-earth: Shadow of War* (Steam v1.21) that converts Nemesis Captains into **11 playable-roster Boss & Non-Orc Allied Captains** with full combat AI, Fight Pit support, custom Showdowns, Online Siege compatibility, real-time per-boss voice mutes, and decoupled Auto-Leash via the built-in **`F8`** menu.

> **Nexus Mods page:** https://www.nexusmods.com/middleearthshadowofwar/mods/316

---

## Included Roster (11 Bosses / Captains)

### Ringwraiths (5)
1. **The Witch-king of Angmar** — Ringwraith Leader / Mace & green sky-beam AOE, shared 16-pose Nazgûl Showdown, zero friendly fire.
2. **Isildur** — Permanent Warform / Raise Slam & broadsword, shared 16-pose Nazgûl Showdown, zero friendly fire.
3. **Nazgûl Sisters (2-in-1)** — Twin duo / Kusarigama chain-sickles & 5-orb cluster, ground-only anti-freeze setup, fixed Showdown subtitles.
4. **Suladân** — Head-Exploder / Curse Dome & Haradrim curved blade, shared 16-pose Nazgûl Showdown.
5. **Helm Hammerhand** — War Hammer AoE slam + ally-safe summoned Drake & friendly Ghuls, shared 16-pose Nazgûl Showdown.

### Dark Lords & Maiar (3)
6. **Tar-Goroth (The Balrog)** — 75,000 HP / Fireball & fiery whip combos, isolated 4-pose Showdown (13 randomized Black Speech roars), zero friendly fire.
7. **Sauron (War Form)** — 70,000 HP / Flanged mace & fire attacks.
8. **Annatar (Fair Form)** — Lord of Gifts / Fire Ring AoE.

### Gondor & Lithlad (3)
9. **Baranor** — 100,000 HP / Executions, bomb & crossbow.
10. **Idril** — 90,000 HP / Agile sword, fire bomb & executions.
11. **General Castamir** — 135,000 HP / Tank commander, fast Fight Pit unsheathe intro (1.97s), single `PIT-INTRO` voice trigger, 2.5–3.5s sword executions, Super Armor, filtered combat war lines (World/Pit/Siege), and full save persistence (`GP_Castimir`).

---

## Mandatory Runtime Requirement

This plugin **requires [ReaperAnon's Middle-Earth Mod Loader](https://github.com/ReaperAnon/Middle-Earth-Mod-Loader)** (`bink2w64.dll` with the **`F10`** menu).
- Do **NOT** use *Shadow of War DLL Loader* (Nexus mod 99) — it is incompatible.
- Neither `bink2w64.dll` nor `oo2core_5_win64.dll` is included in this repository or any release package.

---

## What's New in `v2.0` (`v113` Oodle 5 + `v0.14.20 Release`)
- **Expanded from 6 → 11 playable Bosses/Captains:** added **Sauron (War Form)**, **Annatar (Fair Form)**, **Baranor**, **Idril**, and **General Castamir**.
- **Oodle 5 (Kraken) Compression on `BossCaptains_Unified.arch06`:** reduced from `57.54 MB` → **`7.11 MB`** (`-87.6%`, `8.09x`, `878/878` chunks), matching vanilla `HotChunk.Arch06` LTAR v4 loading through `OodleLZ_Decompress` for improved compatibility with Oodle-hook mods.
- **Quiet Release Build (`SOW_RELEASE_QUIET=1`):** verbose debug logging silenced for zero gameplay disk I/O (`486,400 B`, `-27 KB` vs. dev build), keeping only essential boot/error logs (`21/21` hooks intact).
- **Decoupled Auto-Leash & `F8` Menu Overhaul:** dedicated tabs (`Captains`, `Voices`, `Options`, `Status`), individual real-time voice mutes for all 11 bosses, `Include Humans` / `Include Balrog` toggles, level quick buttons (`Lv 62` / `Lv 80`), template cloning, and Garrison Trait-Lock Fix.

---

## Repository Layout

| Path | Description |
| :--- | :--- |
| `src/` | Complete C++20 source code for `CaptainForms.dll` (`v0.14.20 Release`, `dllmain.cpp`, `mod.cpp`, `menu.cpp`, `settings.cpp`, bundled `ImGui/`, and `Modloader/modloaderapi.h`). |
| `scripts/` | Python GameDB build, audit, guard, invariant (`verify_v*.py`), and static verification scripts (`build_boss_captains.py`, `lab_verify_boss_captains.py`, `blindagem_guard.py`, `frozen_bosses_hashes.json`). |
| `installer/` | Optional transparent `Install.bat`, `Uninstall.bat`, and bilingual `README.txt` (excluded from the clean Nexus upload ZIP to avoid automated `.bat` quarantine flags). |
| `config/` | Default `CaptainForms.ini` (all 11 voice mutes initialized to `0`). |
| `assets/` | Official 11-boss banner (`1300×372` PNG) and thumbnail (`1920×1080` PNG). |

---

## Building `CaptainForms.dll` from Source

The C++ project in `src/` is completely self-contained (zero external library dependencies beyond Windows SDK + MSVC v143).

### Prerequisites
- Visual Studio 2022 or **Visual Studio 2022 Build Tools** with:
  - Desktop development with C++ (`v143` toolset)
  - Windows 10/11 SDK

### Build Steps (Windows PowerShell / Developer Command Prompt)
```powershell
& "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\MSBuild\Current\Bin\MSBuild.exe" `
  "src\Shadow of War Sample Project.vcxproj" `
  /p:Configuration=Release /p:Platform=x64 /t:Rebuild /m
```
- Quiet Release mode (`#define SOW_RELEASE_QUIET 1` in `src/mod.cpp`) preserves all `21/21` hooks while silencing verbose runtime telemetry/debug logs.

---

## Installation (Manual)

1. Install **[ReaperAnon's Middle-Earth Mod Loader](https://github.com/ReaperAnon/Middle-Earth-Mod-Loader)** first (rename original `x64\bink2w64.dll` to `bink2w64_.dll`, place loader's `bink2w64.dll` and `modloader\` in `x64\`).
2. Extract the release ZIP into your root `ShadowOfWar\` folder so these exact paths exist:
   - `mods\BossCaptains_Unified.arch06`
   - `x64\plugins\CaptainForms.dll`
   - `x64\plugins\CaptainForms.ini` *(skip if keeping existing settings)*
3. Back up `ShadowOfWar\x64\default.archcfg` (preserving Windows CRLF line endings), then insert **both** lines directly **before** `; DLC archives.`:
   ```text
   ..\Mods\BossCaptains_Unified.arch06
   Mods\BossCaptains_Unified.arch06
   ```

> **Tip:** Press **`F8`** (or **`F10` → Captains**) in-game. **Never** set custom Bosses as Online Overlords!

*(Optional)* Plain-text `installer/Install.bat` and `installer/Uninstall.bat` perform the exact same steps idempotently with timestamped backups of `x64\default.archcfg`, never touching `bink2w64.dll`.

---

## Release Hashes (`v2.0` — `v113` Oodle 5 + `v0.14.20 Release`)

| Artifact | Size | SHA-256 |
| :--- | ---: | :--- |
| `BossCaptains_Unified_v113_v0.14.20.zip` | `7,280,168 B` | `01325AE8822E4FE966A2CEC83C1DEE326C7EB207ABB62C3531154A39624F693D` |
| `mods\BossCaptains_Unified.arch06` (`v113`, Oodle 5) | `7,111,048 B` | `2EE03B2CEE561262233B88961B3AB31333AD44711873212B4F4B7CBFD8BFED73` |
| `x64\plugins\CaptainForms.dll` (`v0.14.20 Release`) | `486,400 B` | `05E93C411212F09A191F91888DDE90742874DA418EC0190C7B68DDDA7957B7F4` |
| `x64\plugins\CaptainForms.ini` (default) | `393 B` | `A3F45F8F337F91C13AFC2A3998C4EA2627FA4CFA0BA578A367AC43CF1872032A` |
| `README.txt` | `9,821 B` | `FD4066AD3C1345E49583020D6FC8CF8BC1D106BA982A79E853D41E9DAB53041D` |

---

## Security / Anti-Tamper Note
- Contains **no** obfuscated code, **no** network calls, **no** `bink2w64.dll` proxy replacement, **no** `oo2core_5_win64.dll` redistribution, and **no** encoded/Base64 scripts.
- All `21` hooks use ReaperAnon's Mod Loader API strictly inside `ShadowOfWar.exe` (Steam v1.21).

## Credits
- **ReaperAnon** — Middle-Earth Mod Loader (`modloaderapi.h`)
- **ocornut** — Dear ImGui (`src/ImGui/`, MIT License — see `src/ImGui/LICENSE.txt`)
- **SeiKur0** & the SoW Modding Community / GameDB docs team
- **Monstey** — early Boss Captains inspiration
- **Monolith Productions** — *Middle-earth: Shadow of War*
