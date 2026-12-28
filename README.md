![More Captains for SOW](assets/More_Captains_for_SOW_Banner_1300x372.png)

# More Captains for SoW — Balrog & All Nazgûl (6 Playable Bosses)

*Boss Captains Unified (`v76 + CaptainForms.dll v0.10.10 Release`)*

![More Captains for SoW Thumbnail](assets/More_Captains_for_SOW_Thumbnail_1920x1080.png)

Source code, GameDB build scripts, verification suite, and optional Windows installer scripts for **More Captains for SOW (Boss Captains Unified)** — a mod for *Middle-earth: Shadow of War* (Steam v1.21) that turns allied Orc Captains into **6 playable Boss Captains**:

1. **Tar-Goroth (The Balrog)** — 75,000 HP, fiery whip combos & fireballs, isolated 4-pose Showdown pool (13 randomized Black Speech roars), zero friendly fire.
2. **The Witch-king of Angmar** — 50,000 HP, spiked mace & green sky-beam AOE, always Enraged, shared 16-pose Nazgûl Showdown, zero friendly fire.
3. **Isildur (Nazgûl)** — 50,000 HP, ghostly broadsword combat, shared 16-pose Nazgûl Showdown, zero friendly fire.
4. **Nazgûl Sisters (2-in-1)** — 38,000 HP each, twin duo with kusarigama chain-sickles & 5-orb cluster attack, ground-only anti-freeze setup, fixed Showdown subtitles, zero friendly fire.
5. **Suladân (Nazgûl)** — 50,000 HP, Haradrim curved-blade & head-exploder combat, shared 16-pose Nazgûl Showdown, zero friendly fire.
6. **Helm Hammerhand (Nazgûl)** — 50,000 HP, brutal warhammer AoE slam + ally-safe summoned Drake & friendly Ghuls, shared 16-pose Nazgûl Showdown, zero friendly fire.

> **Nexus Mods page:** https://www.nexusmods.com/middleearthshadowofwar/mods/316

---

## Mandatory Runtime Requirement

This plugin **requires [ReaperAnon's Middle-Earth Mod Loader](https://github.com/ReaperAnon/Middle-Earth-Mod-Loader)** (`bink2w64.dll` with the **`F10`** menu).
- Do **NOT** use *Shadow of War DLL Loader* (Nexus mod 99) — it is incompatible.
- **`bink2w64.dll` is NOT included in this repository or any release package.**

---

## Repository Layout

| Path | Description |
| :--- | :--- |
| `src/` | Complete C++20 source code for `CaptainForms.dll` (`dllmain.cpp`, `mod.cpp`, `menu.cpp`, `settings.cpp`, bundled `ImGui/`, and `Modloader/modloaderapi.h`). |
| `scripts/` | Python GameDB build, audit, guard, and static verification scripts (`build_boss_captains.py`, `lab_verify_boss_captains.py`, `blindagem_guard.py`, `frozen_bosses_hashes.json`). |
| `installer/` | Optional transparent `Install.bat`, `Uninstall.bat`, and bilingual `README.txt` (excluded from the clean Nexus upload ZIP to avoid automated `.bat` quarantine flags). |
| `config/` | Default `CaptainForms.ini`. |
| `assets/` | Project banner (`1300×372` PNG) and thumbnail (`1920×1080` PNG). |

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
  /p:Configuration=Release /p:Platform=x64 /m
```
- Output: `build_v0_10_10_release\CaptainForms.dll`
- Quiet Release mode (`#define SOW_RELEASE_QUIET 1` in `src/mod.cpp`) strips 65 verbose runtime telemetry/debug `LogAPI` calls while preserving the 7 essential boot/error/SEH log lines.

---

## Installation (Manual)

1. Install **[ReaperAnon's Middle-Earth Mod Loader](https://github.com/ReaperAnon/Middle-Earth-Mod-Loader)** first (rename original `x64\bink2w64.dll` to `bink2w64_.dll`, place loader's `bink2w64.dll` and `modloader\` in `x64\`).
2. Copy from the release archive into your root `ShadowOfWar\` folder:
   - `mods\BossCaptains_Unified.arch06`
   - `x64\plugins\CaptainForms.dll`
   - `x64\plugins\CaptainForms.ini` *(skip if keeping existing settings)*
3. Back up `ShadowOfWar\x64\default.archcfg`, then insert **both** lines directly above `; DLC archives.`:
   ```text
   ..\Mods\BossCaptains_Unified.arch06
   Mods\BossCaptains_Unified.arch06
   ```

*(Optional)* Plain-text `installer/Install.bat` and `installer/Uninstall.bat` perform the exact same steps idempotently with timestamped backups of `x64\default.archcfg`, never touching `bink2w64.dll`.

---

## Release Hashes (`v1.5` — `v76 + v0.10.10 Release`)

| Artifact | Size | SHA-256 |
| :--- | ---: | :--- |
| `BossCaptains_Unified.arch06` (`v76`) | `57,317,760 B` | `3BFE11E423934A2FE4BB08134769030326A2277A2C4573CB8E7EE9E9357CB5D8` |
| `CaptainForms.dll` (`v0.10.10 Release`) | `385,024 B` | `C0CB8618FEB9C87D0BD347BD015B94C074278E1590FDF8A4F451BB45B9C0EFC3` |
| `CaptainForms.ini` (default) | `250 B` | `C9FF5535FEC084E315196455F66DB7177DC94661C80E17749AFD8067EDCED0D8` |

---

## Security / Anti-Tamper Note
- Contains **no** obfuscated code, **no** network calls, **no** `bink2w64.dll` proxy replacement, and **no** encoded/Base64 scripts.
- All hooks use ReaperAnon's Mod Loader API strictly inside `ShadowOfWar.exe` (Steam v1.21) for gameplay features (boss conversion, Showdown Shuffle Bag, real-time `F8` voice mute, Siege leash, Fight Pit/Ambush targeting, and ally-safe Drake fix).

## Credits
- **ReaperAnon** — Middle-Earth Mod Loader (`modloaderapi.h`)
- **ocornut** — Dear ImGui (`src/ImGui/`, MIT License — see `src/ImGui/LICENSE.txt`)
- **SeiKur0** & the SoW Modding Community / GameDB docs team
- **Monstey** — early Boss Captains inspiration
- **Monolith Productions** — *Middle-earth: Shadow of War*
