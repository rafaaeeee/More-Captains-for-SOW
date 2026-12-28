========================================================================
  BOSS CAPTAINS UNIFIED - v76 + CaptainForms.dll v0.10.10 (Release)
  Middle-earth: Shadow of War (Steam v1.21)
========================================================================

All 6 iconic Bosses playable as Nemesis Army Captains / Bodyguards /
Online Siege allies / Fight Pit duelists with custom Showdowns & voice
lines (Campaign & DLC compatible):

  1. Tar-Goroth (Balrog)         - 75,000 HP, custom Showdown (4 roars/poses)
  2. The Witch-king of Angmar    - 50,000 HP, shared Nazgul Showdown (16 poses)
  3. Isildur (Nazgul)            - 50,000 HP, shared Nazgul Showdown (16 poses)
  4. Nazgul Sisters (2-in-1)     - 38,000 HP each, ground-only + 5-orb cluster
  5. Suladan (Nazgul)            - 50,000 HP, shared Nazgul Showdown (16 poses)
  6. Helm Hammerhand (Nazgul)    - 50,000 HP, ally-safe Drake + Ghuls + Showdown

------------------------------------------------------------------------
REQUIREMENTS
------------------------------------------------------------------------
- Middle-earth: Shadow of War (Steam v1.21)
  (The game root folder <GameDir> contains mods\ and x64\; the game
   executable is located at <GameDir>\x64\ShadowOfWar.exe.)
- Middle-earth: Shadow of War DLL Loader (bink2w64.dll) installed in:
    <GameDir>\x64\
  (bink2w64.dll is NOT included in this package and is never modified.)

------------------------------------------------------------------------
AUTOMATIC INSTALLATION / UNINSTALLATION (RECOMMENDED)
------------------------------------------------------------------------
- Close the game before running either script.
- Run Install.bat:
    * Auto-detects <GameDir> (script folder, parent folder, or common
      Steam library paths; asks manually if not found).
    * Copies mods\BossCaptains_Unified.arch06 and
      x64\plugins\CaptainForms.dll.
    * Preserves an existing x64\plugins\CaptainForms.ini (only copies
      the default INI if missing).
    * Never touches bink2w64.dll (only warns if missing).
    * Creates a timestamped backup of <GameDir>\x64\default.archcfg
      (default.archcfg.bak_YYYYMMDD_HHMMSS, never overwriting backups).
    * Idempotently adds both required lines before "; DLC archives."
      preserving CRLF line endings and all other installed mods.
- Run Uninstall.bat:
    * Creates a timestamped backup of <GameDir>\x64\default.archcfg.
    * Removes only the two BossCaptains_Unified.arch06 entries,
      mods\BossCaptains_Unified.arch06, and x64\plugins\CaptainForms.dll.
    * Asks whether to keep or remove x64\plugins\CaptainForms.ini.
    * Leaves bink2w64.dll and all other mods untouched.

------------------------------------------------------------------------
MANUAL INSTALLATION (ENGLISH)
------------------------------------------------------------------------
1. Close the game.
2. Copy the folders from this archive directly into your Shadow of War
   root folder (<GameDir>, where mods\ and x64\ are located; the exe
   is at <GameDir>\x64\ShadowOfWar.exe):
     - mods\BossCaptains_Unified.arch06
     - x64\plugins\CaptainForms.dll
     - x64\plugins\CaptainForms.ini (skip if you already have one)
3. Make a backup of <GameDir>\x64\default.archcfg first, then add BOTH
   lines right before "; DLC archives." (bottom-up search order):
     ..\Mods\BossCaptains_Unified.arch06
     Mods\BossCaptains_Unified.arch06
4. Launch the game. Press [F8] (configurable in menu/INI) to open the
   Captain Forms panel, capture a Captain in the Army menu, pick a Boss,
   and convert.

UPGRADE NOTICE:
- If upgrading from an older version (e.g., standalone WitchKing /
  Balrog MVP .arch06 or older BossCaptains_Unified builds), REMOVE the
  old .arch06 entries from <GameDir>\x64\default.archcfg and replace
  both BossCaptains_Unified.arch06 and CaptainForms.dll together.
