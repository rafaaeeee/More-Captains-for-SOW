================================================================================
  BOSS CAPTAINS UNIFIED — v113 (Oodle 5) + CaptainForms.dll v0.14.20 Release
  Middle-earth: Shadow of War (Steam v1.21)
================================================================================

[ENGLISH]

OVERVIEW
Convert Nemesis Captains into 11 playable-roster Boss & Non-Orc Allied Captains
with full combat AI, Fight Pit support, Showdowns, Online Siege compatibility,
real-time per-boss voice mutes, and decoupled Auto-Leash — controlled via the
built-in F8 menu.

INCLUDED ROSTER (11 BOSSES / CAPTAINS)
  Ringwraiths:
    1. Witch-king of Angmar   — Ringwraith Leader / Mace
    2. Isildur                — Permanent Warform / Raise Slam
    3. Nazgul Sisters         — Twin Bosses / 2-in-1 Kusarigama
    4. Suladan                — Head-Exploder / Curse Dome
    5. Helm Hammerhand        — War Hammer / Friendly Drake & Ghuls

  Dark Lords & Maiar:
    6. Tar-Goroth (Balrog)    — 75k HP / Fireball & Whip
    7. Sauron (War Form)      — 70k HP / Flanged Mace & Fire
    8. Annatar (Fair Form)    — Lord of Gifts / Fire Ring AoE

  Gondor & Lithlad:
    9. Baranor                — 100k HP / Executions, Bomb & Crossbow
   10. Idril                  — 90k HP / Agile Sword, Fire Bomb & Executions
   11. General Castamir       — 135k HP / Tank Commander, Sword & Executions