- Your existing CaptainForms.ini settings are preserved if you skip
  overwriting CaptainForms.ini (Install.bat preserves it automatically).

------------------------------------------------------------------------
INSTALACAO MANUAL (PORTUGUES)
------------------------------------------------------------------------
1. Feche o jogo.
2. Voce pode simplesmente executar Install.bat (recomendado) ou copiar
   manualmente as pastas deste arquivo para a pasta raiz do Shadow of
   War (<GameDir>, onde ficam mods\ e x64\; o executavel fica em
   <GameDir>\x64\ShadowOfWar.exe):
     - mods\BossCaptains_Unified.arch06
     - x64\plugins\CaptainForms.dll
     - x64\plugins\CaptainForms.ini (pule se voce ja tiver um)
3. Faca backup de <GameDir>\x64\default.archcfg antes e adicione AS DUAS
   linhas logo antes de "; DLC archives." (ordem de busca bottom-up):
     ..\Mods\BossCaptains_Unified.arch06
     Mods\BossCaptains_Unified.arch06
4. Inicie o jogo. Pressione [F8] para abrir o menu Captain Forms,
   capture um Capitao na tela do Exercito, escolha o Boss e converta.
   Para desinstalar com seguranca, execute Uninstall.bat.

AVISO DE ATUALIZACAO:
- Ao atualizar de versoes antigas (ex.: balrog_mvp_*.arch06 ou builds
  antigas do BossCaptains_Unified), remova as linhas antigas de
  <GameDir>\x64\default.archcfg e substitua BossCaptains_Unified.arch06
  + CaptainForms.dll juntos.

------------------------------------------------------------------------
CHANGELOG - v76 + v0.10.10 Release
------------------------------------------------------------------------
- Custom Fight Pit / Showdown presentations for ALL 6 Bosses (Campaign
  only; Online Siege & Throne Room safely guarded):
    * Shared 16-animation Showdown pool across the 5 Nazgul (Witch-king,
      Isildur, Suladan, Helm Hammerhand, Nazgul Sisters) - ground-only,
      no A-pose, no long tail animations (#14, #20, T11 excluded).
    * Isolated 4-animation Showdown pool for Tar-Goroth (Balrog) with
      13 randomized Black Speech roar Dialog.Events.
    * Dedicated Shuffle Bag (no consecutive repeats) per Boss with
      dynamic Combatant2_DialogEnd cut straight into combat.
- Fixed Nazgul Sisters subtitle display flag on Showdown trigger
  (0x8EB03467.0xC0EFBE12 = 1).
- Real-time F8 Mute toggle (Global & per-Boss) covering all 6 Bosses
  and all custom Showdown lines with zero bypass.
- Quiet Release build (SOW_RELEASE_QUIET=1): removes 65 verbose runtime
  telemetry/debug log calls for zero disk I/O during gameplay (keeps
  only essential boot confirmation and critical error/SEH alerts).
- Added idempotent Install.bat and Uninstall.bat scripts with safe
  timestamped backups of x64\default.archcfg.
- Includes all prior battle-tested fixes: ally-safe Helm Drake,
  friendly Ghuls, Sisters 2-in-1 mount anti-freeze, Online Siege
  auto-leash, Throne Room pause, Fight Pit autonomous targeting, and
  Garrison trait-lock.

------------------------------------------------------------------------
SHA-256 (Release Artifacts)
------------------------------------------------------------------------
BossCaptains_Unified.arch06 : 3BFE11E423934A2FE4BB08134769030326A2277A2C4573CB8E7EE9E9357CB5D8
CaptainForms.dll            : C0CB8618FEB9C87D0BD347BD015B94C074278E1590FDF8A4F451BB45B9C0EFC3
CaptainForms.ini (default)  : C9FF5535FEC084E315196455F66DB7177DC94661C80E17749AFD8067EDCED0D8
========================================================================