WHAT'S NEW IN v113 + v0.14.20 RELEASE
  - Added General Castamir (#11 — Gondor & Lithlad): full save persistence
    (official GP_Castimir hash), fast Fight Pit unsheathe intro (1.97s),
    single PIT-INTRO voice trigger, 2.5-3.5s sword executions, Super Armor,
    and filtered combat war lines (World/Pit/Siege).
  - Oodle 5 (Kraken) Compression on BossCaptains_Unified.arch06:
      Reduced from 57.54 MB -> 7.11 MB (-87.6%, 8.09x, 878/878 chunks)
      so the game loads game.gamedb through OodleLZ_Decompress just like
      vanilla archives, ensuring compatibility with Oodle-hook mods.
      (No oo2core_5_win64.dll is bundled or redistributed.)
  - Quiet Release Build (SOW_RELEASE_QUIET=1):
      Verbose debug logging silenced for zero gameplay I/O overhead
      (486,400 B, -27 KB vs. dev build), keeping only essential boot/error logs.

REQUIREMENTS
  - Middle-earth: Shadow of War (Steam v1.21, x64)
  - Shadow of War Mod Loader (bink2w64.dll in <GameDir>\x64\)
    NOTE: bink2w64.dll is NOT included in this package. Use your own Mod Loader.

INSTALLATION
  1. Close Shadow of War completely.
  2. Extract this ZIP into your game root folder (<GameDir>\) so that:
       <GameDir>\mods\BossCaptains_Unified.arch06
       <GameDir>\x64\plugins\CaptainForms.dll
       <GameDir>\x64\plugins\CaptainForms.ini
     are placed in those exact folders.
     (If upgrading, remove any older BossCaptains_Unified.arch06 first.
      If you want to keep your custom settings, do not overwrite CaptainForms.ini.)
  3. Open <GameDir>\x64\default.archcfg  (NOT the root folder!)
     with a text editor (preserve Windows CRLF line endings) and add BOTH
     lines right BEFORE "; DLC archives.":
       ..\Mods\BossCaptains_Unified.arch06
       Mods\BossCaptains_Unified.arch06
     (Search order is bottom-up. Make a backup of default.archcfg first!)

UNINSTALLATION
  1. Close Shadow of War completely.
  2. Remove both lines you added from <GameDir>\x64\default.archcfg.
  3. Delete:
       <GameDir>\mods\BossCaptains_Unified.arch06
       <GameDir>\x64\plugins\CaptainForms.dll
       <GameDir>\x64\plugins\CaptainForms.ini  (optional)

MENU GUIDE (DEFAULT HOTKEY: F8 — also accessible via F10 -> Captains)
  - Captains : Capture selected captain from the Army Details screen, set level
               (1-85, quick buttons Lv 62 / Lv 80), choose any of the 11 presets,
               convert (Follower / Bodyguard), and summon in Open World.
               WARNING: Never set custom Bosses as Online Overlords!
  - Voices   : Master Mute toggle + individual real-time voice mute toggles
               for all 11 Bosses/Captains.
  - Options  : Decoupled Auto-Leash toggle (pauses teleport only; spawns, AI
               targeting & voices stay active), Include Humans (Baranor, Idril
               & Castamir), Include Balrog, Max Distance (15-40m), Open World
               Override, Save/Clone Template, Garrison Trait-Lock Fix, Hotkey.
  - Status   : Target telemetry and live RAM bundle/weapon load status.

COMPATIBILITY NOTE (Oodle 5 & Mod Loaders)
  BossCaptains_Unified.arch06 is compressed with standard LTAR v4 Oodle 5
  (Kraken) chunks matching vanilla HotChunk.Arch06. Mods that hook
  OodleLZ_Decompress before game.gamedb loads can now see the database cleanly.
  (Depending on your specific Mod Loader injection timing, plugins loaded after
  game.gamedb is already parsed into RAM may still miss the initial load.)

--------------------------------------------------------------------------------

[PORTUGUES - PT-BR]

VISAO GERAL
Converta Capitaes Nemesis em 11 Bosses e Capitaes aliados nao-Orc com IA de
combate completa, suporte ao Fight Pit (Arena), Showdowns, Cerco Online, mute
de voz individual em tempo real e coleira (Auto-Leash) desacoplada — tudo pelo
menu F8 integrado.

ELENCO INCLUIDO (11 BOSSES / CAPITAES)
  Ringwraiths:
    1. Witch-king of Angmar   — Lider Nazgul / Maca
    2. Isildur                — Warform permanente / Raise Slam
    3. Nazgul Sisters         — Gemeas / Kusarigama 2-em-1
    4. Suladan                — Head-Exploder / Cupula de Maldicao
    5. Helm Hammerhand        — Martelo de Guerra / Drake e Ghuls aliados

  Dark Lords & Maiar:
    6. Tar-Goroth (Balrog)    — 75k HP / Bola de Fogo e Chicote
    7. Sauron (War Form)      — 70k HP / Maca Flangeada e Fogo
    8. Annatar (Fair Form)    — Senhor dos Dons / Anel de Fogo em Area

  Gondor & Lithlad:
    9. Baranor                — 100k HP / Execucoes, Bomba e Besta
   10. Idril                  — 90k HP / Espada agil, Bomba de Fogo e Execucoes
   11. General Castamir       — 135k HP / Comandante Tanque, Espada e Execucoes

NOVIDADES NA v113 + v0.14.20 RELEASE
  - General Castamir (#11 — Gondor & Lithlad): persistencia 100% no save
    (hash oficial GP_Castimir), entrada rapida no Fight Pit (1.97s), PIT-INTRO
    unico, execucoes de espada (2.5-3.5s), Super Armor e falas filtradas de
    guerra (Mundo / Arena / Cerco).
  - Compressao Oodle 5 (Kraken) no BossCaptains_Unified.arch06:
      Reduzido de 57.54 MB -> 7.11 MB (-87.6%, 8.09x, 878/878 chunks)
      permitindo que o jogo carregue o game.gamedb via OodleLZ_Decompress
      como os arquivos originais (nenhum oo2core_5_win64.dll e redistribuido).
  - Release Silenciosa (SOW_RELEASE_QUIET=1):
      Logs verbosos desativados para zero custo de I/O durante o gameplay
      (486,400 B, -27 KB vs. build dev), mantendo apenas boot/erros essenciais.

REQUISITOS
  - Middle-earth: Shadow of War (Steam v1.21, x64)
  - Shadow of War Mod Loader (bink2w64.dll em <PastaDoJogo>\x64\)
    AVISO: bink2w64.dll NAO esta incluido neste pacote. Use o seu Mod Loader.

INSTALACAO
  1. Feche completamente o Shadow of War.
  2. Extraia este ZIP na pasta raiz do jogo (<PastaDoJogo>\) mantendo:
       <PastaDoJogo>\mods\BossCaptains_Unified.arch06
       <PastaDoJogo>\x64\plugins\CaptainForms.dll
       <PastaDoJogo>\x64\plugins\CaptainForms.ini
     (Se estiver atualizando, remova o BossCaptains_Unified.arch06 antigo antes.
      Para manter suas preferencias, nao sobrescreva seu CaptainForms.ini.)
  3. Abra <PastaDoJogo>\x64\default.archcfg  (NAO o da pasta raiz!)
     preservando quebras CRLF e adicione AMBAS as linhas logo ANTES de
     "; DLC archives." (faca backup do arquivo antes!):
       ..\Mods\BossCaptains_Unified.arch06
       Mods\BossCaptains_Unified.arch06

DESINSTALACAO
  1. Feche o Shadow of War.
  2. Remova as duas linhas adicionadas em <PastaDoJogo>\x64\default.archcfg.
  3. Apague:
       <PastaDoJogo>\mods\BossCaptains_Unified.arch06
       <PastaDoJogo>\x64\plugins\CaptainForms.dll
       <PastaDoJogo>\x64\plugins\CaptainForms.ini  (opcional)

GUIA DO MENU (TECLA PADRAO: F8 — ou F10 -> Captains)
  - Captains : Capture o capitao selecionado na tela de Detalhes do Exercito,
               ajuste o nivel (1-85, atalhos Lv 62 / Lv 80), escolha um dos 11
               presets, converta (Aliado / Guarda-Costas) e invoque em Mundo Aberto.
               ATENCAO: Nunca coloque Bosses customizados como Soberano Online!
  - Voices   : Mute geral + toggles individuais em tempo real para os 11 Bosses.
  - Options  : Coleira (Auto-Leash) desacoplada (pausa apenas teleporte; spawn,
               IA e vozes seguem ativos), incluir Humanos (Baranor, Idril e
               Castamir), incluir Balrog, distancia maxima (15-40m), override
               em Mundo Aberto, Template, Fix de Garrison e tecla do menu.
  - Status   : Telemetria do alvo e status de carregamento dos bundles na RAM.

NOTA DE COMPATIBILIDADE (Oodle 5 & Loaders)
  O BossCaptains_Unified.arch06 usa chunks LTAR v4 Oodle 5 (Kraken), no mesmo
  padrao do HotChunk.Arch06 vanilla. Mods que interceptam OodleLZ_Decompress
  antes do carregamento do game.gamedb passam a enxergar o banco normalmente.

================================================================================
  SHA-256 CHECKSUMS
================================================================================
  mods\BossCaptains_Unified.arch06 : 2EE03B2CEE561262233B88961B3AB31333AD44711873212B4F4B7CBFD8BFED73  (7,111,048 bytes)
  x64\plugins\CaptainForms.dll    : 05E93C411212F09A191F91888DDE90742874DA418EC0190C7B68DDDA7957B7F4  (486,400 bytes)
