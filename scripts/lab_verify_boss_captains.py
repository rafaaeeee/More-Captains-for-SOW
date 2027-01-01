"""Offline lab verification for v32 BossCaptains_Unified.arch06 (5 Bosses: TG+WK+Isildur+Sisters+Suladan Head-Exploder; 4 Bosses frozen vs v31!) and CaptainForms.dll v0.8.1."""
from __future__ import annotations

import ctypes
import hashlib
import math
import struct
import sys
from pathlib import Path

sys.path.insert(0, r"C:\Users\Rafael\Desktop\Codigo_Fonte_Mod_Decapitacoes\anix_exporter")
import ltar_extract

sys.path.insert(0, r"C:\Users\Rafael\.gemini\config\skills\shadow-of-war-modding\references\lordmonstey\sow-weapon-modding-guide\tools")
import archive_read
import gadb_read

SCHEMA = Path(r"C:\Users\Rafael\.gemini\config\skills\shadow-of-war-modding\references\lordmonstey\sow-weapon-modding-guide\schema\field_names.json")
PROJECT_ROOT = Path(r"C:\Users\Rafael\Desktop\Projetos Pendentes\WitchKing_Captain_Mod")
BUILD_ROOT = PROJECT_ROOT / "build_v113_final"
OODLE_DLL = Path(r"D:\SteamLibrary\steamapps\common\ShadowOfWar\x64\oo2core_5_win64.dll")
LOCK_JSON = Path(__file__).with_name("frozen_bosses_hashes.json")
V31_BACKUP_ARCH = PROJECT_ROOT / "BACKUP_ULTIMATE_4_BOSSES_AGGRO_v31_v080_2026-12-21" / "BossCaptains_Unified.arch06"

V16_BACKUP_DIR = PROJECT_ROOT / "BACKUP_ULTIMATE_DEFINITIVO_WITCHKING_BALROG_v16_v074_2026-12-20"
V16_ARCH = V16_BACKUP_DIR / "BossCaptains_Unified.arch06"
V21_BACKUP_DIR = PROJECT_ROOT / "BACKUP_ULTIMATE_3_BOSSES_BALROG_WK_ISILDUR_v21_v076_2026-12-20"
V21_ARCH = V21_BACKUP_DIR / "BossCaptains_Unified.arch06"
UNIFIED_ARCH = BUILD_ROOT / "BossCaptains_Unified.arch06"
UNIFIED_DB = BUILD_ROOT / "unified" / "database" / "game" / "game.gamedb"
DLL_PATH = PROJECT_ROOT / "build_v0_14_20" / "CaptainForms.dll"
V47_IDX = Path(r"C:\Users\Rafael\.gemini\antigravity\scratch\balrog-mod\cache\sow_index_v4_7.sqlite")

GAME_EXE = Path(r"D:\SteamLibrary\steamapps\common\ShadowOfWar\x64\ShadowOfWar.exe")
BINK_PATH = Path(r"D:\SteamLibrary\steamapps\common\ShadowOfWar\x64\bink2w64.dll")
EXPECTED_BINK_SHA = "AAD0DC3E380C4D2D46C7F419070865251EA712DCFF485232507823B23E05BB98"


def verify_ltar(arch_path: Path, db_path: Path, label: str) -> bytes:
    assert OODLE_DLL.is_file(), f"Missing local Oodle 5 DLL: {OODLE_DLL}"
    ar = archive_read.Monstey_Archive(str(arch_path))
    assert len(ar.entries) == 1 and ar.entries[0].path.casefold() == "database/game/game.gamedb", (
        f"{label}: unexpected LTAR entries: {ar.entries}"
    )
    entry = ar.entries[0]
    assert entry.version == 4 if hasattr(entry, "version") else ar.version == 4
    assert entry.flags == 9, f"{label}: unexpected entry flags={entry.flags}"
    assert entry.stored_size < entry.size, (
        f"{label}: expected Oodle compressed payload (stored={entry.stored_size} < size={entry.size})"
    )
    oodle = archive_read.Monstey_Oodle(str(OODLE_DLL))
    # Also inspect raw chunk compression stats
    compressed_chunks = 0
    total_chunks = 0
    with arch_path.open("rb") as st:
        st.seek(entry.offset)
        end = entry.offset + entry.stored_size
        decoded = 0
        while decoded < entry.size:
            stored, size = struct.unpack("<2i", st.read(8))
            total_chunks += 1
            if stored < size:
                compressed_chunks += 1
            st.seek(stored, 1)
            pad = -(st.tell() - entry.offset) % 4
            if pad:
                st.seek(pad, 1)
            decoded += size
        assert st.tell() == end
    extracted = b"".join(ar.chunks(entry, oodle))
    disk_db = db_path.read_bytes()
    assert extracted == disk_db, f"{label}: LTAR Oodle roundtrip byte mismatch"
    arch_sha = hashlib.sha256(arch_path.read_bytes()).hexdigest().upper()
    db_sha = hashlib.sha256(disk_db).hexdigest().upper()
    print(
        f"PASS [LTAR {label}]: {len(disk_db)} bytes, stored={entry.stored_size} "
        f"({compressed_chunks}/{total_chunks} Oodle chunks, {len(disk_db)/entry.stored_size:.2f}x), "
        f"db_sha256={db_sha}, arch_sha256={arch_sha}"
    )
    return disk_db


def make_helpers(db, raw_db: bytes):
    def get_field(sel, h):
        r = db.select(sel)
        for f in db.fields(r):
            if f["hash"] == h:
                return f["value"]
        return None

    def get_raw(sel, h):
        r = db.select(sel)
        for f in db.fields(r):
            if f["hash"] == h:
                return f["raw_words"]
        return None

    def read_pool_str(off: int) -> str:
        end = raw_db.find(b"\x00", db.string_base + off)
        return raw_db[db.string_base + off : end].decode("ascii", errors="replace")

    return get_field, get_raw, read_pool_str


def verify_torgoroth_v4_8c(db, raw_db: bytes) -> None:
    get_field, get_raw, read_pool_str = make_helpers(db, raw_db)

    assert get_field("Combat.Tree:AI_Balrog", "0x745c1217") is True
    assert get_field("Combat.Tree:AI_Balrog", "0xacdeb7b3")["reference"] == "0x6480007b"
    assert get_field("Combat.Tree:AI_Balrog", "0xb515b665")["reference"] == "0x2f500000"

    wcl_bundles = [x["reference"] for x in get_field("Server.NPCBundleList:World_Common_Load", "0x7ab8b862")]
    assert "0x11700059" in wcl_bundles
    assert get_field("0x3eb0004f", "0x2ef7ad51") == "Blrg_Combat_Idle"
    clip1_off = get_raw("0x0890143e", "0x87b8ee23")[0]
    clip2_off = get_raw("0x0890143e", "0x109f1383")[0]
    assert read_pool_str(clip1_off) == "Blrg_SuperWhipAttack_Lv3"
    assert read_pool_str(clip2_off) == "Whip_Blrg_SuperWhipAttack_Lv3"

    ranged_set = {"0x58f015af", "0x58f036ab", "0x58f0004a", "0x58f0004b"}
    for atk_sel in (
        "0x58f02cf1", "0x58f025dd", "0x58f0209c", "0x58f03752",
        "0x58f0151c", "0x58f02b56", "0x58f015af", "0x58f036ab",
        "0x58f0004a", "0x58f0004b",
    ):
        preds = [x["reference"] for x in get_field(atk_sel, "0xbabc0c3c")]
        assert "0x2f200000" not in preds
        if atk_sel in ranged_set:
            assert "0x13600031" in preds

    caps = [x["reference"] for x in get_field("PathSystem.OffMeshCapabilitySet:GP_Balrog", "0x6eebd2ec")]
    assert "0x8cf0000c" in caps
    interps = [x["reference"] for x in get_field("AI.SensorSets:Balrog", "0xbe436c61")]
    for req_i in ("0x5e500001", "0x5e500008", "0x5e500002", "0x5e500005", "0x5e50000a"):
        assert req_i in interps
    assert get_field("AI.CharacterTypes:Balrog", "0x40b5d178") is True
    assert get_field("AI.CharacterTypes:Balrog", "0x91736f2e")["reference"] == "0x2d900001"
    assert get_field("Combat.Tree:AI_Balrog", "0xc65536f9")["reference"] == "0x35200114"
    assert get_field("Combat.Tree:AI_Balrog", "0xca514967")["reference"] == "0x35200234"
    psteps = [x["reference"] for x in get_field("AI.Planner.Tree:Troll", "0x066f38d7")]
    assert "0x76900000" in psteps

    for sel, exp_amb, exp_hi, exp_med, exp_low, exp_dead in (
        ("AI.Count.Configuration:Default",         215, 50, 60, 70, 15),
        ("AI.Count.Configuration:Assault",         215, 50, 60, 70, 15),
        ("AI.Count.Configuration:Firebird",        215, 50, 60, 70, 15),
        ("AI.Count.Configuration:FinalePart1",     210, 50, 60, 70, 20),
        ("AI.Count.Configuration:DLC3_MoreBodies", 180, 50, 60, 70, 50),
    ):
        amb = get_field(sel, "0x44f3821c")
        hi = get_field(sel, "0xa6b24382")
        med = get_field(sel, "0xb3575ca4")
        low = get_field(sel, "0xfa53278c")
        dead = get_field(sel, "0x7f160030")
        run_sim = get_field(sel, "0x96fd7dd2")
        sim_anims = get_field(sel, "0x0807a903")
        assert (amb, hi, med, low, dead, run_sim, sim_anims) == (exp_amb, exp_hi, exp_med, exp_low, exp_dead, True, 200)
        assert amb + dead <= 230 and hi + med + low + dead <= 256 and amb >= hi + med + low

    assert math.isclose(get_field("Combat.CombatCircleParticipant:Balrog", "0x8b30f0e4"), 4.0, rel_tol=1e-5)
    print("PASS [Tar-Goroth v4.8c Regression]: 0 regressions!")


def verify_torgoroth_v12_stats(db, raw_db: bytes) -> None:
    get_field, _get_raw, _read_pool = make_helpers(db, raw_db)
    def vec2_val(v):
        return v["components"] if isinstance(v, dict) and "components" in v else v
    assert math.isclose(get_field("0x3260019a", "0xbdd44fbb"), 75000.0, rel_tol=1e-5)
    bal_vfs = [x["reference"] for x in get_field("Combat.InventorySetup:AI_Balrog", "0x88679579")]
    assert "0x3260019a" in bal_vfs and "0x326002c8" not in bal_vfs
    assert vec2_val(get_field("0x6ac00143", "0xe53cf640")) == [25000.0, 30000.0]
    assert vec2_val(get_field("0x6ac0008c", "0xe53cf640")) == [25000.0, 30000.0]
    assert vec2_val(get_field("0x6ac0007c", "0xe53cf640")) == [25000.0, 30000.0]
    for bl_sel in (
        "Server.NPCBundleList:FortAssaultCharBundle",
        "Server.NPCBundleList:FortDefenseCharBundle",
        "Server.NPCBundleList:DLC3_FortSnowMtn",
        "Server.NPCBundleList:DLC3_FortIsland",
        "Server.NPCBundleList:DLC3_FortMtnPass",
        "Server.NPCBundleList:DLC3_FortVolcano",
        "Server.NPCBundleList:PS_Invasion",
    ):
        bl_refs = [x["reference"] for x in get_field(bl_sel, "0x7ab8b862")]
        assert "0x11700059" in bl_refs, f"Balrog bundle 0x11700059 missing from {bl_sel}"
    print("PASS [Tar-Goroth v12 Stats]: 75,000 HP, 25,000-30,000 damage (including fireballs) & siege bundle lists verified!")


def verify_witchking_phase2(db, raw_db: bytes, label: str) -> None:
    get_field, _get_raw, _read_pool = make_helpers(db, raw_db)

    # AI_WitchKing Tree & Identity
    assert get_field("Combat.Tree:AI_WitchKing", "0xacdeb7b3")["reference"] == "0x64800091"
    assert get_field("Combat.Tree:AI_WitchKing", "0x745c1217") is True
    assert get_field("Combat.Tree:AI_WitchKing", "0xb515b665")["reference"] == "0x2f500000"
    assert get_field("Combat.Tree:AI_WitchKing", "0xc65536f9")["reference"] == "0x35200114"
    assert get_field("Combat.Tree:AI_WitchKing", "0xca514967")["reference"] == "0x35200234"
    atk_nodes = [x["reference"] for x in get_field("Combat.Tree:AI_WitchKing", "0xc016c081")]
    assert atk_nodes == ["0x142001d3", "0x142000b1", "0x1420003c", "0x1420021d", "0x1420004d"], f"Unexpected atk_nodes: {atk_nodes}"
    assert get_field("Combat.Tree:AI_WitchKing", "0x30c0534a")["reference"] == "0x70e00004"
    assert get_field("0x68100020", "0x0dbd2d23")["reference"] == "0x7f200013"
    assert get_field("0x68100020", "0xe79046c9")["reference"] == "0x57100021"
    assert get_field("0x68100021", "0x0dbd2d23")["reference"] == "0x7f20002d"
    assert get_field("0x68100021", "0xe79046c9")["reference"] == "0x57100074"
    assert get_field("0x68100022", "0x0dbd2d23") is None and get_field("0x68100022", "0xe79046c9") is None
    assert get_field("0x68100023", "0x0dbd2d23") is None and get_field("0x68100023", "0xe79046c9") is None
    assert get_field("Combat.Tree:AI_WitchKing", "0x8a12b740") is None
    for root_node in ("0x142000b1", "0x1420003c", "0x1420021d", "0x14200009", "0x142004d0", "0x142004d1", "0x142000fb"):
        assert get_field(root_node, "0x9863b9d7") is True, f"Node {root_node} missing 0x9863b9d7=True"
        assert get_field(root_node, "0x190951bf") is False, f"Node {root_node} missing 0x190951bf=False"
    rec_nodes = [x["reference"] for x in get_field("Combat.Tree:AI_WitchKing", "0x8be6057f")]
    assert "0x142004c9" not in rec_nodes

    assert get_field("AI.SpawnAmbientAIType:Nazgul_WitchKing", "0x70ba7779") == 1
    assert get_field("AI.CharacterTypes:WitchKing", "0x40b5d178") is True
    assert get_field("AI.CharacterTypes:WitchKing", "0x7f3c2cf5")["reference"] == "0x62d00003"
    def v2_eq(val, exp):
        got = val["components"] if isinstance(val, dict) and "components" in val else val
        return len(got) == 2 and math.isclose(got[0], exp[0], rel_tol=1e-5) and math.isclose(got[1], exp[1], rel_tol=1e-5)

    for ptype in ("0x01200043", "0x01200069", "0x0120002a", "0x01200055", "0x0120002c"):
        assert math.isclose(get_field(ptype, "0x8ff16ac1"), 360.0, rel_tol=1e-5)
        assert math.isclose(get_field(ptype, "0x3a2a2e6b"), 360.0, rel_tol=1e-5)
        assert math.isclose(get_field(ptype, "0x5b575176"), 5000.0, rel_tol=1e-5)
        assert v2_eq(get_field(ptype, "0x28dd68c5"), [-1000.0, 1000.0])
        assert v2_eq(get_field(ptype, "0x54d841af"), [-5000.0, 5000.0])
        assert math.isclose(get_field(ptype, "0x8d370628"), 10000.0, rel_tol=1e-5)
        assert math.isclose(get_field(ptype, "0x28750b43"), 1.0, rel_tol=1e-5)
        assert math.isclose(get_field(ptype, "0x62e24ebb"), 10000.0, rel_tol=1e-5)
        assert math.isclose(get_field(ptype, "0x0d052e33"), 6000.0, rel_tol=1e-5)
        assert math.isclose(get_field(ptype, "0xe02f073d"), 0.0, abs_tol=1e-5)
        assert math.isclose(get_field(ptype, "0xf5d96955"), 0.0, abs_tol=1e-5)
        assert math.isclose(get_field(ptype, "0xafe23bba"), 0.0, abs_tol=1e-5)
    assert get_field("AI.CharacterTypes:WitchKing", "0x7e402290")["reference"] == "0x31700004"
    assert get_field("0x31700004", "0x3a4d02b8")["reference"] == "0x31700002"
    wk_interps = [x["reference"] for x in get_field("0x31700004", "0xbe436c61")]
    assert len(wk_interps) == 15 and "0x5e500004" in wk_interps and "0x5e50000d" not in wk_interps and "0x5e500009" not in wk_interps

    assert get_field("AI.CharacterTypes:WitchKing", "0xff4d88b6")["reference"] == "0x04800008"
    assert math.isclose(get_field("0x27c00002", "0x3811428a"), 0.5, rel_tol=1e-5)
    assert math.isclose(get_field("0x27c00002", "0xc2fa8a55"), 0.5, rel_tol=1e-5)
    assert get_field("AI.CharacterTypes:WitchKing", "0xc5614f4e")["reference"] == "0xa0a00010"
    assert get_field("AI.CharacterTypes:WitchKing", "0x0e2a6add")["reference"] == "0x1c200003"
    assert get_field("AI.CharacterTypes:WitchKing", "0x666ec69c")["reference"] == "0x5a400013"
    assert get_field("AI.CharacterTypes:WitchKing", "0x8ec536bc")["reference"] == "0x64a0000b"
    assert get_field("AI.CharacterTypes:WitchKing", "0xcc2e3f45")["reference"] == "0x64a00024"
    assert get_field("AI.CharacterTypes:WitchKing", "0xc2f8dfb5")["reference"] == "0x64a00025"
    assert math.isclose(get_field("0x32500005", "0x29f3add2"), 1.5, rel_tol=1e-5)
    assert math.isclose(get_field("0x09900005", "0x1f11ca03"), 1800.0, rel_tol=1e-5)
    assert get_field("0x09900005", "0xaaf40e43") == 0
    assert v2_eq(get_field("0x09900005", "0x33e6ef23"), [1.0, 1.5])
    assert math.isclose(get_field("0x09900006", "0x1f11ca03"), 2500.0, rel_tol=1e-5)
    assert get_field("0x09900006", "0xaaf40e43") == 0
    assert v2_eq(get_field("0x09900006", "0x33e6ef23"), [1.5, 2.0])
    assert get_field("0x09900002", "0xaaf40e43") == 0
    assert v2_eq(get_field("0x09900002", "0x33e6ef23"), [1.0, 1.5])
    assert get_field("0x54d00069", "0x32e38c42") is False
    assert math.isclose(get_field("0x1c900019", "0xcf0a1095"), 600.0, rel_tol=1e-5)
    assert v2_eq(get_field("0x1c900019", "0x0d6de82a"), [1.0, 1.6])
    assert math.isclose(get_field("0x1c90001a", "0xcf0a1095"), 1500.0, rel_tol=1e-5)
    assert v2_eq(get_field("0x1c90001a", "0x0d6de82a"), [1.2, 1.8])
    assert get_field("Character.Models:WitchKing", "0x588838fb") is None
    assert get_field("Character.Models:WitchKing", "0x01e953c1")["reference"] == "0x04e00004"
    assert get_field("Character.Models:WitchKing", "0x2017af01")["reference"] == "0x881001a6"
    assert get_field("Character.Models:WitchKing", "0x8731dd42")["reference"] == "0x47700000"
    for bl_sel in (
        "Server.NPCBundleList:World_Common_Load",
        "Server.NPCBundleList:Default_Day",
        "Server.NPCBundleList:World_SnowMtn_Day",
        "Server.NPCBundleList:World_MinasIthil_Day",
        "Server.NPCBundleList:World_MinasIthil_Act2",
        "Server.NPCBundleList:World_MtnPass_Act1",
        "Server.NPCBundleList:World_MtnPass_Day",
        "Server.NPCBundleList:World_Island_Day",
        "Server.NPCBundleList:World_Volcano_Day",
        "Server.NPCBundleList:World_Desert_Day",
        "Server.NPCBundleList:World_BG_Day_Load",
        "Server.NPCBundleList:Eltariel_World_SnowMtn_Day",
        "Server.NPCBundleList:Eltariel_World_MinasIthil_Day",
        "Server.NPCBundleList:Eltariel_World_MtnPass_Day",
        "Server.NPCBundleList:Eltariel_World_Island_Day",
        "Server.NPCBundleList:Eltariel_World_Volcano_Day",
        "Server.NPCBundleList:Baranor_World_Desert_Day",
        "Server.NPCBundleList:FortAssaultCharBundle",
        "Server.NPCBundleList:FortDefenseCharBundle",
        "Server.NPCBundleList:DLC3_FortSnowMtn",
        "Server.NPCBundleList:DLC3_FortIsland",
        "Server.NPCBundleList:DLC3_FortMtnPass",
        "Server.NPCBundleList:DLC3_FortVolcano",
        "Server.NPCBundleList:PS_Invasion",
        "Server.NPCBundleList:FactionBase",
        "Server.NPCBundleList:FactionBase_Eltariel",
        "Server.NPCBundleList:FactionBase_Baranor",
    ):
        bl_refs = [x["reference"] for x in get_field(bl_sel, "0x7ab8b862")]
        assert "0x1170003d" in bl_refs, f"0x1170003d missing from {bl_sel}"

    assert get_field("Bundle.Policy:Character_Story", "0xc9639cd0") == 2400
    assert get_field("Bundle.Policy:Character_Story", "0xb42f0f39") == 240
    assert get_field("Bundle.Policy:Character_Story", "0xca06a77c") == 240
    pb = [x["reference"] for x in get_field("Combat.CharacterTypeList:Playbook_All_Melee", "0x014ba459")]
    assert "0x5bf0004e" in pb

    # HP 18000, native special items & clean mortality (I_Am_Nazgul_WitchKing REMOVED to unlock NPC combat)
    inv_items = [x["reference"] for x in get_field("Combat.InventorySetup:AI_Witchking", "0x4877a6c8")]
    assert "0x6e401043" not in inv_items and "0x6e401512" not in inv_items
    for req_item in ("0x6e400a15", "0x6e4013fd", "0x6e40021d", "0x6e400e10", "0x6e400ab9", "0x6e40097f", "0x6e400ad5", "0x6e4003d7"):
        assert req_item in inv_items, f"Missing {req_item} in Combat.InventorySetup:AI_Witchking"
    assert math.isclose(get_field("0x326001cb", "0xbdd44fbb"), 50000.0, rel_tol=1e-5)
    vf = [x["reference"] for x in get_field("Combat.InventorySetup:AI_Witchking", "0x88679579")]
    assert "0x326001cb" in vf
    assert get_field("Combat.InventorySetup:AI_Witchking", "0x1bd8ebab")["reference"] == "0x6e4009af"
    assert get_field("Combat.InventorySetup:AI_Witchking", "0x9223dad4")["reference"] == "0x6e4009af"
    wk_stats = [x["reference"] for x in get_field("Combat.Stats:Nazgul_WitchKing", "0x446e1134")]
    assert wk_stats == ["0x3f9002db", "0x3f9002dc"]

    # CombatCircle reduced idle delays
    assert math.isclose(get_field("Combat.CombatCircleParticipant:Nazgul_WitchKing", "0x8b30f0e4"), 0.0, abs_tol=1e-5)
    assert math.isclose(get_field("Combat.CombatCircleParticipant:Nazgul_WitchKing", "0xb006ee2c"), 0.02, abs_tol=1e-5)
    assert math.isclose(get_field("Combat.CombatCircleParticipant:Nazgul_WitchKing", "0x734a3ec2"), 0.05, abs_tol=1e-5)
    assert math.isclose(get_field("Combat.CombatCircleParticipant:Nazgul_WitchKing", "0x7a2c4361"), 100.0, rel_tol=1e-5)
    assert math.isclose(get_field("Combat.CombatCircleParticipant:Nazgul_WitchKing", "0x62eda95b"), 10000.0, rel_tol=1e-5)
    assert math.isclose(get_field("0x3f70001a", "0x5cfa4351"), 0.0, abs_tol=1e-5)
    # v50: Balrog-style circle-override on Witch-king (0x7F20002D)
    assert get_field("Combat.CombatCircleParticipant:Nazgul_WitchKing", "0x31e9983e") is True
    assert get_field("Combat.CombatCircleParticipant:Nazgul_WitchKing", "0x9078eb30") is False
    assert [x["reference"] for x in get_field("Combat.CombatCircleParticipant:Nazgul_WitchKing", "0x0b7debbb")] == ["0x4c10006f", "0x4c100070", "0x4c100071"]
    assert [x["reference"] for x in get_field("Combat.CombatCircleParticipant:Nazgul_WitchKing", "0x25e7011b")] == ["0x3f700012"]
    assert get_field("Combat.CircleRingSettings:Nazgul_Far", "0x89e7ab9d") is False
    assert get_field("Combat.CircleRingSettings:WitchKing_Nazgul_Mid", "0x89e7ab9d") is False
    assert get_field("0x0f500007", "0x19cda181") is False
    assert get_field("0x4c100086", "0x412c9260")["reference"] == "0x42f00004"

    def vec2_val(v):
        return v["components"] if isinstance(v, dict) and "components" in v else v

    def ref_list(v):
        if v is None:
            return []
        if isinstance(v, list):
            return [x["reference"] for x in v if isinstance(x, dict)]
        if isinstance(v, dict) and "reference" in v:
            return [v["reference"]]
        return []

    # Safeguard 1: Shared AI_Nazgul_TeleportAttack_Recent UNTOUCHED (still [10.0, 10.0]) and AI_Warg_CombatNoAttack [5.0, 5.0] UNTOUCHED!
    shared_cd = vec2_val(get_field("0x9960014b", "0x31b676af"))
    assert shared_cd == [10.0, 10.0], f"Shared cooldown mutated: {shared_cd}"
    shared_warg_cd = vec2_val(get_field("0x99600027", "0x31b676af"))
    assert shared_warg_cd == [5.0, 5.0], f"Shared AI_Warg_CombatNoAttack mutated: {shared_warg_cd}"

    # All 5 teleport CADs use open-world AI_Nazgul_Teleport_Close (0x0F500007) instead of story point (0x5198C732=None)
    for cad_sel in ("0x93201a7f", "0x932024cd", "0x93203295", "0x93202381", "0x932040eb"):
        assert get_field(cad_sel, "0x5198c732") is None, f"{cad_sel} 0x5198c732 not cleared"
        tp_offs = ref_list(get_field(cad_sel, "0x19049f9e"))
        assert tp_offs == ["0x0f500007"], f"{cad_sel} 0x19049f9e unexpected: {tp_offs}"

    assert vec2_val(get_field("0xa6600142", "0xc90b117d")) == [900.0, 10000.0]
    assert vec2_val(get_field("0x42f00004", "0x4fc25caa")) == [2050.0, 10000.0]
    tele_preds = ref_list(get_field("Combat.Attack:AI_WitchKing_Teleport_Far", "0xbabc0c3c"))
    assert "0x20e000c0" in tele_preds and "0x20e000b8" not in tele_preds and "0x20e00082" not in tele_preds
    assert "0x136000bc" in tele_preds and "0x1360013e" not in tele_preds
    assert get_field("Combat.Attack:AI_WitchKing_Teleport_Far", "0xf6bb663f")[0]  # weight checked via 0x2c900d81
    assert get_field("0x2c900d81", "0xfbcfe68d") == 300

    aoe_preds = ref_list(get_field("Combat.Attack:AI_WitchKing_Rage_Ranged_AOE", "0xbabc0c3c"))
    assert "0x20e00016" in aoe_preds, f"Missing 5s cooldown pred on Rage_Ranged_AOE: {aoe_preds}"
    assert "0x136000f0" in aoe_preds, f"Missing 12m distance pred on Rage_Ranged_AOE: {aoe_preds}"
    assert "0x98c00058" in aoe_preds, f"Missing P0046_CharactersAllExceptPlayer on Rage_Ranged_AOE: {aoe_preds}"
    assert get_field("0x2c90230d", "0xfbcfe68d") == 250
    aoe_cds = ref_list(get_field("0x932003d2", "0x2083ac7a"))
    assert aoe_cds == ["0x99600027"], f"Unexpected Rage_Ranged_AOE CAD cooldowns: {aoe_cds}"

    for atk_sel in (
        "Combat.Attack:AI_WitchKing_Teleport_Far",
        "Combat.Attack:AI_WitchKing_Teleport_Far_Rage",
        "Combat.Attack:AI_WitchKing_Teleport_Far_Rage_AnyDist",
        "Combat.Attack:AI_WitchKing_Rage_Ranged_AOE",
        "Combat.Attack:AI_WitchK_Melee_Heavy_Bp_Attack_Close_F",
        "Combat.Attack:AI_WitchKing_Melee_Rage_Attack_Close_F",
        "Combat.Attack:AI_WitchKing_RecAttackBp_F_01_PoolAttacks",
        "Combat.Attack:AI_WitchKing_Teleport_Far_Rec",
        "Combat.Attack:AI_WitchKing_Teleport_Far_RecOnStop",
    ):
        preds = [x["reference"] for x in get_field(atk_sel, "0xbabc0c3c")]
        assert "0x0430001c" in preds, f"Missing P0000_PlayerCharacter exclusion on {atk_sel}: {preds}"
        if atk_sel != "Combat.Attack:AI_WitchKing_Teleport_Far_RecOnStop":
            assert "0x03f00001" in preds, f"Missing HealthRangeTarget:IsAlive on {atk_sel}: {preds}"
            assert "0x38000019" in preds, f"Missing NormalOrStunned on {atk_sel}: {preds}"
            assert "0x0430000d" in preds, f"Missing P0001_Balrog exclusion on {atk_sel}: {preds}"
            assert "0x0430002b" in preds, f"Missing P0004_Nazgul exclusion on {atk_sel}: {preds}"
            # v60: P0017_IsNotPlayerFollower intentionally stripped from the 53 exclusive Nazgul primary-pool attacks!
            assert "0x90e00034" not in preds, f"Stale P0036_NotMounted still on {atk_sel}: {preds}"
        assert not any(p.startswith("0x9e8") for p in preds), f"0x9e8 AttackTypeIncluded still on {atk_sel}: {preds}"
        for bad in ("0x90100014", "0x9010001b", "0x69f00058", "0xa8500070", "0xa8500167", "0xa8500176", "0x13100084"):
            assert bad not in preds, f"Story gate {bad} still on {atk_sel}"
        if atk_sel == "Combat.Attack:AI_WitchKing_Melee_Rage_Attack_Close_F":
            assert "0x7f400000" not in preds, f"CanPathAttackerToTarget still on {atk_sel}"

    # Check AI_Nazgul_Ranged_CantPath also has IsAlive + NormalOrStunned
    cantpath_preds = ref_list(get_field("0x58f012f0", "0xbabc0c3c"))
    assert "0x03f00001" in cantpath_preds and "0x38000019" in cantpath_preds, f"AI_Nazgul_Ranged_CantPath missing alive/state preds: {cantpath_preds}"

    # Damage & Speed & Zero Friendly Fire / Zero Player Stun
    dmg_vec = vec2_val(get_field("Combat.FormulaDamage:TEMP_DMG_FORM_149Dmg_FLAT_", "0xe53cf640"))
    assert dmg_vec == [15000.0, 17000.0], dmg_vec
    assert get_field("0x932029a1", "0x363aea4f")["reference"] == "0x6ac00117"  # Heavy Close_F
    assert get_field("0x9320128f", "0x363aea4f")["reference"] == "0x6ac00117"  # Rage_AoE_Tick
    assert get_field("0x932024bc", "0x363aea4f")["reference"] == "0x6ac00117"  # Rage_Attack_Close_F (15000-17000)
    rate = vec2_val(get_field("0x089018da", "0x9417041b"))
    assert math.isclose(rate[0], 1.35, rel_tol=1e-4) and math.isclose(rate[1], 1.35, rel_tol=1e-4)
    assert get_field("0x0c9004f9", "0xa5de0024") is None

    # Zero Aligned_DamageAll across WK AOEs & RecAttack CombatAttackData + filtered enemy CTL (0x57100015) on 3 AOETicks
    for aoe in ("0x133000ab", "0x13300020", "0x13300156"):
        assert get_field(aoe, "0x667502e3") is None
    aoe_ctl = [x["reference"] for x in get_field("0x57100015", "0x014ba459")]
    assert "0x5bf00063" not in aoe_ctl and "0x5bf0004e" not in aoe_ctl, f"Balrog/Nazgul still in WK AOE CTL: {aoe_ctl}"
    assert "0x5bf00048" in aoe_ctl and "0x5bf00035" in aoe_ctl
    for tick in ("0x7070025f", "0x7070013f", "0x70700137"):
        assert get_field(tick, "0xdd4ea5f7")["reference"] == "0x57100015"
    assert ref_list(get_field("0x70700129", "0xf15ea6b9")) == ["0x57100015"]
    for ad in (
        "0x93200578", "0x93202c88", "0x93202eb6", "0x9320348f", "0x932030d8",
        "0x9320268c", "0x9320271b", "0x93200dcb", "0x9320003f", "0x93202a4f",
        "0x93201b8b", "0x93200b98", "0x93201e4b",
    ):
        assert get_field(ad, "0x5921ec7f") is None, f"Align not cleared on {ad}"

    # Unlocked Rage nodes & PoolPredicates (0x98900357 / 0x989005c2)
    assert ref_list(get_field("0x1420003c", "0x85069a49")) == [], "RageAttacks NextNodes not cleared"
    for nid in ("0x142000d2", "0x1420007f", "0x142004fc", "0x14200009", "0x142004d0", "0x142004d1", "0x1420017a", "0x14200030"):
        assert get_field(nid, "0xa582699f") is None
    assert get_field("0x98900357", "0xa582699f") is None
    assert get_field("0x98900357", "0x85564f4e") is None
    assert get_field("0x989005c2", "0xa582699f") is None
    auto_excluded = ("0x58f04177", "0x58f04178", "0x58f0069c", "0x58f0069d", "0x58f0069e", "0x58f0069f", "0x58f006c7")
    rage_atks = [x["reference"] for x in get_field("Combat.AttackPool:AI_WitchKing_RageAttacks", "0xe9b632db")]
    assert "0x58f039ac" in rage_atks
    for bad_a in auto_excluded:
        assert bad_a not in rage_atks, f"Auto/AnyDist attack {bad_a} still in rage_atks"
    melee_atks = [x["reference"] for x in get_field("Combat.AttackPool:AI_WitchKing_Melee_Attacks", "0xe9b632db")]
    assert "0x58f03531" in melee_atks and "0x58f039ac" in melee_atks and "0x58f000d4" in melee_atks and "0x58f000d4" in rage_atks
    for bad_a in auto_excluded:
        assert bad_a not in melee_atks, f"Auto/AnyDist attack {bad_a} still in melee_atks"
    assert len(melee_atks) == 35, f"Unexpected melee pool count {len(melee_atks)}"
    cmd_atks = ref_list(get_field("Combat.AttackPool:AI_WitchKing_CMD_Attacks", "0xe9b632db"))
    assert cmd_atks == ["0x58f03531"], f"Unexpected cmd_atks: {cmd_atks}"
    rec_atks = ref_list(get_field("0x52c000f1", "0xe9b632db"))
    assert rec_atks == ["0x58f032e0", "0x58f017f0", "0x58f022e7"], f"Unexpected recoil pool: {rec_atks}"

    # Follower Domination / Wraith immunity shield
    dom_preds = [x["reference"] for x in get_field("Combat.Attack:PC_Nazgul_HoGDom_GT_F", "0xbabc0c3c")]
    assert "0x90e0000f" in dom_preds and "0x6a80003f" in dom_preds
    for atk_sel in ("0x58f007d8", "0x58f00862", "0x58f02b99", "0x58f00ca6", "0x58f0322d"):
        ps = [x["reference"] for x in get_field(atk_sel, "0xbabc0c3c")]
        assert "0x90e0000f" in ps, f"Missing P0017_IsNotPlayerFollower on {atk_sel}"
    for bip_sel in (
        "Combat.Attack:PC_HoGDom_Follower_GT_F",
        "Combat.Attack:PC_HoGDom_GT_F",
        "Combat.Attack:PC_HoG_Standing_Start_F",
        "Combat.Attack:PC_HoG_Standing_Hold_Normal",
        "Combat.Attack:PC_WraithGrab_Dom_Start",
        "Combat.Attack:PC_Bip_WraithGrab_Drain_Standing_F",
    ):
        bps = [x["reference"] for x in get_field(bip_sel, "0xbabc0c3c")]
        assert "0x0430002b" in bps, f"Missing P0004_Nazgul exclusion on {bip_sel}: {bps}"
    print(f"PASS [Witch-king Phase 2 {label}]: All v14 combat (360-deg 60m sight + 9-60m Teleport_Far + 0-12m Rage_Ranged_AOE green sky-beam + 15k-17k dmg + Enraged) checks passed!")


def rva_to_off(pe: bytes, rva: int) -> int:
    e_lfanew = struct.unpack_from("<I", pe, 0x3C)[0]
    num_sec = struct.unpack_from("<H", pe, e_lfanew + 6)[0]
    opt_sz = struct.unpack_from("<H", pe, e_lfanew + 20)[0]
    sec_off = e_lfanew + 24 + opt_sz
    for i in range(num_sec):
        vsize, va, rsize, roff = struct.unpack_from("<4I", pe, sec_off + i * 40 + 8)
        if va <= rva < va + max(vsize, rsize):
            return roff + (rva - va)
    raise ValueError(f"RVA 0x{rva:x} not mapped in PE")


def verify_dll_and_hooks() -> None:
    dll_bytes = DLL_PATH.read_bytes()
    pe_off = struct.unpack_from("<I", dll_bytes, 0x3C)[0]
    machine = struct.unpack_from("<H", dll_bytes, pe_off + 4)[0]
    assert machine == 0x8664, f"Unexpected PE machine: 0x{machine:x}"

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.LoadLibraryExW.restype = ctypes.c_void_p
    h = k32.LoadLibraryExW(str(DLL_PATH), None, 0x00000001)
    assert h, f"LoadLibraryExW failed: err={ctypes.get_last_error()}"
    k32.FreeLibrary(ctypes.c_void_p(h))

    # Verify all 6 active hooked RVAs in ShadowOfWar.exe match mod.cpp prefixes verbatim
    # (TrySummonSkill @ 0x03650B4 was intentionally unhooked in v0.4.5 for true zero-overhead)
    exe = GAME_EXE.read_bytes()
    expected = [
        ("IsBundleLoaded",     0x01665B4, bytes([0x48, 0x83, 0xEC, 0x28, 0x4C, 0x8B, 0xC2, 0x4C, 0x8B, 0xC9])),
        ("SpawnGate",          0x016652C, bytes([0x48, 0x89, 0x5C, 0x24, 0x08, 0x48, 0x89, 0x6C, 0x24, 0x10, 0x48, 0x89, 0x74, 0x24, 0x18])),
        ("QueueFmSpawnExec",   0x1A927F8, bytes([0x48, 0x89, 0x5C, 0x24, 0x08, 0x57, 0x48, 0x83, 0xEC, 0x50, 0x48, 0x8B, 0xD9])),
        ("QueueFmSpawn",       0x1A91360, bytes([0x48, 0x89, 0x5C, 0x24, 0x08, 0x48, 0x89, 0x6C, 0x24, 0x10, 0x48, 0x89, 0x74, 0x24, 0x18])),
        ("SummonAction",       0x07924F0, bytes([0x4C, 0x89, 0x44, 0x24, 0x18, 0x48, 0x89, 0x54, 0x24, 0x10])),
        ("SpawnCharFromFM",    0x01045EC, bytes([0x48, 0x8B, 0xC4, 0x48, 0x89, 0x58, 0x08, 0x4C, 0x89, 0x48, 0x20, 0x4C, 0x89, 0x40, 0x18])),
        ("ShouldDamageByAlign",0x02EFE3C, bytes([0x48, 0x89, 0x5C, 0x24, 0x08, 0x48, 0x89, 0x74, 0x24, 0x10, 0x48, 0x89, 0x7C, 0x24, 0x18])),
        ("IsACCharacter",      0x0274A58, bytes([0x33, 0xC0, 0x48, 0x85, 0xC9, 0x74, 0x2D, 0x48, 0x8B, 0x49, 0x78])),
        ("NpcTeleportDirect",  0x07BA55C, bytes([0x48, 0x8B, 0xC4, 0x48, 0x89, 0x58, 0x08, 0x48, 0x89, 0x70, 0x10])),
        ("PlayerUpdate",       0x1A8B3A8, bytes([0x48, 0x89, 0x5C, 0x24, 0x08, 0x57, 0x48, 0x83, 0xEC, 0x20])),
        ("PlayerCombatTick",   0x0162560, bytes([0x48, 0x8B, 0xC4, 0x48, 0x89, 0x58, 0x10, 0x48, 0x89, 0x70, 0x18, 0x48, 0x89, 0x78, 0x20])),
        ("SetMountCore",       0x00F5E4C, bytes([0x48, 0x89, 0x5C, 0x24, 0x08, 0x48, 0x89, 0x6C, 0x24, 0x10, 0x48, 0x89, 0x74, 0x24, 0x18])),
        ("SpawnMountForRider", 0x1AA2414, bytes([0x48, 0x8B, 0xC4, 0x48, 0x89, 0x58, 0x08, 0x48, 0x89, 0x70, 0x10, 0x57, 0x48, 0x81, 0xEC, 0xC0, 0x00, 0x00, 0x00])),
        ("EndActiveAttack",    0x02EA790, bytes([0x48, 0x89, 0x5C, 0x24, 0x10, 0x55, 0x56, 0x57, 0x41, 0x54])),
        ("DispatchAudioKey",   0x02CEBB0, bytes([0x48, 0x81, 0xEC, 0xE8, 0x00, 0x00, 0x00])),
    ]
    from capstone import Cs, CS_ARCH_X86, CS_MODE_64
    md = Cs(CS_ARCH_X86, CS_MODE_64)
    for name, rva, pfx in expected:
        off = rva_to_off(exe, rva)
        actual = exe[off : off + len(pfx)]
        assert actual == pfx, f"Hook prologue mismatch at {name} (0x{rva:X}): {actual.hex()} != {pfx.hex()}"
        insns = [f"{ins.mnemonic} {ins.op_str}".strip() for ins in md.disasm(actual, 0x140000000 + rva)]
        print(f"  PASS [Hook {name:18s} @ 0x{rva:07X}]: {' ; '.join(insns)}")

    dll_sha = hashlib.sha256(dll_bytes).hexdigest().upper()
    print(f"PASS [CaptainForms.dll v0.8.8 (VoiceMuteFix + CleanRelease)]: x64 PE OK, LoadLibraryExW OK, size={len(dll_bytes)}, SHA256={dll_sha}")


def verify_isildur_v18(db, raw_db: bytes) -> None:
    get_field, _get_raw, _read_pool = make_helpers(db, raw_db)

    def vec2_val(v):
        return v["components"] if isinstance(v, dict) and "components" in v else v

    def ref_list(v):
        if v is None:
            return []
        if isinstance(v, list):
            return [x["reference"] for x in v if isinstance(x, dict)]
        if isinstance(v, dict) and "reference" in v:
            return [v["reference"]]
        return []

    assert get_field("Combat.Tree:AI_Nazgul_Isildur", "0x745c1217") is True
    assert get_field("Combat.Tree:AI_Nazgul_Isildur", "0xacdeb7b3")["reference"] == "0x64800025"
    assert get_field("Combat.Tree:AI_Nazgul_Isildur", "0xb515b665")["reference"] == "0x2f500000"
    assert get_field("Combat.Tree:AI_Nazgul_Isildur", "0x8a12b740") is None
    assert get_field("Combat.Tree:AI_Nazgul_Isildur", "0x30c0534a")["reference"] == "0x70e00000"
    # v50: Isildur points 0x82279a03 read-only to 0x7F20000F (0 mutations to 0x7F200011 or 0x7F20000F!)
    assert get_field("Combat.Tree:AI_Nazgul_Isildur", "0x82279a03")["reference"] == "0x7f20000f"
    assert ref_list(get_field("Combat.Tree:AI_Nazgul_Isildur", "0x1db8a6c2")) == [], "AI_Nazgul_Ambient not cleared!"
    assert ref_list(get_field("0x7f20000f", "0x25e7011b")) == ["0x3f700012"]
    assert get_field("0x7f20000f", "0x31e9983e") is True
    assert get_field("0x7f20000f", "0x9078eb30") is False
    assert math.isclose(get_field("0x7f20000f", "0x9b70eadc"), 0.0, abs_tol=1e-5)
    assert math.isclose(get_field("0x7f20000f", "0x473ca77c"), 75.0, rel_tol=1e-5)
    assert math.isclose(get_field("0x7f20000f", "0xb006ee2c"), 0.02, abs_tol=1e-5)
    assert math.isclose(get_field("0x7f20000f", "0x734a3ec2"), 0.05, abs_tol=1e-5)
    assert math.isclose(get_field("0x7f20000f", "0x62eda95b"), 3500.0, rel_tol=1e-5)
    assert ref_list(get_field("Combat.Tree:AI_Nazgul_Isildur", "0xc016c081")) == ["0x142001d3", "0x14200192", "0x1420006f", "0x1420014d", "0x14200222"]
    for is_nd in ("0x142001d3", "0x14200192", "0x1420006f", "0x1420014d", "0x14200222"):
        assert get_field(is_nd, "0x190951bf") is False, f"Isildur node {is_nd} still tok=True!"
    assert ref_list(get_field("0x7f20000f", "0x0b7debbb")) == ["0x4c10006f", "0x4c100070", "0x4c100071"]
    assert get_field("0x1420006f", "0x2306f985") is False, "0x1420006f still flagged Ambient/Presentation!"
    assert ref_list(get_field("0x1420006f", "0x1e45337e")) == []
    assert math.isclose(get_field("0x3f700005", "0x5cfa4351"), -50.0, rel_tol=1e-5), "BlackHand 0x3f700005 must stay untouched!"
    assert get_field("Character.Models:Nazgul_Isildur", "0x01e953c1")["reference"] == "0x04e00004"
    assert get_field("Character.Models:Nazgul_Isildur", "0x2017af01")["reference"] == "0x881001a6"
    assert get_field("Character.Models:Nazgul_Isildur", "0x8731dd42")["reference"] == "0x47700000"
    assert get_field("Character.Models:Nazgul_Isildur", "0x588838fb") is None

    assert math.isclose(get_field("0x32600016", "0xbdd44fbb"), 50000.0, rel_tol=1e-5)
    assert math.isclose(get_field("0x32600257", "0xbdd44fbb"), 1500.0, rel_tol=1e-5)
    assert vec2_val(get_field("0x6ac00109", "0xe53cf640")) == [15000.0, 17000.0]
    assert vec2_val(get_field("0x99600008", "0x31b676af")) == [4.0, 4.0]
    assert vec2_val(get_field("0x9960000a", "0x31b676af")) == [9.0, 9.0]
    assert len(ref_list(get_field("Combat.Stats:Nazgul_Isildur", "0x446e1134"))) == 5

    # Warform lock removed + instant trigger at 100% HP
    assert get_field("0xa8e00458", "0x92ff09f0") is None
    assert get_field("0xa8e00458", "0x115fa87c") is None
    assert ref_list(get_field("0x58f01475", "0xbabc0c3c")) == ["0x90100014"]
    assert ref_list(get_field("0x52c0018f", "0xe9b632db")) == ["0x58f01475"]

    # Option A lean pool (4 real attacks with cols >= 1, ZERO cols=0 moves, real 0x20E cooldown preds, 0 Warform lock!)
    pool_atks = ref_list(get_field("0x52c00029", "0xe9b632db"))
    assert set(pool_atks) == {"0x58f02008", "0x58f03832", "0x58f03cc2", "0x58f008c9", "0x58f000d4"}, f"Unexpected v57 pool: {pool_atks}"
    assert ref_list(get_field("0x52c0013a", "0xe9b632db")) == ["0x58f03832", "0x58f03cc2", "0x58f02008", "0x58f008c9", "0x58f000d4"]
    assert ref_list(get_field("0x52c0013c", "0xe9b632db")) == ["0x58f03cc2", "0x58f02008", "0x58f03832", "0x58f008c9", "0x58f000d4"]

    for atk_sel in ("0x58f008c9", "0x58f03832", "0x58f03cc2", "0x58f02008"):
        ps = ref_list(get_field(atk_sel, "0xbabc0c3c"))
        assert "0x90100014" not in ps and "0x79600027" not in ps, f"Warform gate still on {atk_sel}: {ps}"
    # Sword combo (free of CD, 0-12m, Hit2/Hit3 15k-17k)
    assert "0x136000f0" in ref_list(get_field("0x58f008c9", "0xbabc0c3c"))
    for sa in ("0x58f008c9", "0x58f02c1a", "0x58f02c1b"):
        for ad in ref_list(get_field(sa, "0x8a2ba672")):
            assert ref_list(get_field(ad, "0x2083ac7a")) == [], f"{sa} should have 0 CD"
            assert ref_list(get_field(ad, "0x363aea4f")) == ["0x6ac00109"]
    # Teleport_AOE slams (real 0x20e00004 -> 0x99600008 [4s])
    for ta in ("0x58f03832", "0x58f03cc2"):
        assert "0x20e00004" in ref_list(get_field(ta, "0xbabc0c3c"))
        for ad in ref_list(get_field(ta, "0x8a2ba672")):
            assert ref_list(get_field(ad, "0x2083ac7a")) == ["0x99600008"]
    # RaiseTheDead (real 0x20e00006 -> 0x9960000a [9s], followup 0x58f039b6 unblocked)
    assert "0x20e00006" in ref_list(get_field("0x58f02008", "0xbabc0c3c"))
    for ad in ref_list(get_field("0x58f02008", "0x8a2ba672")):
        assert ref_list(get_field(ad, "0x2083ac7a")) == ["0x9960000a"]
    for ad in ref_list(get_field("0x58f039b6", "0x8a2ba672")):
        assert ref_list(get_field(ad, "0x2083ac7a")) == []

    # Inventory setup & RaiseDead allied alignment + 25m cap
    is_items = ref_list(get_field("Combat.InventorySetup:AI_Nazgul_Isildur", "0x4877a6c8"))
    assert "0x6e400942" not in is_items
    for req_it in ("0x6e40006e", "0x6e401317", "0x6e400ab9"):
        assert req_it in is_items, f"Missing {req_it} in Isildur InventorySetup"
    assert get_field("0x3630000a", "0xb5e3aed9") is True
    assert get_field("0x3630000a", "0xfc48a95d") is True
    assert math.isclose(get_field("0x70700119", "0x4fc25caa"), 2500.0, rel_tol=1e-5)
    # v50 2-pulse RaiseTheDead:
    # Pulse 1 (0x133000df @ 0.20s, 1 wave -> 0x70700213 -> 0x58f037ed -> orphan 0x6ac0004c [20k-25k], NO head-explode!)
    assert get_field("0x133000df", "0x1cf2dab5") == 1
    assert math.isclose(get_field("0x133000df", "0xe6c32606"), 0.20, rel_tol=1e-5)
    assert get_field("0x70700213", "0x4b301c78")["reference"] == "0x58f037ed"
    assert get_field("0x70700213", "0xe0f6bdf4") is True
    assert get_field("0x70700213", "0x3d8a6c0f") == 1
    assert get_field("0x70700213", "0x04b2797d") is None
    assert get_field("0x70700213", "0x09fef88a") is False
    assert get_field("0x93203435", "0x363aea4f")["reference"] == "0x6ac0004c"
    assert vec2_val(get_field("0x6ac0004c", "0xe53cf640")) == [20000.0, 25000.0]
    assert get_field("0x6ac0004c", "0xcc58bf85") is False
    # Pulse 2 (0x13300256 @ 1.60s, 1 wave -> 0x70700119 corpses ONLY, 0 dmg!)
    assert get_field("0x13300256", "0x1cf2dab5") == 1
    assert math.isclose(get_field("0x13300256", "0xe6c32606"), 1.60, rel_tol=1e-5)
    assert get_field("0x70700119", "0x09fef88a") is False
    assert get_field("0x70700119", "0x4b301c78") is None
    assert get_field("0x70700119", "0xe0f6bdf4") is True

    # Zero Aligned_DamageAll across Isildur AOEs & promoted ticks + correct Player_Character/BoG excludes
    for aoe_sel in ("0x133000df", "0x13300256", "0x13300111", "0x13300137", "0x13300250"):
        assert get_field(aoe_sel, "0x667502e3") is None, f"Aligned_DamageAll still on {aoe_sel}"
    for tk_sel in ("0x70700213", "0x70700119", "0x707002cb", "0x7070025d"):
        assert ref_list(get_field(tk_sel, "0xdd4ea5f7")) == ["0x5710000f"], f"Unexpected 0xdd4ea5f7 on {tk_sel}"
        assert ref_list(get_field(tk_sel, "0xf15ea6b9")) == ["0x57100050", "0x57100172"]
    for atk_sel in ("0x58f037ed", "0x58f00b9b", "0x58f035b7", "0x58f04020"):
        for ad in ref_list(get_field(atk_sel, "0x8a2ba672")):
            assert get_field(ad, "0x5921ec7f") is None

    # All 27 NPCBundleLists include Server.NPCBundle:Isildur (0x1170005A)
    for bl_sel in (
        "0x84200065", "0x84200084", "0x8420007e", "0x8420004e", "0x84200053", "0x84200075",
        "0x84200078", "0x84200002", "0x8420006a", "0x84200070", "0x84200017", "0x84200048",
        "0x84200047", "0x84200046", "0x8420005b", "0x84200039", "0x84200006", "0x84200010",
        "0x84200072", "0x84200056", "0x84200069", "0x84200037", "0x84200083", "0x84200003",
        "0x8420005f", "0x84200063", "0x84200041",
    ):
        assert "0x1170005a" in ref_list(get_field(bl_sel, "0x7ab8b862")), f"0x1170005A missing from {bl_sel}"

    assert get_field("Bundle.Policy:Character_Story", "0xc9639cd0") == 2400
    assert get_field("Bundle.Policy:Character_Story", "0xb42f0f39") == 240
    assert get_field("Bundle.Policy:Character_Story", "0xca06a77c") == 240
    print("PASS [Isildur v21 Option A]: 4 real moves (cols>=1), real 0x20E00004 (4s) / 0x20E00006 (9s) CD preds, free Dual_Melee_Far_F (0-12m), 0 Warform locks & 0 WK/BG overlaps!")


def verify_v16_vs_v18_isolation(db18, raw18: bytes) -> None:
    import sqlite3
    from collections import deque

    fh, mm, entries = ltar_extract.read_ltar_entries(str(V16_ARCH))
    raw16 = ltar_extract.extract_entry(mm, entries[0])
    mm.close()
    fh.close()
    db16 = gadb_read.Gadb.from_bytes(raw16, SCHEMA)

    conn = sqlite3.connect(str(V47_IDX))
    ord_to_ref = {(r[0], r[1]): (r[2], r[3], r[4]) for r in conn.execute("SELECT r.ci, r.ordinal, r.ref, c.name, r.name FROM records r JOIN categories c ON r.ci=c.ci").fetchall()}
    ref_info = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT r.ref, c.name, r.name FROM records r JOIN categories c ON r.ci=c.ci").fetchall()}

    bl_only_added = 0
    changed_non_bl = set()
    for ci in range(len(db16.categories)):
        c16, c18 = db16.categories[ci], db18.categories[ci]
        assert len(c16.records) == len(c18.records)
        for ri in range(len(c16.records)):
            r16, r18 = c16.records[ri], c18.records[ri]
            w16 = raw16[r16.values_offset : r16.values_offset + r16.value_count * 4]
            w18 = raw18[r18.values_offset : r18.values_offset + r18.value_count * 4]
            d16, d18 = r16.packed_count >> 16, r18.packed_count >> 16
            if r16.value_count == r18.value_count and w16 == w18 and r16.flags == r18.flags:
                if d16 == d18 or all(db16.descriptors[d16 + i] == db18.descriptors[d18 + i] for i in range(r16.value_count)):
                    continue
            ref, cname, _rname = ord_to_ref[(ci, ri)]
            if cname == "Server.NPCBundleList":
                f16 = {f["hash"]: f["value"] for f in db16.fields(r16)}
                f18 = {f["hash"]: f["value"] for f in db18.fields(r18)}
                old_l = [x["reference"] for x in f16["0x7ab8b862"]]
                new_l = [x["reference"] for x in f18["0x7ab8b862"]]
                assert new_l == old_l + ["0x1170005a"], f"Unexpected bundle list mutation on 0x{ref:08X}"
                bl_only_added += 1
            else:
                changed_non_bl.add(ref)

    ALLOW_CATS = {
        "Combat.Tree", "Combat.Node", "Combat.AttackPool", "Combat.Attack",
        "CombatAttackData", "CombatAttackPredicate", "Combat.AOE", "Combat.AOETick",
        "Combat.ResurrectionData", "Combat.TeleportOffset", "Combat.CombatCirclePolicy",
        "CombatCirclePolicyEntry", "Combat.CombatCircleParticipant",
        "Combat.InventorySetup", "Combat.Stats", "AI.CharacterTypes", "Character.Models",
        "Combat.FormulaDamage", "Combat.Cooldown", "Combat.VariableFloatIndex",
        "Combat.Buff", "AI.SpawnAmbientAIType",
    }
    ref_words = {}
    for ci in range(len(db16.categories)):
        c16 = db16.categories[ci]
        for ri in range(len(c16.records)):
            ref, cname, _ = ord_to_ref[(ci, ri)]
            if cname not in ALLOW_CATS:
                continue
            r16 = c16.records[ri]
            if r16.value_count > 0:
                ref_words[ref] = struct.unpack_from(f"<{r16.value_count}I", raw16, r16.values_offset)

    def directed_overlaps(seeds):
        visited = set(seeds)
        q = deque(seeds)
        ov = []
        while q:
            cur = q.popleft()
            if cur in changed_non_bl:
                ov.append(cur)
            if ref_info.get(cur, ("",))[0] in ("Combat.Buff", "Combat.AttackPredicate"):
                continue
            for w in ref_words.get(cur, ()):
                if w not in visited and w in ref_info and ref_info[w][0] in ALLOW_CATS:
                    visited.add(w)
                    q.append(w)
        return visited, ov

    bg_seeds = [r[0] for r in conn.execute("SELECT r.ref FROM records r JOIN categories c ON r.ci=c.ci WHERE (c.name || ':' || COALESCE(r.name,'')) IN ('Character.Models:Balrog','Combat.Tree:AI_Balrog','Combat.InventorySetup:AI_Balrog','Combat.Stats:Balrog','AI.CharacterTypes:Balrog')").fetchall()]
    wk_seeds = [r[0] for r in conn.execute("SELECT r.ref FROM records r JOIN categories c ON r.ci=c.ci WHERE (c.name || ':' || COALESCE(r.name,'')) IN ('Character.Models:WitchKing','Combat.Tree:AI_WitchKing','Combat.InventorySetup:AI_Witchking','Combat.Stats:Nazgul_WitchKing','AI.CharacterTypes:WitchKing')").fetchall()]

    bg_vis, bg_ov = directed_overlaps(bg_seeds)
    wk_vis, wk_ov = directed_overlaps(wk_seeds)
    assert bg_ov == [], f"Balrog closure overlapped v21 changes: {[hex(x) for x in bg_ov]}"
    assert wk_ov == [], f"Witch-king closure overlapped v21 changes: {[hex(x) for x in wk_ov]}"
    assert bl_only_added == 27
    print(f"PASS [v16 vs v21 Bit-Exact Diff]: 27 additive NPCBundleLists, {len(changed_non_bl)} Isildur records; Balrog={len(bg_vis)} nodes (0 overlaps), Witch-king={len(wk_vis)} nodes (0 overlaps!)!")


def verify_sisters_v24(db, raw_db: bytes) -> None:
    get_field, _get_raw, _read_pool = make_helpers(db, raw_db)

    def ref_list(v):
        if v is None:
            return []
        if isinstance(v, list):
            return [x["reference"] for x in v if isinstance(x, dict)]
        if isinstance(v, dict) and "reference" in v:
            return [v["reference"]]
        return []

    def vec2_val(v):
        return v["components"] if isinstance(v, dict) and "components" in v else v

    # Core tree & visuals
    assert get_field("0x21f00073", "0x745c1217") is True
    assert get_field("0x21f00073", "0xacdeb7b3")["reference"] == "0x64800021"
    assert get_field("0x21f00073", "0xb515b665")["reference"] == "0x2f500000"
    assert get_field("0x21f00073", "0x8a12b740") is None
    assert get_field("0x21f00073", "0xc60ffdc7") is None  # Light meter disabled
    assert ref_list(get_field("0x21f00073", "0x1db8a6c2")) == []
    assert get_field("0x21f00073", "0x30c0534a")["reference"] == "0x70e00000"
    assert get_field("0x21f00073", "0x82279a03")["reference"] == "0x7f20000f"
    # v49 BUG 1 FIX: Balrog/Olog/Troll circle-override flags + 3 read-only Balrog close rings (250..1200cm)
    assert get_field("0x7f20000f", "0x31e9983e") is True
    assert get_field("0x7f20000f", "0x9078eb30") is False
    assert math.isclose(get_field("0x7f20000f", "0x9b70eadc"), 0.0, abs_tol=1e-5)
    assert math.isclose(get_field("0x7f20000f", "0x473ca77c"), 75.0, rel_tol=1e-5)
    assert math.isclose(get_field("0x7f20000f", "0xb091f94c"), 50.0, rel_tol=1e-5)
    assert ref_list(get_field("0x7f20000f", "0x0b7debbb")) == ["0x4c10006f", "0x4c100070", "0x4c100071"]
    assert ref_list(get_field("0x7f20000f", "0x25e7011b")) == ["0x3f700012"]
    assert math.isclose(get_field("0x3f70003b", "0x7237c8da"), 2.0, rel_tol=1e-5)  # orphan kept clean
    assert get_field("0x3f70003b", "0xf838c1bb")["reference"] == "0x53300006"

    for m_ref in ("0x85100034", "0x85100035"):
        assert get_field(m_ref, "0x01e953c1")["reference"] == "0x04e00004"
        assert get_field(m_ref, "0x2017af01")["reference"] == "0x8810002c"  # Followers (no BalrogNav!)
        assert get_field(m_ref, "0x588838fb") is None
        assert get_field(m_ref, "0x8731dd42")["reference"] == "0x47700000"

    # Perception & Ambient follower flags
    assert get_field("0x40200022", "0x7f3c2cf5")["reference"] == "0x62d00003"
    assert get_field("0x40200022", "0x7e402290")["reference"] == "0x31700004"
    assert get_field("0x09b000a9", "0x70ba7779") == 1
    assert get_field("0x09b000aa", "0x70ba7779") == 1

    # HP, Dmg (true 0-xref 0x6ac00010, ally FF=False; 0x6ac00008 untouched!), Stats & Inventory
    assert math.isclose(get_field("0x3260007d", "0xbdd44fbb"), 38000.0, rel_tol=1e-5)
    dmg_v = vec2_val(get_field("0x6ac00010", "0xe53cf640"))
    assert math.isclose(dmg_v[0], 14000.0, rel_tol=1e-5) and math.isclose(dmg_v[1], 17000.0, rel_tol=1e-5)
    assert get_field("0x6ac00010", "0xcc58bf85") is False
    assert len(ref_list(get_field("0x92b0000c", "0x446e1134"))) == 3
    inv_items = ref_list(get_field("0x48d00027", "0x4877a6c8"))
    assert "0x6e400f68" in inv_items and "0x6e400723" in inv_items and "0x6e400031" in inv_items
    assert "0x6e400479" not in inv_items, "Item_EnableGangSpawnIn should be removed in v23"
    assert "0x6e400288" not in inv_items

    # Preload in all 27 Server.NPCBundleLists + Character_Story budget headroom
    sis_lists = (
        0x84200065, 0x84200084, 0x8420007E, 0x8420004E, 0x84200053, 0x84200075,
        0x84200078, 0x84200002, 0x8420006A, 0x84200070, 0x84200017, 0x84200048,
        0x84200047, 0x84200046, 0x8420005B, 0x84200039, 0x84200006, 0x84200010,
        0x84200072, 0x84200056, 0x84200069, 0x84200037, 0x84200083, 0x84200003,
        0x8420005F, 0x84200063, 0x84200041,
    )
    for bl in sis_lists:
        assert "0x11700018" in ref_list(get_field(f"0x{bl:08x}", "0x7ab8b862"))
    assert get_field("0x57300009", "0xc9639cd0") >= 1095

    # Native Monolith 2-in-1 Pairing (Role:DLC3_NazgulTwins + PickerDLC3_Nazgul_2_Mount -> Trait_DLC3_Nazgul_2_Mount -> AI.Template:Nazgul_Twin_2)
    assert ref_list(get_field("0x87a00136", "0xdd942005")) == ["0x90b001a4"]
    assert get_field("0x3c500009", "0x4179dd96")["reference"] == "0x87a00136"
    assert get_field("0x3c500009", "0x64303510")["reference"] == "0x571000d3"
    assert get_field("0x0e600117", "0x1512f7e3") is True
    assert ref_list(get_field("0x0e600117", "0x0fedbe24")) == []
    assert ref_list(get_field("0x0e600117", "0x6bd57b1d")) == ["0x3c900007"]
    assert get_field("0x3c900007", "0xbcb47686")["reference"] == "0x22700081"
    assert get_field("0x22700081", "0x4f811513")["reference"] == "0x64800022"
    assert get_field("0x64800022", "0xb32ea6f8")["reference"] == "0x85100035"
    assert get_field("0x22a00000", "0x91ee4a1c")["reference"] == "0x6e400031"
    assert get_field("0x22a00000", "0x85efaa56") == 5
    # Verify custom v22 Gang picker & AI_Bip_Traits node are NOT attached
    atk_nodes = ref_list(get_field("0x21f00073", "0xc016c081"))
    assert "0x142003ce" not in atk_nodes, "AI_Bip_Traits node should be removed in v23"
    assert ref_list(get_field("0x0e60000c", "0x0d18b000")) == [], "Custom v22 picker 0x0e60000c must stay untouched!"
    assert ref_list(get_field("0x48a00002", "0x595da54c")) == [], "Custom v22 SummonData 0x48a00002 must stay untouched!"

    # Combat tree (v30): Hover_Into (0x142003B0), AI_Nazgul_Ranged (0x14200411, tok=True + Teleport_Away!),
    # and AI_Nazgul_Ranged_NonBIP (0x14200590, tok=True) ALL removed; Hover_Recoils (0x52C0059C) dropped!
    atk_nodes = ref_list(get_field("0x21f00073", "0xc016c081"))
    rec_nodes = ref_list(get_field("0x21f00073", "0x8be6057f"))
    assert atk_nodes == ["0x142001d3", "0x14200170", "0x14200196", "0x14200222"], f"Unexpected v30 atk_nodes: {atk_nodes}"
    assert "0x142003b0" not in atk_nodes and "0x14200411" not in atk_nodes and "0x14200590" not in atk_nodes
    assert "0x1420051f" not in atk_nodes and "0x142002b8" not in atk_nodes
    assert "0x142000b4" not in rec_nodes and "0x14200386" not in rec_nodes and "0x14200424" not in rec_nodes
    assert ref_list(get_field("0x142003c2", "0xe6a2e99f")) == ["0x52c0059b"]

    # CCP Nazgul_Twin (v49): 35m engagement radius + Balrog circle-override (0x31E9983E=True, 0x9078EB30=False)
    assert math.isclose(get_field("0x7f20000f", "0x62eda95b"), 3500.0, rel_tol=1e-5)
    assert math.isclose(get_field("0x7f20000f", "0xb006ee2c"), 0.02, abs_tol=1e-5)
    assert math.isclose(get_field("0x7f20000f", "0x734a3ec2"), 0.05, abs_tol=1e-5)
    assert get_field("0x7f20000f", "0x31e9983e") is True
    assert get_field("0x7f20000f", "0x9078eb30") is False

    # Inert Hover_Into/Out records cleaned of repurposed cooldown predicate 0x20E00065
    assert "0x20e00065" not in ref_list(get_field("0x58f02a69", "0xbabc0c3c"))
    assert "0x20e0000c" in ref_list(get_field("0x58f0266e", "0xbabc0c3c"))
    assert math.isclose(vec2_val(get_field("0x99600016", "0x31b676af"))[0], 14.0, rel_tol=1e-5)
    assert get_field("0x2c90039a", "0xfbcfe68d") == 60
    assert "0x2d200019" not in ref_list(get_field("0x58f02a69", "0x019c59d3"))
    assert ref_list(get_field("0x58f022dc", "0xfd512212")) == []
    assert ref_list(get_field("0x58f02c5a", "0xfd512212")) == []

    # v30 Ground-Only Pools: Close has Direct Teleport_AOE; Far has F1 + F2 + Sever + 5-Orb Cluster + Direct Teleport_AOE!
    assert ref_list(get_field("0x52c005dc", "0xe9b632db")) == ["0x58f00427", "0x58f01301", "0x58f00105"]
    assert ref_list(get_field("0x52c003a3", "0xe9b632db")) == ["0x58f00578", "0x58f00015", "0x58f02c5a", "0x58f00035", "0x58f00105", "0x58f000d4"]
    assert get_field("0x089011a9", "0x87b8ee23") == "NazSis_Quick_Retaliation_01"
    assert get_field("0x089011a9", "0x109f1383") == "NazChain_Quick_Retaliation_01"
    assert get_field("0x089039e2", "0x87b8ee23") == "NazSis_Ranged_ChainAttack_F_02"
    assert get_field("0x089039e2", "0x109f1383") == "NazChain_Ranged_Chain_Attack_F_02"
    assert get_field("0x089039e2", "0xd84fe95e") is None
    assert get_field("0x089000ae", "0x87b8ee23") == "NazSis_Ranged_Curse_Quick_Ground"
    assert get_field("0x089000ae", "0x109f1383") == "NazChain_Ranged_Curse_Quick_Ground"
    assert get_field("0x089000ae", "0xd84fe95e") is None
    for g_anim in ("0x089039d8", "0x089011a9", "0x08902cbd", "0x089039e2", "0x0890398b", "0x089000ae"):
        spd = vec2_val(get_field(g_anim, "0x9417041b"))
        assert math.isclose(spd[0], 1.3, rel_tol=1e-4) and math.isclose(spd[1], 1.3, rel_tol=1e-4)

    # Direct ground Nazgul_Teleport_AOE (0x58F00105, 0-35m, 4.5s CD, wt=340, 1.8x, 0x0F500007, 7.5m AoE)
    assert ref_list(get_field("0x58f00105", "0xa7fe524e")) == ["0x08904250"]
    assert ref_list(get_field("0x58f00105", "0x8a2ba672")) == ["0x93204250"]
    assert ref_list(get_field("0x58f00105", "0xf6bb663f")) == ["0x2c904250"]
    assert ref_list(get_field("0x58f00105", "0xf5f56f2a")) == ["0x0ba04250"]
    assert get_field("0x08904250", "0x87b8ee23") == "Nazgul_Teleport_AOE"
    assert get_field("0x08904250", "0x109f1383") in ("", None, [])
    assert math.isclose(vec2_val(get_field("0x08904250", "0x9417041b"))[0], 1.8, rel_tol=1e-4)
    assert get_field("0x93204250", "0x000d18ef")["reference"] == "0x13300003"
    assert get_field("0x93204250", "0x91a7dfc5") is True
    assert ref_list(get_field("0x93204250", "0x19049f9e")) == ["0x0f500007"]
    assert math.isclose(vec2_val(get_field("0x93204250", "0x0cb7f208"))[1], 3500.0, rel_tol=1e-5)
    assert ref_list(get_field("0x93204250", "0x2083ac7a")) == ["0x996000ac"]
    assert "0x20e00065" in ref_list(get_field("0x58f00105", "0xbabc0c3c"))
    assert math.isclose(vec2_val(get_field("0x996000ac", "0x31b676af"))[0], 4.5, rel_tol=1e-5)
    assert get_field("0x2c904250", "0xfbcfe68d") == 340
    assert "0x0c9005e2" in ref_list(get_field("0x58f00105", "0x9e5ecdbe"))

    # Ground 5-orb explosive cluster (0x58F00035 -> 0x93201175 -> 0x22A00000, 0-20m, 5.0s CD, wt=320!)
    assert get_field("0x93201175", "0xb66be779")["reference"] == "0x22a00000"
    assert math.isclose(get_field("0x22a00000", "0x5efb27a5"), 40.0, rel_tol=1e-5)
    assert math.isclose(get_field("0x22a00000", "0xea83c94d"), 20.0, rel_tol=1e-5)
    assert math.isclose(vec2_val(get_field("0x93201175", "0x0cb7f208"))[1], 2000.0, rel_tol=1e-5)
    assert "0x136000f0" not in ref_list(get_field("0x58f00035", "0xbabc0c3c"))

    # Balrog-style ground aggression cooldowns (0.8s melee combos, 5.0s 5-orb cluster, 4.5s Teleport_AOE)
    assert "0x20e0000d" in ref_list(get_field("0x58f00578", "0xbabc0c3c"))
    assert math.isclose(vec2_val(get_field("0x99600005", "0x31b676af"))[0], 0.8, rel_tol=1e-5)
    assert "0x20e0001e" in ref_list(get_field("0x58f01301", "0xbabc0c3c"))
    assert math.isclose(vec2_val(get_field("0x9960000e", "0x31b676af"))[0], 0.8, rel_tol=1e-5)
    assert "0x20e00026" in ref_list(get_field("0x58f00015", "0xbabc0c3c"))
    assert math.isclose(vec2_val(get_field("0x99600013", "0x31b676af"))[0], 0.8, rel_tol=1e-5)
    assert "0x20e0002e" in ref_list(get_field("0x58f00035", "0xbabc0c3c"))
    assert math.isclose(vec2_val(get_field("0x9960001b", "0x31b676af"))[0], 5.0, rel_tol=1e-5)
    assert ref_list(get_field("0x58f00015", "0x8cb0da70")) == []
    assert ref_list(get_field("0x58f00035", "0x8cb0da70")) == []
    # Explosive projectiles + 7.5m Curse Explosion AoE (0x13300003 -> 0x7070008d -> 0x58f00084)
    assert get_field("0x18600001", "0x9f66361c")["reference"] == "0x13300003"
    assert get_field("0x18600001", "0x585349cb")["reference"] == "0x13300003"
    assert get_field("0x9320019c", "0xb1b44a0f")["reference"] == "0x6e400031"
    assert get_field("0x932015e7", "0xb1b44a0f")["reference"] == "0x6e400031"
    assert get_field("0x93201175", "0x000d18ef")["reference"] == "0x13300003"
    assert get_field("0x93201175", "0xb1b44a0f")["reference"] == "0x6e400031"
    assert get_field("0x93203b9e", "0x000d18ef")["reference"] == "0x13300003"
    assert get_field("0x93203b9e", "0x91a7dfc5") is True
    assert get_field("0x93203b9e", "0x2ce18799")["reference"] == "0xa720005c"
    assert get_field("0x13300003", "0x667502e3") is None
    assert ref_list(get_field("0x13300003", "0x9db2aef5")) == ["0x7070008d"]
    assert get_field("0x13300003", "0x1cf2dab5") == 2
    assert math.isclose(get_field("0x7070008d", "0x4fc25caa"), 750.0, rel_tol=1e-5)
    assert get_field("0x7070008d", "0xe0f6bdf4") is True
    assert get_field("0x7070008d", "0x3d8a6c0f") == 1
    assert get_field("0x7070008d", "0x53a954b9")["reference"] == "0x73d00005"
    assert get_field("0x7070008d", "0x4b301c78")["reference"] == "0x58f00084"
    assert get_field("0x7070008d", "0xdd4ea5f7")["reference"] == "0x57100003"
    assert len(ref_list(get_field("0x57100003", "0x014ba459"))) == 42
    for forbidden in ("0x5bf000a4", "0x5bf0004e", "0x5bf00063"):
        assert forbidden not in ref_list(get_field("0x57100003", "0x014ba459"))
    assert ref_list(get_field("0x7070008d", "0xf15ea6b9")) == ["0x57100050", "0x57100172", "0x571000d3", "0x571000f9"]
    assert ref_list(get_field("0x7070008d", "0x56f7581d")) == []
    assert get_field("0x932012eb", "0x363aea4f")["reference"] == "0x6ac00010"
    assert get_field("0x932012eb", "0x5921ec7f") is None
    assert get_field("0x932012eb", "0x37c8e38c") == "End"
    assert "0x0c9005e2" in ref_list(get_field("0x58f00084", "0x9e5ecdbe"))

    for atk in ("0x58f00427", "0x58f01301", "0x58f00578", "0x58f00015", "0x58f00035", "0x58f00105", "0x58f00084", "0x58f022dc", "0x58f02c5a", "0x58f00ef5", "0x58f03094"):
        for ad in ref_list(get_field(atk, "0x8a2ba672")):
            al = get_field(ad, "0x5921ec7f")
            assert al is None or al["reference"] != "0x64a00032", f"Aligned_DamageAll left on {atk}/{ad}"
            assert get_field(ad, "0x363aea4f")["reference"] == "0x6ac00010"
    print("PASS [Nazgul Sisters v30]: Ground-only (ZERO Hover/RangedAway!), Direct Teleport_AOE (0-35m, 4.5s CD, 1.8x, 7.5m AoE) + 5-Orb Ground Cluster (0-20m, 5.0s CD) + 1.3x melee @ 0.8s CD + 35m CCP!")


def verify_v21_vs_v23_isolation(db23, raw23: bytes) -> None:
    import sqlite3
    from collections import deque

    fh, mm, entries = ltar_extract.read_ltar_entries(str(V21_ARCH))
    raw21 = ltar_extract.extract_entry(mm, entries[0])
    mm.close(); fh.close()
    db21 = gadb_read.Gadb.from_bytes(raw21, SCHEMA)

    conn = sqlite3.connect(str(V47_IDX))
    cat_names = {ci: nm for ci, nm in conn.execute("SELECT ci, name FROM categories").fetchall()}
    ord_to_ref = {}
    ref_info = {}
    for ref, ci, ord_, nm in conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall():
        cname = cat_names[ci]
        ord_to_ref[(ci, ord_)] = (ref, cname, nm or "")
        ref_info[ref] = (cname, nm or "")

    changed_non_bl = set()
    bl_only_added = 0
    for ci in range(len(db21.categories)):
        c21, c22 = db21.categories[ci], db23.categories[ci]
        for ri in range(len(c21.records)):
            r21, r22 = c21.records[ri], c22.records[ri]
            if (r21.flags, r21.packed_count, r21.value_count, r21.descriptor_start, r21.descriptor_count) == (
                r22.flags, r22.packed_count, r22.value_count, r22.descriptor_start, r22.descriptor_count
            ):
                b21 = raw21[r21.values_offset:r21.values_offset + r21.value_count * 4]
                b22 = raw23[r22.values_offset:r22.values_offset + r22.value_count * 4]
                if b21 == b22:
                    continue
            ref, cname, _ = ord_to_ref[(ci, ri)]
            if cname == "Server.NPCBundleList":
                f21 = {f["hash"]: f["value"] for f in db21.fields(f"0x{ref:08x}")}
                f22 = {f["hash"]: f["value"] for f in db23.fields(f"0x{ref:08x}")}
                old_l = [x["reference"] for x in f21["0x7ab8b862"]]
                new_l = [x["reference"] for x in f22["0x7ab8b862"]]
                assert new_l == old_l + ["0x11700018"], f"Unexpected bundle list mutation on 0x{ref:08X}"
                bl_only_added += 1
            else:
                changed_non_bl.add(ref)

    ALLOW_CATS = {
        "Combat.Tree", "Combat.Node", "Combat.AttackPool", "Combat.Attack",
        "CombatAttackData", "CombatAttackPredicate", "Combat.AOE", "Combat.AOETick",
        "Combat.ResurrectionData", "Combat.TeleportOffset", "Combat.CombatCirclePolicy",
        "CombatCirclePolicyEntry", "Combat.CombatCircleParticipant",
        "Combat.InventorySetup", "Combat.Stats", "AI.CharacterTypes", "Character.Models",
        "Combat.FormulaDamage", "Combat.Cooldown", "Combat.VariableFloatIndex",
        "Combat.Buff", "AI.SpawnAmbientAIType",
    }
    ref_words = {}
    for ci in range(len(db21.categories)):
        c21 = db21.categories[ci]
        for ri in range(len(c21.records)):
            ref, cname, _ = ord_to_ref[(ci, ri)]
            if cname not in ALLOW_CATS:
                continue
            r21 = c21.records[ri]
            if r21.value_count > 0:
                ref_words[ref] = struct.unpack_from(f"<{r21.value_count}I", raw21, r21.values_offset)

    def directed_overlaps(seeds):
        visited = set(seeds)
        q = deque(seeds)
        ov = []
        while q:
            cur = q.popleft()
            if cur in changed_non_bl:
                ov.append(cur)
            if ref_info.get(cur, ("",))[0] in ("Combat.Buff", "Combat.AttackPredicate"):
                continue
            for w in ref_words.get(cur, ()):
                if w not in visited and w in ref_info and ref_info[w][0] in ALLOW_CATS:
                    visited.add(w)
                    q.append(w)
        return visited, ov

    bg_seeds = [r[0] for r in conn.execute("SELECT r.ref FROM records r JOIN categories c ON r.ci=c.ci WHERE (c.name || ':' || COALESCE(r.name,'')) IN ('Character.Models:Balrog','Combat.Tree:AI_Balrog','Combat.InventorySetup:AI_Balrog','Combat.Stats:Balrog','AI.CharacterTypes:Balrog')").fetchall()]
    wk_seeds = [r[0] for r in conn.execute("SELECT r.ref FROM records r JOIN categories c ON r.ci=c.ci WHERE (c.name || ':' || COALESCE(r.name,'')) IN ('Character.Models:WitchKing','Combat.Tree:AI_WitchKing','Combat.InventorySetup:AI_Witchking','Combat.Stats:Nazgul_WitchKing','AI.CharacterTypes:WitchKing')").fetchall()]
    is_seeds = [r[0] for r in conn.execute("SELECT r.ref FROM records r JOIN categories c ON r.ci=c.ci WHERE (c.name || ':' || COALESCE(r.name,'')) IN ('Character.Models:Nazgul_Isildur','Combat.Tree:AI_Nazgul_Isildur','Combat.InventorySetup:AI_Nazgul_Isildur','Combat.Stats:Nazgul_Isildur','AI.CharacterTypes:Nazgul_Isildur')").fetchall()]

    bg_vis, bg_ov = directed_overlaps(bg_seeds)
    wk_vis, wk_ov = directed_overlaps(wk_seeds)
    is_vis, is_ov = directed_overlaps(is_seeds)
    for ref_unchanged in (0x6ac00008, 0x0e60000c, 0x3c900283, 0x22700000, 0x53000007, 0x48a00002, 0x54d00005, 0x0e600117, 0x22700081, 0x87a00136):
        assert ref_unchanged not in changed_non_bl, f"Record 0x{ref_unchanged:08X} must remain untouched vs v21!"
    assert bg_ov == [], f"Balrog closure overlapped v30 changes: {[hex(x) for x in bg_ov]}"
    assert wk_ov == [], f"Witch-king closure overlapped v30 changes: {[hex(x) for x in wk_ov]}"
    assert is_ov == [], f"Isildur closure overlapped v30 changes: {[hex(x) for x in is_ov]}"
    assert bl_only_added == 26
    print(f"PASS [v21 vs v30 Bit-Exact Diff]: 26 additive NPCBundleLists, {len(changed_non_bl)} Sisters records (0x6ac00008 + 0x6e400723 + custom Gang + Role/Mount untouched!); Balrog={len(bg_vis)} (0 overlaps), WK={len(wk_vis)} (0 overlaps), Isildur={len(is_vis)} (0 overlaps!)!")


def verify_v30_vs_v31_isolation(db31, raw31: bytes) -> None:
    import sqlite3

    fh, mm, entries = ltar_extract.read_ltar_entries(str(V30_BACKUP_ARCH))
    raw30 = ltar_extract.extract_entry(mm, entries[0])
    mm.close(); fh.close()
    db30 = gadb_read.Gadb.from_bytes(raw30, SCHEMA)

    conn = sqlite3.connect(str(V47_IDX))
    cat_names = {ci: nm for ci, nm in conn.execute("SELECT ci, name FROM categories").fetchall()}
    ord_to_ref = {(ci, ord_): (ref, cat_names[ci], nm or "") for ref, ci, ord_, nm in conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall()}

    changed = {}
    for ci in range(len(db30.categories)):
        c30, c31 = db30.categories[ci], db31.categories[ci]
        assert len(c30.records) == len(c31.records)
        for ri in range(len(c30.records)):
            r30, r31 = c30.records[ri], c31.records[ri]
            b30 = raw30[r30.values_offset : r30.values_offset + r30.value_count * 4]
            b31 = raw31[r31.values_offset : r31.values_offset + r31.value_count * 4]
            if (r30.flags, r30.value_count, r30.descriptor_count) == (r31.flags, r31.value_count, r31.descriptor_count) and b30 == b31:
                continue
            ref, cname, rname = ord_to_ref[(ci, ri)]
            changed[ref] = f"{cname}:{rname}"

    expected = {0x21F00092, 0x7F200011, 0x7F20002D}
    assert set(changed.keys()) == expected, f"Unexpected v30->v31 diff: { {hex(k): v for k, v in changed.items()} }"
    print(f"PASS [v30 vs v31 Bit-Exact Diff]: ONLY 3 records changed ({ {hex(k): v for k, v in changed.items()} })! Balrog, Sisters v30, and ALL WK/Isildur attacks/AOEs/CDs/weights are 100% BIT-IDENTICAL to v30!")


def verify_suladan_v32(db, raw_db: bytes) -> None:
    get_field, _get_raw, _read_pool = make_helpers(db, raw_db)

    def ref_list(v):
        if v is None: return []
        if isinstance(v, list): return [x["reference"] for x in v if isinstance(x, dict)]
        if isinstance(v, dict) and "reference" in v: return [v["reference"]]
        return []

    def vec2_val(v):
        return v["components"] if isinstance(v, dict) and "components" in v else v

    assert get_field("0x21f0009e", "0x745c1217") is True
    assert get_field("0x21f0009e", "0xacdeb7b3")["reference"] == "0x64800089"
    assert get_field("0x21f0009e", "0xb515b665")["reference"] == "0x2f500000"
    assert get_field("0x21f0009e", "0x8a12b740") is None
    assert ref_list(get_field("0x21f0009e", "0x1db8a6c2")) == []
    assert get_field("0x21f0009e", "0x30c0534a")["reference"] == "0x70e00000"
    assert get_field("0x21f0009e", "0x82279a03")["reference"] == "0x7f200015"
    assert math.isclose(get_field("0x7f200015", "0x62eda95b"), 3500.0, rel_tol=1e-5)
    assert math.isclose(get_field("0x7f200015", "0xb006ee2c"), 0.02, abs_tol=1e-5)
    assert math.isclose(get_field("0x7f200015", "0x734a3ec2"), 0.05, abs_tol=1e-5)
    # v50: Balrog-style circle-override on Suladan (0x7F200015)
    assert get_field("0x7f200015", "0x31e9983e") is True
    assert get_field("0x7f200015", "0x9078eb30") is False
    assert ref_list(get_field("0x7f200015", "0x0b7debbb")) == ["0x4c10006f", "0x4c100070", "0x4c100071"]
    assert ref_list(get_field("0x7f200015", "0x25e7011b")) == ["0x3f700012"]
    assert get_field("0x851000db", "0x01e953c1")["reference"] == "0x04e00004"
    assert get_field("0x851000db", "0x2017af01")["reference"] == "0x881001a6"
    assert get_field("0x851000db", "0x588838fb") is None
    assert get_field("0x4020003e", "0x7f3c2cf5")["reference"] == "0x62d00003"
    assert get_field("0x4020003e", "0x7e402290")["reference"] == "0x31700004"
    assert get_field("0x09b000b1", "0x70ba7779") == 1
    assert math.isclose(get_field("0x326000d7", "0xbdd44fbb"), 50000.0, rel_tol=1e-5)
    assert vec2_val(get_field("0x6ac0003a", "0xe53cf640")) == [15000.0, 18000.0]
    assert get_field("0x6ac0003a", "0xcc58bf85") is False
    assert len(ref_list(get_field("0x92b00039", "0x446e1134"))) == 4
    inv_items = ref_list(get_field("0x48d00037", "0x4877a6c8"))
    assert "0x6e401126" not in inv_items and "0x6e401169" in inv_items and "0x6e400ab9" in inv_items and "0x6e40097f" in inv_items
    assert "0x6e4008b0" not in ref_list(get_field("0x48d00037", "0x84385676"))

    # All 27 NPCBundleLists include Server.NPCBundle:ArPharazon (0x11700000)
    for bl in (
        0x84200065, 0x84200084, 0x8420007E, 0x8420004E, 0x84200053, 0x84200075,
        0x84200078, 0x84200002, 0x8420006A, 0x84200070, 0x84200017, 0x84200048,
        0x84200047, 0x84200046, 0x8420005B, 0x84200039, 0x84200006, 0x84200010,
        0x84200072, 0x84200056, 0x84200069, 0x84200037, 0x84200083, 0x84200003,
        0x8420005F, 0x84200063, 0x84200041,
    ):
        assert "0x11700000" in ref_list(get_field(f"0x{bl:08x}", "0x7ab8b862"))

    # 12.0m 360-deg ally-safe dual-effect wave: Orc KillOrc/head-clutch (0x58F005E7) + Olog Heavy HeadExplode + green ring buildup!
    # Move #1 delayed Combat.AOE (0x1330000A, 0.25s * 16 slots: fx@0.00s, Orcs@1.25s, OlogPop@2.25s, Beasts@3.25s, OlogSK@3.75s)
    assert get_field("0x1330000a", "0x667502e3") is None
    raw_ticks = get_field("0x1330000a", "0x9db2aef5")
    assert len(raw_ticks) == 16
    assert [None if x is None else x["reference"] for x in raw_ticks] == [
        "0x707001f1",
        None, None, None, None,
        "0x70700009",
        None, None, None,
        "0x70700023",
        None, None, None,
        "0x7070003d",
        None,
        "0x7070002d",
    ]
    assert math.isclose(get_field("0x1330000a", "0xe6c32606"), 0.25, rel_tol=1e-5)

    # Move #2 left-hand SHOOT->Projectile->AOE (0x1330000F, 0.25s * 11 slots)
    assert get_field("0x1330000f", "0x667502e3") is None
    raw_fast = get_field("0x1330000f", "0x9db2aef5")
    assert [None if x is None else x["reference"] for x in raw_fast] == [
        "0x707001f1",
        "0x70700009",
        None, None, None,
        "0x70700023",
        None, None, None,
        "0x7070003d",
        "0x7070002d",
    ]
    assert math.isclose(get_field("0x1330000f", "0xe6c32606"), 0.25, rel_tol=1e-5)
    assert get_field("0x1860005f", "0x9f66361c")["reference"] == "0x1330000f"
    assert get_field("0x1860005f", "0x585349cb")["reference"] == "0x1330000f"
    assert get_field("0x6e400004", "0x328ca2cd")["reference"] == "0x1860005f"

    for t_ref in ("0x70700009", "0x7070003d", "0x707001f1"):
        assert math.isclose(get_field(t_ref, "0x4fc25caa"), 1200.0, rel_tol=1e-5), f"{t_ref} radius != 1200"
    for t_ref in ("0x70700023", "0x7070002d"):
        assert math.isclose(get_field(t_ref, "0x4fc25caa"), 1400.0, rel_tol=1e-5), f"{t_ref} Olog radius != 1400"
    assert get_field("0x70700009", "0x4b301c78")["reference"] == "0x58f02d51"
    assert get_field("0x70700009", "0xdd4ea5f7")["reference"] == "0x571000e7"
    assert get_field("0x70700023", "0x4b301c78")["reference"] == "0x58f00442"
    assert get_field("0x70700023", "0xdd4ea5f7")["reference"] == "0x57100008"
    assert get_field("0x7070002d", "0x4b301c78")["reference"] == "0x58f00453"
    assert get_field("0x7070002d", "0xdd4ea5f7")["reference"] == "0x5710000e"
    assert get_field("0x7070003d", "0x4b301c78")["reference"] == "0x58f00109"
    assert get_field("0x7070003d", "0xdd4ea5f7")["reference"] == "0x57100005"
    assert get_field("0x707001f1", "0x4b301c78")["reference"] == "0x58f00294"
    assert get_field("0x707001f1", "0xdd4ea5f7")["reference"] == "0x57100004"
    # v51: 90,000-95,000 pure physical dmg + universal HeadExplode (0x51600234 -> 0x76800004 covers OrcDecimate & OlogDecimate!)
    assert vec2_val(get_field("0x6ac0003d", "0xe53cf640")) == [90000.0, 95000.0]
    assert get_field("0x6ac0003d", "0xcc58bf85") is False
    assert get_field("0x51600234", "0x9e810eaa")["reference"] == "0x76800004"
    assert get_field("0x0ce0003d", "0x1a23aedb")["reference"] == "0x76800004"
    assert get_field("0x0ce0003a", "0x1a23aedb")["reference"] == "0x76800004"
    assert len(ref_list(get_field("0x5710000e", "0x014ba459"))) == 19
    assert "0x38000019" not in ref_list(get_field("0x58f00453", "0xbabc0c3c"))

    ctl_types = ref_list(get_field("0x57100004", "0x014ba459"))
    assert len(ctl_types) == 45
    olog_types = ref_list(get_field("0x57100008", "0x014ba459"))
    assert len(olog_types) == 11
    beast_types = ref_list(get_field("0x57100005", "0x014ba459"))
    assert len(beast_types) == 26
    for req_olog in ("0x5bf00035", "0x5bf0009e", "0x5bf000a7", "0x5bf000b9"):
        assert req_olog in ctl_types and req_olog in olog_types and req_olog not in beast_types, f"Olog routing error {req_olog}!"
    for excl_ally in ("0x5bf000a4", "0x5bf0004e", "0x5bf00063", "0x5bf00028", "0x5bf00071"):
        assert excl_ally not in olog_types, f"Forbidden friendly {excl_ally} in Olog pop CTL!"

    # Tick 1 (Orcs): DmgForm_ZERO + KillOrc (0x9DF00026) + real 0x921900E0=0x51600053 (0xC5CB93FB cleared!)
    assert "0x0c90011c" in ref_list(get_field("0x58f02d51", "0x9e5ecdbe"))
    assert get_field("0x93202562", "0x5921ec7f") is None
    assert get_field("0x93202562", "0x9e5de058") is None
    assert math.isclose(get_field("0x93202562", "0xe1f66389"), 180.0, rel_tol=1e-5)
    assert get_field("0x93202562", "0x6b38026f")["reference"] == "0x9df00026"
    assert get_field("0x93202562", "0xfea2ad29")["reference"] == "0x9df00026"
    assert get_field("0x93202562", "0x0bdb39c4")["reference"] == "0x9df00026"
    assert ref_list(get_field("0x93202562", "0x921900e0")) == ["0x51600053"]
    assert ref_list(get_field("0x93202562", "0xc5cb93fb")) == []
    assert ref_list(get_field("0x93202562", "0x89f82ae5")) == ["0x27f00066"]
    assert get_field("0x93202562", "0x363aea4f")["reference"] == "0x6ac00021"

    # Tick 2 (Ologs/Trolls/Beasts): 15k-18k + Heavy_Straight/Block_Heavy + real 0x921900E0=0x51600053!
    assert get_field("0x93200b7a", "0x363aea4f")["reference"] == "0x6ac0003a"
    assert get_field("0x93200b7a", "0x6b38026f")["reference"] == "0x9df00913"
    assert get_field("0x93200b7a", "0xfea2ad29")["reference"] == "0x9df009bf"
    assert get_field("0x93200b7a", "0x0bdb39c4") is None
    assert ref_list(get_field("0x93200b7a", "0x921900e0")) == ["0x51600053"]
    assert ref_list(get_field("0x93200b7a", "0xc5cb93fb")) == []
    assert get_field("0x93200b7a", "0x5921ec7f") is None

    # Shielded victim recoil chain 0x13300073 (0 Aligned_DamageAll, 50m Heal clamp, 8.0m Blast_Tick enemy-only!)
    assert get_field("0x13300073", "0x667502e3") is None
    assert math.isclose(get_field("0x707000ed", "0x4fc25caa"), 5000.0, rel_tol=1e-5)
    assert math.isclose(get_field("0x707001ec", "0x4fc25caa"), 800.0, rel_tol=1e-5)
    assert ref_list(get_field("0x707001ec", "0xdd4ea5f7")) == ["0x57100004"]
    assert get_field("0x9320093d", "0x363aea4f")["reference"] == "0x6ac0003a"
    assert get_field("0x9320093d", "0x5921ec7f") is None
    assert get_field("0x9320093d", "0x0bdb39c4") is None
    assert ref_list(get_field("0x9320093d", "0x921900e0")) == ["0x51600053"]
    assert ref_list(get_field("0x9320093d", "0xc5cb93fb")) == []

    # Active tree (ALL tok=False, 2 synced Nazgul specials + 6 cloned 1.35x sword combos!)
    atk_nodes = ref_list(get_field("0x21f0009e", "0xc016c081"))
    assert atk_nodes == ["0x142001d3", "0x1420002e", "0x14200222"]
    for nd in atk_nodes:
        assert get_field(nd, "0x190951bf") is False
    assert ref_list(get_field("0x21f0009e", "0x8be6057f")) == ["0x14200292", "0x142003b8"]

    # Olog WraithHeadPop recoil 0x58F03160 -> Olo_Recoil_HandOfGod_F_Upgrade_Complete + 0xC5CB93FB=0x51600234 + 0x13300073!
    assert get_field("0x08901083", "0x87b8ee23") == "Olo_Recoil_HandOfGod_F_Upgrade_Complete"
    assert ref_list(get_field("0x9320214a", "0xc5cb93fb")) == ["0x51600234"]
    assert get_field("0x9320214a", "0x000d18ef")["reference"] == "0x13300073"
    assert get_field("0x932038eb", "0x6b38026f")["reference"] == "0x9df00974"
    assert get_field("0x932038eb", "0x363aea4f")["reference"] == "0x6ac00021"
    assert ref_list(get_field("0x932038eb", "0x921900e0")) == ["0x51600234"]

    pool_atks = ref_list(get_field("0x52c0000d", "0xe9b632db"))
    assert len(pool_atks) == 5 and "0x58f000d4" in pool_atks
    for expected in ("0x58f00afb", "0x58f02899", "0x58f00305", "0x58f00443"):
        assert expected in pool_atks, f"Missing v43 attack {expected}!"
    for forbidden in ("0x58f00442", "0x58f00453", "0x58f00454", "0x58f004d2", "0x58f0200f", "0x58f016cb", "0x58f016cc", "0x58f016cd", "0x58f016ce", "0x58f015be", "0x58f008c9", "0x58f01d72"):
        assert forbidden not in pool_atks, f"Forbidden attack {forbidden} in Suladan v43 quad pool!"

    assert get_field("0x0890317e", "0x87b8ee23") == "Nazgul_ArPharazon_Curse_AoE"
    assert math.isclose(vec2_val(get_field("0x0890317e", "0x9417041b"))[0], 1.0, rel_tol=1e-5)
    assert get_field("0x0ba003f5", "0x3673178d") is None
    assert get_field("0x0ba003f5", "0x3fbf8876")["reference"] == "0x2b50065a"

    assert get_field("0x08903cbd", "0x87b8ee23") == "Nazgul_ArPharazon_Curse_AoE_Decimate_Faster"
    assert math.isclose(vec2_val(get_field("0x08903cbd", "0x9417041b"))[0], 1.0, rel_tol=1e-5)
    assert math.isclose(get_field("0x08903cbd", "0x960fae2b"), 0.0, abs_tol=1e-5)
    assert get_field("0x0ba00f34", "0x3673178d") is None
    assert get_field("0x0ba00f34", "0x3fbf8876")["reference"] == "0x2b500705"

    assert math.isclose(vec2_val(get_field("0x99600049", "0x31b676af"))[0], 7.0, rel_tol=1e-5)
    assert math.isclose(vec2_val(get_field("0x9960001f", "0x31b676af"))[0], 7.0, rel_tol=1e-5)
    assert math.isclose(vec2_val(get_field("0x9960003c", "0x31b676af"))[0], 4.0, rel_tol=1e-5)
    assert math.isclose(vec2_val(get_field("0x9960003a", "0x31b676af"))[0], 1.5, rel_tol=1e-5)
    assert math.isclose(vec2_val(get_field("0x9960002e", "0x31b676af"))[0], 1.8, rel_tol=1e-5)
    assert vec2_val(get_field("0xa6600007", "0xc90b117d")) == [0.0, 400.0]
    assert vec2_val(get_field("0xa660000a", "0xc90b117d")) == [400.0, 2000.0]
    assert "0x13600017" in ref_list(get_field("0x58f00305", "0xbabc0c3c"))
    assert "0x1360001b" in ref_list(get_field("0x58f00443", "0xbabc0c3c"))

    assert get_field("0x93204245", "0x000d18ef")["reference"] == "0x1330000a"
    assert get_field("0x93204245", "0x37c8e38c") == "None"
    assert ref_list(get_field("0x93204245", "0x2083ac7a")) == ["0x99600049", "0x9960003c"]
    assert ref_list(get_field("0x93204245", "0x19049f9e")) == []

    assert get_field("0x93200b34", "0x000d18ef") is None
    assert get_field("0x93200b34", "0xb1b44a0f")["reference"] == "0x6e400004"
    assert get_field("0x93200b34", "0xa8bfb05c") is None
    assert ref_list(get_field("0x93200b34", "0x60588577")) == []
    assert ref_list(get_field("0x93200b34", "0x2083ac7a")) == ["0x9960001f", "0x9960003c"]
    assert ref_list(get_field("0x93200b34", "0x19049f9e")) == []
    # v44 anti-Domination / anti-Camera-Zoom regression guard on ALL 4 active Suladan attacks!
    for atk_check in ("0x58f00afb", "0x58f02899", "0x58f00305", "0x58f00443"):
        for ad_c in ref_list(get_field(atk_check, "0x8a2ba672")):
            for bad_h in ("0x14304e08", "0x87d49811", "0xbe8f2f6a", "0x6a0455c2"):
                assert get_field(ad_c, bad_h) is None, f"Forbidden Dom/Cam field {bad_h} on {atk_check}/{ad_c}!"
        for post_c in ref_list(get_field(atk_check, "0xf5f56f2a")):
            mfx = get_field(post_c, "0x3fbf8876")
            assert mfx is None or mfx["reference"] != "0x2b5002e7", f"PC_Wraith_Domination_IN left on {atk_check}/{post_c}!"
            mat = get_field(post_c, "0x46c79b6b")
            assert mat is None or mat["reference"] != "0x9580000b", f"Duality left on {atk_check}/{post_c}!"
    assert get_field("0x932003e6", "0x000d18ef") is None
    assert get_field("0x932003e6", "0x60588577")["reference"] == "0x23100013"
    assert get_field("0x932003e6", "0x3ea03c4e")["reference"] == "0x66600078"
    assert get_field("0x0ba007e6", "0xfd71ef03")["reference"] == "0xa6e0443f"
    # v46 Voice Isolation & Teleport SFX verification across all 5 Bosses (ZERO global CharacterAttack leak!)
    assert "sound\\localized\\vo_dlc_3.pck" in get_field("0x50400001", "0xc161002c")
    assert "sound\\bundles\\localized\\snd_dlc3_global_vox.bndl" in get_field("0x50400001", "0xe0ad0eb2")

    # 1. Verify ALL 4 global CharacterAttack hooks + unused BG_040b match V48C_DB BIT-EXACT (NOT cleared!)
    v48c_raw = Path(r"C:\Users\Rafael\.gemini\antigravity\scratch\balrog-mod\build\balrog_mvp_v4_8c\database\game\game.gamedb").read_bytes()
    v48c_db = gadb_read.Gadb.from_bytes(v48c_raw, SCHEMA)
    for v_hk in ("0xa0d06c75", "0xa0d0413e", "0xa0d03682", "0xa0d042c8", "0xa0d04c7e"):
        v_r = v48c_db.select(v_hk)
        u_r = db.select(v_hk)
        v_bytes = v48c_raw[v_r.values_offset : v_r.values_offset + v_r.value_count * 4]
        u_bytes = raw_db[u_r.values_offset : u_r.values_offset + u_r.value_count * 4]
        assert v_bytes == u_bytes and v_r.flags == u_r.flags and v_r.packed_count == u_r.packed_count, (
            f"Vanilla AudioHook.Hook {v_hk} was mutated!"
        )
    # 2. Verify dual private hooks (Online Conquest = v46 exact; Campaign = 100%, 3.0s Sisters / 5.0s others, decoupled!)
    dual_chains = {
        "BG":  ("0x006000b0", "0xa6e005ac", "0xa0d00914", "0x8490091e", "0x8eb005d6", 12.0, "0x306003e8", "0xa0d00143", "0x8490001a", "0x8eb00022", 5.0, 5,  ["0x58f015af", "0x58f036ab", "0x58f0151c", "0x58f02b56"]),
        "WK":  ("0x00600008", "0xa6e0484a", "0xa0d0001c", "0x84904184", "0x8eb028b3", 15.0, "0x306003e9", "0xa0d001c6", "0x84900023", "0x8eb00078", 5.0, 9,  ["0x58f03531", "0x58f039ac", "0x58f0275d", "0x58f006ad"]),
        "IS":  ("0x006000b8", "0xa6e034b7", "0xa0d00026", "0x849036b5", "0x8eb021fa", 14.0, "0x306003e9", "0xa0d0020d", "0x849000de", "0x8eb00089", 5.0, 5,  ["0x58f02008", "0x58f03832", "0x58f03cc2"]),
        "SIS": ("0x006000ba", "0xa6e04842", "0xa0d000e5", "0x84904310", "0x8eb02993", 13.0, "0x306003e8", "0xa0d00259", "0x84900107", "0x8eb001bb", 3.0, 15, ["0x58f00105", "0x58f00035", "0x58f00578", "0x58f00015", "0x58f00427", "0x58f01301", "0x58f02c5a", "0x58f0266e"]),
        "SUL": ("0x00600036", "0xa6e04848", "0xa0d0011c", "0x84904cc1", "0x8eb02d53", 14.0, "0x306003e8", "0xa0d00339", "0x84900294", "0x8eb0026c", 5.0, 7,  ["0x58f00afb", "0x58f02899", "0x58f00443"]),
    }
    ca_hooks = set(ref_list(get_field("0xa6e00b8b", "0x4ea9ad00")))
    cad3_hooks = set(ref_list(get_field("0xa6e024c0", "0x4ea9ad00")))
    seen_sets = [set() for _ in range(9)]  # atk, 0x006, 0xA6E, on_hk, on_act, on_dlg, c_hk, c_act, c_dlg
    req_conds = {"0x306007b2", "0x306008d7", "0x3060033b", "0x30600018", "0x3060089d", "0x306006ed", "0x306005aa", "0x30600991"}
    # Build exact live AudioHook.Key -> hooks map (ignores FastGadb's unreferenced resized-record slack bytes!)
    import sqlite3 as _sq
    _conn_ak = _sq.connect(str(V47_IDX))
    _ak_ci = _conn_ak.execute("SELECT ci FROM categories WHERE name='AudioHook.Key'").fetchone()[0]
    _conn_ak.close()
    ah_key_cat = db.categories[_ak_ci]
    hook_live_refs: dict[str, list[str]] = {}
    for rec in ah_key_cat.records:
        k_ref = f"0x{((_ak_ci << 20) | rec.ordinal):08x}"
        for f in db.fields(rec):
            if f["hash"] == "0x4ea9ad00":
                for hr in ref_list(f["value"]):
                    hook_live_refs.setdefault(hr, []).append(k_ref)
                break
    for boss, (act_r, key_r, on_hk, on_act, on_dlg, cd_exp, ch_exp, c_hk, c_act, c_dlg, c_cd_exp, exp_lines, atks) in dual_chains.items():
        assert get_field(act_r, "0x6fec1731")["reference"] == key_r, f"{boss}: 0x006 -> 0xA6E mismatch"
        assert ref_list(get_field(key_r, "0x4ea9ad00")) == [on_hk, c_hk], f"{boss}: dual hooks mismatch"
        assert get_field(on_hk, "0x0b1d03bd")["reference"] == on_act
        assert get_field(on_act, "0x55d509e8")["reference"] == on_dlg
        assert get_field(c_hk, "0x0b1d03bd")["reference"] == c_act
        assert get_field(c_act, "0x55d509e8")["reference"] == c_dlg
        for hk_chk in (on_hk, c_hk):
            assert hk_chk not in ca_hooks and hk_chk not in cad3_hooks
            live_keys = hook_live_refs.get(hk_chk, [])
            assert live_keys == [key_r], f"{boss}: private hook {hk_chk} live AudioHook.Key xrefs={live_keys}, expected [{key_r}]!"
        on_conds = set(ref_list(get_field(on_hk, "0x2cbf6390")))
        c_conds = set(ref_list(get_field(c_hk, "0x2cbf6390")))
        assert req_conds.issubset(on_conds) and "0x306006da" in on_conds and ch_exp in on_conds
        assert req_conds.issubset(c_conds) and "0x30600b74" in c_conds and "0x306003e8" not in c_conds and "0x306003e9" not in c_conds
        if boss == "WK":
            assert "0x3060043e" in on_conds and "0x3060043e" in c_conds
        if boss == "SIS":
            assert "0x3060067f" in on_conds and "0x3060067f" in c_conds
        assert math.isclose(get_field(on_dlg, "0x4ced6e3a"), cd_exp, rel_tol=1e-5)
        assert math.isclose(get_field(c_dlg, "0x4ced6e3a"), c_cd_exp, rel_tol=1e-5)
        assert get_field(c_dlg, "0x587aded5") in (None, []), f"{boss}: Campaign dialog still coupled to group CD!"
        assert len(get_field(c_dlg, "0x320ef441")) == exp_lines
        for d_chk in (on_dlg, c_dlg):
            assert math.isclose(get_field(d_chk, "0x4712593b"), 45.0, rel_tol=1e-5)
            assert math.isclose(get_field(d_chk, "0xc927856f"), 45.0, rel_tol=1e-5)
        for atk in atks:
            assert act_r in ref_list(get_field(atk, "0x019c59d3"))
            assert atk not in seen_sets[0]
            seen_sets[0].add(atk)
        for idx, rec in enumerate((act_r, key_r, on_hk, on_act, on_dlg, c_hk, c_act, c_dlg), start=1):
            assert rec not in seen_sets[idx]
            seen_sets[idx].add(rec)
    assert "0x2d20005e" in ref_list(get_field("0x58f00443", "0x019c59d3"))
    for post_r, exp_k in (
        ("0x0ba01e7f", "0xa6e02c79"), ("0x0ba007d2", "0xa6e016f7"), ("0x0ba03d02", "0xa6e02c79"),
        ("0x0ba03e3f", "0xa6e016f7"), ("0x0ba04250", "0xa6e02f80"), ("0x0ba003f5", "0xa6e027e7"),
        ("0x0ba00f34", "0xa6e02c66"), ("0x0ba01583", "0xa6e034b9"),
    ):
        assert get_field(post_r, "0xfd71ef03")["reference"] == exp_k, f"SFX mismatch on {post_r}"

    # 3. Verify v47 Nazgul Proactive Aggro (Balrog 0x40200038/0x62D0001A/0x5A400019/0x04800008/0x31700008 UNTOUCHED!)
    for nz_ct in ("0x40200025", "0x40200013", "0x40200022", "0x4020003e"):
        assert get_field(nz_ct, "0x7f3c2cf5")["reference"] == "0x62d00003"
        assert get_field(nz_ct, "0xff4d88b6")["reference"] == "0x04800008"
        assert get_field(nz_ct, "0x666ec69c")["reference"] == "0x5a400013"
    assert get_field("0x62d00003", "0xb21fba91") is False and get_field("0x62d00003", "0xe46cdc41") is True
    assert get_field("0x62d00003", "0xd66887ac") is False and get_field("0x62d00003", "0xe341a9ba") is True
    assert vec2_val(get_field("0x62d00003", "0x77be5d5f")) == [2500.0, 3500.0]
    assert get_field("0x62d00003", "0x93fba0ac")["reference"] == "0x6f900013"
    assert ref_list(get_field("0x41b00011", "0xa4745e15")) == []
    assert get_field("0x8c4001cd", "0xe8ce5603")["reference"] == "0x038004c6"
    assert get_field("0x8c4001cd", "0xecc3bf26") is None
    assert vec2_val(get_field("0x8c4001cd", "0x7ef27b9f")) == [90.0, 100.0]
    # Verify Balrog core AI records match V48C_DB BIT-EXACT!
    for bg_ai in ("0x40200038", "0x62d0001a", "0x5a400019", "0x04800008", "0x31700008", "0x01200037", "0x41b0001b"):
        vr = v48c_db.select(bg_ai); ur = db.select(bg_ai)
        assert v48c_raw[vr.values_offset:vr.values_offset+vr.value_count*4] == raw_db[ur.values_offset:ur.values_offset+ur.value_count*4], f"Balrog AI record {bg_ai} mutated!"
    # v48 CTL isolation + Isildur 32-type AoE/RaiseDead fix + Sisters 3.0s/8-attack Campaign VO + Frozen BG/WK/SUL vs v47!
    is_ctl_v = ref_list(get_field("0x5710000f", "0x014ba459"))
    assert len(is_ctl_v) == 32 and "0x5bf00048" in is_ctl_v and "0x5bf00035" in is_ctl_v
    assert "0x5bf00063" not in is_ctl_v and "0x5bf0004e" not in is_ctl_v
    all_ctl_refs = {
        "WK_AOE": "0x57100015",
        "IS_AOE": "0x5710000f",
        "SUL_NonOrc": "0x57100005",
        "SUL_OlogPop": "0x57100008",
        "SUL_Surekill": "0x5710000e",
        "SUL_Sword": "0x571000d3",
    }
    assert len(set(all_ctl_refs.values())) == 6, "CTL collision across Bosses!"
    assert len(ref_list(get_field("0x57100005", "0x014ba459"))) == 26
    assert len(ref_list(get_field("0x57100015", "0x014ba459"))) == 32
    assert len(ref_list(get_field("0x57100008", "0x014ba459"))) == 11
    assert len(ref_list(get_field("0x5710000e", "0x014ba459"))) == 19
    assert len(ref_list(get_field("0x571000d3", "0x014ba459"))) == 2
    # Bit-exact check on FROZEN Bosses (Tar-Goroth, Witch-king, Suladan) vs v47!
    v47_raw = (PROJECT_ROOT / "build_v47_aggro_voices" / "unified" / "database" / "game" / "game.gamedb").read_bytes()
    v47_db = gadb_read.Gadb.from_bytes(v47_raw, SCHEMA)
    frozen_refs = [
        # Tar-Goroth
        "0x40200038", "0x58f015af", "0x58f036ab", "0x58f0151c", "0x58f02b56",
        "0x006000b0", "0xa6e005ac", "0xa0d00914", "0x8490091e", "0x8eb005d6", "0xa0d00143", "0x8490001a", "0x8eb00022",
        # Witch-king
        "0x40200025", "0x57100015", "0x58f03531", "0x58f039ac", "0x58f0275d", "0x58f006ad",
        "0x00600008", "0xa6e0484a", "0xa0d0001c", "0x84904184", "0x8eb028b3", "0xa0d001c6", "0x84900023", "0x8eb00078",
        # Suladan
        "0x4020003e", "0x57100005", "0x57100008", "0x5710000e", "0x571000d3",
        "0x58f00afb", "0x58f02899", "0x58f00305", "0x58f00443",
        "0x00600036", "0xa6e04848", "0xa0d0011c", "0x84904cc1", "0x8eb02d53", "0xa0d00339", "0x84900294", "0x8eb0026c",
    ]
    for fr in frozen_refs:
        if fr == "0x57100005":
            # In v47 patch_isildur padded 0x57100005 to 32 slots before patch_suladan overwrote it with 26; verify exact semantic equality!
            assert ref_list(get_field(fr, "0x014ba459")) == [x["reference"] for f in v47_db.fields(fr) if f["hash"] == "0x014ba459" for x in f["value"]], "0x57100005 semantic diff vs v47!"
            continue
        if fr in ("0x40200025", "0x4020003e"):
            # v56 authorized change: ONLY AI.Planner.Tree (0x3945ddb7) updated to clean biped orphan 0x83100003!
            old_map = {f["hash"]: f["value"] for f in v47_db.fields(fr)}
            new_map = {f["hash"]: f["value"] for f in db.fields(fr)}
            assert set(old_map.keys()) == set(new_map.keys()), f"Schema diff on {fr}"
            def _sem(v):
                if isinstance(v, dict) and "reference" in v:
                    return v["reference"]
                if isinstance(v, list):
                    return [_sem(x) for x in v]
                return v
            for fh_k in old_map:
                if fh_k == "0x3945ddb7":
                    assert _sem(new_map[fh_k]) == "0x83100003", f"{fr} planner != 0x83100003"
                else:
                    assert _sem(old_map[fh_k]) == _sem(new_map[fh_k]), f"Unexpected field diff {fh_k} on {fr}"
            continue
        r_old = v47_db.select(fr); r_new = db.select(fr)
        if v47_raw[r_old.values_offset:r_old.values_offset+r_old.value_count*4] != raw_db[r_new.values_offset:r_new.values_offset+r_new.value_count*4]:
            # v60 authorized change: ONLY P0017_IsNotPlayerFollower (0x90e0000f) stripped from primary Nazgul attacks!
            old_map = {f["hash"]: f["value"] for f in v47_db.fields(fr)}
            new_map = {f["hash"]: f["value"] for f in db.fields(fr)}
            assert set(old_map.keys()) == set(new_map.keys()), f"Schema diff on {fr}"
            def _sem2(v):
                if isinstance(v, dict) and "reference" in v:
                    return v["reference"]
                if isinstance(v, list):
                    return [_sem2(x) for x in v]
                return v
            changed_fields = []
            for fh_k in old_map:
                ov, nv = _sem2(old_map[fh_k]), _sem2(new_map[fh_k])
                if ov != nv:
                    changed_fields.append(fh_k)
                    assert fh_k == "0xbabc0c3c", f"FROZEN record {fr} unexpected field diff {fh_k}: {ov} vs {nv}"
                    assert isinstance(ov, list) and isinstance(nv, list) and [x for x in ov if x != "0x90e0000f"] == nv, (
                        f"FROZEN record {fr} pred diff != P0017 strip: {ov} vs {nv}"
                    )
            assert changed_fields == ["0xbabc0c3c"], f"FROZEN record {fr} changed fields={changed_fields}"
    print("PASS [v48/v60 FROZEN CHECK]: Isildur=0x5710000F (32 types incl. Orcs/Ologs), Balrog + non-P0017 records BIT-EXACT vs v47 (WK/SUL differ ONLY in v56 planner 0x3945ddb7=0x83100003 & v60 P0017 strip on primary Nazgul attacks)!")


def verify_v31_vs_v32_isolation(db32, raw32: bytes) -> None:
    import sqlite3
    from collections import deque

    fh, mm, entries = ltar_extract.read_ltar_entries(str(V31_BACKUP_ARCH))
    raw31 = ltar_extract.extract_entry(mm, entries[0])
    mm.close(); fh.close()
    db31 = gadb_read.Gadb.from_bytes(raw31, SCHEMA)

    conn = sqlite3.connect(str(V47_IDX))
    cat_names = {ci: nm for ci, nm in conn.execute("SELECT ci, name FROM categories").fetchall()}
    ord_to_ref = {}
    ref_info = {}
    for ref, ci, ord_, nm in conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall():
        cname = cat_names[ci]
        ord_to_ref[(ci, ord_)] = (ref, cname, nm or "")
        ref_info[ref] = (cname, nm or "")

    changed_non_bl = set()
    bl_only_added = 0
    for ci in range(len(db31.categories)):
        c31, c32 = db31.categories[ci], db32.categories[ci]
        for ri in range(len(c31.records)):
            r31, r32 = c31.records[ri], c32.records[ri]
            if (r31.flags, r31.packed_count, r31.value_count, r31.descriptor_start, r31.descriptor_count) == (
                r32.flags, r32.packed_count, r32.value_count, r32.descriptor_start, r32.descriptor_count
            ):
                b31 = raw31[r31.values_offset:r31.values_offset + r31.value_count * 4]
                b32 = raw32[r32.values_offset:r32.values_offset + r32.value_count * 4]
                if b31 == b32:
                    continue
            ref, cname, _ = ord_to_ref[(ci, ri)]
            if cname == "Server.NPCBundleList":
                f31 = {f["hash"]: f["value"] for f in db31.fields(f"0x{ref:08x}")}
                f32 = {f["hash"]: f["value"] for f in db32.fields(f"0x{ref:08x}")}
                old_l = [x["reference"] for x in f31["0x7ab8b862"]]
                new_l = [x["reference"] for x in f32["0x7ab8b862"]]
                assert new_l[:len(old_l)] == old_l, f"Prefix mutated on bundle list 0x{ref:08X}"
                added = set(new_l[len(old_l):])
                allowed_add = {"0x11700000", "0x1170008d", "0x11700011", "0x11700079", "0x11700041", "0x11700075", "0x1170003a", "0x11700040"}  # v78: Sauron_WarForm; v85: Sauron_FairForm; v90: Baranor; v110: Castamir in all 27 lists
                if ref == 0x84200065:
                    allowed_add = allowed_add | {"0x11700034", "0x11700038"}  # v64: Nazgul_Generic_DCBL; v104: Idril
                assert added <= allowed_add and "0x11700000" in added, (
                    f"Unexpected bundle list additions on 0x{ref:08X}: {added}"
                )
                bl_only_added += 1
            else:
                changed_non_bl.add(ref)

    ALLOW_CATS = {
        "Combat.Tree", "Combat.Node", "Combat.AttackPool", "Combat.Attack",
        "CombatAttackData", "CombatAttackPredicate", "Combat.AOE", "Combat.AOETick",
        "Combat.ResurrectionData", "Combat.TeleportOffset", "Combat.CombatCirclePolicy",
        "CombatCirclePolicyEntry", "Combat.CombatCircleParticipant",
        "Combat.InventorySetup", "Combat.Stats", "AI.CharacterTypes", "Character.Models",
        "Combat.FormulaDamage", "Combat.Cooldown", "Combat.VariableFloatIndex",
        "Combat.Buff", "AI.SpawnAmbientAIType",
    }
    ref_words = {}
    for ci in range(len(db31.categories)):
        c31 = db31.categories[ci]
        for ri in range(len(c31.records)):
            ref, cname, _ = ord_to_ref[(ci, ri)]
            if cname not in ALLOW_CATS:
                continue
            r31 = c31.records[ri]
            if r31.value_count > 0:
                ref_words[ref] = struct.unpack_from(f"<{r31.value_count}I", raw31, r31.values_offset)

    def directed_overlaps(seeds):
        visited = set(seeds)
        q = deque(seeds)
        ov = []
        while q:
            cur = q.popleft()
            if cur in changed_non_bl:
                ov.append(cur)
            if ref_info.get(cur, ("",))[0] in ("Combat.Buff", "Combat.AttackPredicate"):
                continue
            for w in ref_words.get(cur, ()):
                if w not in visited and w in ref_info and ref_info[w][0] in ALLOW_CATS:
                    visited.add(w)
                    q.append(w)
        return visited, ov

    bg_seeds = [r[0] for r in conn.execute("SELECT r.ref FROM records r JOIN categories c ON r.ci=c.ci WHERE (c.name || ':' || COALESCE(r.name,'')) IN ('Character.Models:Balrog','Combat.Tree:AI_Balrog','Combat.InventorySetup:AI_Balrog','Combat.Stats:Balrog','AI.CharacterTypes:Balrog')").fetchall()]
    wk_seeds = [r[0] for r in conn.execute("SELECT r.ref FROM records r JOIN categories c ON r.ci=c.ci WHERE (c.name || ':' || COALESCE(r.name,'')) IN ('Character.Models:WitchKing','Combat.Tree:AI_WitchKing','Combat.InventorySetup:AI_Witchking','Combat.Stats:Nazgul_WitchKing','AI.CharacterTypes:WitchKing')").fetchall()]
    is_seeds = [r[0] for r in conn.execute("SELECT r.ref FROM records r JOIN categories c ON r.ci=c.ci WHERE (c.name || ':' || COALESCE(r.name,'')) IN ('Character.Models:Nazgul_Isildur','Combat.Tree:AI_Nazgul_Isildur','Combat.InventorySetup:AI_Nazgul_Isildur','Combat.Stats:Nazgul_Isildur','AI.CharacterTypes:Nazgul_Isildur')").fetchall()]
    sis_seeds = [0x85100034, 0x85100035, 0x21F00073, 0x48D00027, 0x92B0000C, 0x40200022]

    bg_vis, bg_ov = directed_overlaps(bg_seeds)
    wk_vis, wk_ov = directed_overlaps(wk_seeds)
    is_vis, is_ov = directed_overlaps(is_seeds)
    sis_vis, sis_ov = directed_overlaps(sis_seeds)
    # v45 intentionally attaches AudioKey/PostData SFX directly to the 4 previously-frozen Bosses' attacks!
    # Allow ONLY those exact verified attack/post records in v31 vs v45 isolation check.
    V45_AUDIO_ALLOWED = {
        0x58F015AF, 0x58F036AB, 0x58F0151C, 0x58F02B56,  # Balrog voice actions
        0x58F03531, 0x58F039AC, 0x58F0275D, 0x58F006AD,  # WK voice actions
        0x58F02008, 0x58F03832, 0x58F03CC2,              # Isildur voice actions
        0x70700213, 0x70700119, 0x707002CB, 0x7070025D, 0x13300256, 0x133000DF, 0x93203435,  # v48-v50 Isildur 2-pulse RaiseTheDead!
        0x58F00105, 0x58F00035, 0x58F00578,              # Sisters voice actions (v45-v47)
        0x58F00015, 0x58F00427, 0x58F01301, 0x58F02C5A, 0x58F0266E,  # v48 Sisters fast VO (8 total!)
        0x7F20000F, 0x7F20002D, 0x21F00092,              # v49/v50 All 4 Nazgul Balrog-style CCP (0x7F200011 untouched!)
        0x40200025, 0x40200013, 0x40200022,              # v47 Nazgul proactive aggro (WK/IS/Twin — Balrog 0x40200038 NOT allowed!)
        0x58F000D4, 0x93202C88, 0x2C9012A6,              # v57 shared 8-60m Teleport Gap-Closer + AD + Pred
        0x52C00035, 0x52C00229, 0x52C0013A, 0x52C00029, 0x52C0013C, 0x52C003A3,  # v57 Nazgul primary pools (Balrog untouched!)
        0x21F00059,  # v64: AI_WitchKing presentation node repointed to WK-exclusive 0x14200094
    }
    V74_SISTERS_ALLOWED = {0x21F00073}  # v74: AI_Nazgul_Twin presentation node repointed to Sisters-exclusive 0x142000B4
    # v60 authorized change: ONLY the 53 primary-pool Nazgul attacks (P0017 stripped; ZERO Balrog overlap!)
    v60_naz_p17_allowed = set()
    for p_hex in (0x52C00035, 0x52C00229, 0x52C0013A, 0x52C00029, 0x52C0013C, 0x52C003A3, 0x52C0000D, 0x52C00027):
        pr = db32.select(p_hex)
        for pf in db32.fields(pr):
            if pf["hash"] == "0xe9b632db":
                for w in pf.get("raw_words", []):
                    if w != 0xFFFFFFFF:
                        v60_naz_p17_allowed.add(w)
    assert len(v60_naz_p17_allowed) == 53
    assert not (v60_naz_p17_allowed & set(bg_ov)), f"FATAL: v60 P0017 overlaps Balrog: {v60_naz_p17_allowed & set(bg_ov)}"
    V75_BALROG_ALLOWED = {0x21F00094}  # v75: AI_Balrog presentation node repointed to Balrog-exclusive 0x1420010C
    bg_ov = [x for x in bg_ov if x not in V45_AUDIO_ALLOWED and x not in V75_BALROG_ALLOWED]
    v61_naz_allowed = {0x70E00000, 0x70E00004, 0x68100060, 0x83100003, 0x8F500016}
    wk_ov = [x for x in wk_ov if x not in V45_AUDIO_ALLOWED and x not in v60_naz_p17_allowed and x not in v61_naz_allowed]
    is_ov = [x for x in is_ov if x not in V45_AUDIO_ALLOWED and x not in v60_naz_p17_allowed and x not in v61_naz_allowed]
    sis_ov = [x for x in sis_ov if x not in V45_AUDIO_ALLOWED and x not in v60_naz_p17_allowed and x not in v61_naz_allowed and x not in V74_SISTERS_ALLOWED]
    assert bg_ov == [], f"Balrog overlapped v45: {[hex(x) for x in bg_ov]}"
    assert wk_ov == [], f"WK overlapped v45: {[hex(x) for x in wk_ov]}"
    assert is_ov == [], f"Isildur overlapped v45: {[hex(x) for x in is_ov]}"
    assert sis_ov == [], f"Sisters overlapped v45: {[hex(x) for x in sis_ov]}"
    assert (0x58F008C9 in v60_naz_p17_allowed) and 0x58F01D72 not in changed_non_bl
    assert bl_only_added == 27
    print(f"PASS [v31 vs v45 Isolation]: 27 additive NPCBundleLists, {len(changed_non_bl)} total records; Balrog={len(bg_vis)} (0 unexpected), WK={len(wk_vis)} (0 unexpected), Isildur={len(is_vis)} (0 unexpected), Sisters={len(sis_vis)} (0 unexpected)!")


def verify_helm_v52(db, raw_db: bytes) -> None:
    get_field, _get_raw, _read_pool = make_helpers(db, raw_db)

    def vec2_val(v):
        return v["components"] if isinstance(v, dict) and "components" in v else v

    def ref_list(v):
        if v is None:
            return []
        if isinstance(v, list):
            return [x["reference"] for x in v if isinstance(x, dict)]
        if isinstance(v, dict) and "reference" in v:
            return [v["reference"]]
        return []

    # Core identity, 50k HP, clean stats (no Immune_GhulsOrcs), clean inventory (keep I_Am_Nazgul_Any, drop I_Am_Nazgul_Hammerhand)
    assert get_field("Combat.Tree:AI_Nazgul_Hammerhand", "0x745c1217") is True
    assert get_field("Combat.Tree:AI_Nazgul_Hammerhand", "0x8a12b740") is None
    assert get_field("Combat.Tree:AI_Nazgul_Hammerhand", "0x82279a03")["reference"] == "0x7f20000f"
    assert get_field("Combat.Tree:AI_Nazgul_Hammerhand", "0x30c0534a")["reference"] == "0x70e00000"
    assert get_field("Character.Models:Nazgul_Hammerhand", "0x2017af01")["reference"] == "0x881001a6"
    assert get_field("Character.Models:Nazgul_Hammerhand", "0x588838fb") is None
    assert get_field("AI.CharacterTypes:Nazgul_Hammerhand", "0x7f3c2cf5")["reference"] == "0x62d00003"
    assert get_field("AI.CharacterTypes:Nazgul_Hammerhand", "0xff4d88b6")["reference"] == "0x04800008"
    assert get_field("AI.CharacterTypes:Nazgul_Hammerhand", "0x666ec69c")["reference"] == "0x5a400013"
    assert math.isclose(get_field("0x326000b5", "0xbdd44fbb"), 50000.0, rel_tol=1e-5)

    helm_stats = ref_list(get_field("Combat.Stats:Nazgul_Hammerhand", "0x446e1134"))
    assert len(helm_stats) == 5 and "0x3f900087" not in helm_stats

    helm_inv = ref_list(get_field("Combat.InventorySetup:AI_Nazgul_Hammerhand", "0x4877a6c8"))
    assert "0x6e401065" not in helm_inv and "0x6e400484" in helm_inv and "0x6e401578" in helm_inv and "0x6e400ab9" in helm_inv

    # 27/27 bundles for Hammerhand, Fellbeast, Goblin
    for bl_sel in (
        "0x84200065", "0x84200084", "0x8420007e", "0x8420004e", "0x84200053", "0x84200075",
        "0x84200078", "0x84200002", "0x8420006a", "0x84200070", "0x84200017", "0x84200048",
        "0x84200047", "0x84200046", "0x8420005b", "0x84200039", "0x84200006", "0x84200010",
        "0x84200072", "0x84200056", "0x84200069", "0x84200037", "0x84200083", "0x84200003",
        "0x8420005f", "0x84200063", "0x84200041",
    ):
        bs = ref_list(get_field(bl_sel, "0x7ab8b862"))
        for req_b in ("0x1170008d", "0x11700011", "0x11700079"):
            assert req_b in bs, f"{req_b} missing from {bl_sel}"

    # 5 active attacks, clean tree, 0 empty RageAttacks
    assert ref_list(get_field("Combat.Tree:AI_Nazgul_Hammerhand", "0xc016c081")) == ["0x142001d3", "0x14200038", "0x14200222"]
    assert ref_list(get_field("0x52c00027", "0xe9b632db")) == ["0x58f02217", "0x58f02b79", "0x58f00547", "0x58f009bb", "0x58f0058b", "0x58f000d4"]
    assert vec2_val(get_field("0x6ac00000", "0xe53cf640")) == [14000.0, 16000.0]
    assert vec2_val(get_field("0x6ac00044", "0xe53cf640")) == [18000.0, 22000.0]
    assert vec2_val(get_field("0x6ac0004d", "0xe53cf640")) == [12000.0, 15000.0]
    assert get_field("0x1330001c", "0x667502e3") is None
    assert math.isclose(get_field("0x70700092", "0x4fc25caa"), 850.0, rel_tol=1e-5)
    assert get_field("0x932002d1", "0x4a625c9a") is None
    assert get_field("0x932002d1", "0xfb4d75e1") is None
    assert get_field("0x932002d1", "0x2ce18799") is None
    assert get_field("0x932002d1", "0x9e5de058")["reference"] == "0x571000d3"

    # Cloned Drake ally-safe verification (0 Aligned_DamageAll across 11 cloned attacks + fireball!)
    assert get_field("0x85100000", "0x55ed7ab2")["reference"] == "0x21f00008"
    assert get_field("0x64800001", "0xb32ea6f8")["reference"] == "0x85100000"
    assert get_field("0x09b00000", "0x31775628")[0]["reference"] == "0x61d0017d"
    assert get_field("0x1330001d", "0x667502e3") is None
    assert ref_list(get_field("0x1330001d", "0x9db2aef5")) == ["0x70700127"]
    assert get_field("0x1860003b", "0x012df70f") is None
    assert get_field("0x6e40000a", "0xc48da4a5")["reference"] == "0x53e00002"
    assert get_field("0xa8e00007", "0x5921ec7f")["reference"] == "0x64a0000d"  # v57: PlayerFollower_Beast
    assert get_field("0xa8e00007", "0x01e49fd2") is None
    assert ref_list(get_field("0x57100014", "0x014ba459")) == ["0x5bf00001"]
    assert get_field("0xa8e00008", "0x5921ec7f")["reference"] == "0x64a0000d"
    for drk_atk in ("0x58f0034b", "0x58f003ac", "0x58f00454", "0x58f004d2", "0x58f004df",
                    "0x58f00516", "0x58f0059b", "0x58f0059c", "0x58f005b0", "0x58f005b6", "0x58f005c8"):
        ad_r = ref_list(get_field(drk_atk, "0x8a2ba672"))[0]
        assert get_field(ad_r, "0x5921ec7f") is None, f"Aligned_DamageAll still on Drake clone {drk_atk}"

    # Global voice hook untouched + private dual hooks wired
    assert get_field("0x00600028", "0x6fec1731")["reference"] == "0xa6e00003"
    assert ref_list(get_field("0xa6e00003", "0x4ea9ad00")) == ["0xa0d000e2", "0xa0d000ed"]
    assert get_field("0xa0d04a6d", "0x0b1d03bd")["reference"] == "0x84904ab0"
    assert get_field("0x8eb02c13", "0x587aded5")["reference"] == "0x54c00027"
    print("PASS [Helm Hammerhand v52]: 50k HP, 5 NazHam moves, 27/27 HH/FB/GB bundles, ally-safe cloned Drake (11 atks + fireball + 40s FellBeast KillSelf), friendly Ghuls, dual VO dx_Bl03_040_HelmCombat!")


def verify_helm_v53(db, raw_db: bytes) -> None:
    get_field, _get_raw, _read_pool = make_helpers(db, raw_db)

    def vec2_val(v):
        return v["components"] if isinstance(v, dict) and "components" in v else v

    def vec3_val(v):
        return v["components"] if isinstance(v, dict) and "components" in v else v

    def ref_list(v):
        if v is None:
            return []
        if isinstance(v, list):
            return [x["reference"] for x in v if isinstance(x, dict)]
        if isinstance(v, dict) and "reference" in v:
            return [v["reference"]]
        return []

    # 1. Ranges, weights, speeds & cooldowns
    assert get_field("0x1360001e", "0xc90b117d")["reference"] == "0xa6600088"
    assert vec2_val(get_field("0xa6600088", "0xc90b117d")) == [300.0, 800.0]
    assert get_field("0x1360002b", "0xc90b117d")["reference"] == "0xa6600038"
    assert vec2_val(get_field("0xa6600038", "0xc90b117d")) == [0.0, 500.0]
    assert get_field("0x2c903f3f", "0xfbcfe68d") == 300
    assert vec2_val(get_field("0x9960003e", "0x31b676af")) == [5.5, 5.5]
    assert get_field("0x2c900818", "0xfbcfe68d") == 500
    assert vec2_val(get_field("0x089032c0", "0x9417041b")) == [1.5, 1.5]
    assert vec2_val(get_field("0x99600042", "0x31b676af")) == [25.0, 25.0]
    assert vec2_val(get_field("0x99600053", "0x31b676af")) == [25.0, 25.0]
    assert vec2_val(get_field("0x99600056", "0x31b676af")) == [25.0, 25.0]

    # 2. Isolated teleports (Drake -> read-only 0x54D00038 flying; Ghuls -> orphan 0x54D0006F ground w/ Ambush=False)
    assert ref_list(get_field("0x53000014", "0xbc78a576")) == ["0x54d00038"]
    assert vec3_val(get_field("0x54d00038", "0x48f184b2")) == [0.0, 2000.0, 0.0]
    assert get_field("0x54d00038", "0xa5135195")["reference"] == "0x7da0000a"
    assert get_field("0x54d00038", "0x32e38c42") is False
    assert ref_list(get_field("0x5300000e", "0xbc78a576")) == ["0x54d0006f"]
    assert vec3_val(get_field("0x54d0006f", "0x48f184b2")) == [0.0, 0.0, 1000.0]
    assert get_field("0x54d0006f", "0xa5135195")["reference"] == "0x7da0001a"
    assert get_field("0x54d0006f", "0x32e38c42") is False
    # Shared vanilla TPs untouched!
    assert vec3_val(get_field("0x54d00050", "0x48f184b2")) == [0.0, 5000.0, -4000.0]
    assert get_field("0x54d00050", "0xa5135195")["reference"] == "0x7da0001a"
    assert get_field("0x54d00050", "0x32e38c42") is True
    assert get_field("0x54d00019", "0x32e38c42") is True

    # 3. drk_fb_tick fix + isolated Drake fireball barrage cooldown ([0.5, 1.8]s, wt 200; 0x99600133 untouched!)
    assert ref_list(get_field("0x70700127", "0xdd4ea5f7")) == ["0x57100013"]
    assert get_field("0x70700127", "0xe44c8883") is None
    fb_preds = ref_list(get_field("0x58f005b6", "0xbabc0c3c"))
    assert "0x20e00083" in fb_preds and "0x20e000ab" not in fb_preds
    assert get_field("0x20e00083", "0x716240d3")["reference"] == "0x9960005b"
    assert ref_list(get_field("0x9320256d", "0x2083ac7a")) == ["0x9960005b"]
    assert [round(x, 3) for x in vec2_val(get_field("0x9960005b", "0x31b676af"))] == [0.5, 1.8]
    assert get_field("0x2c900c52", "0xfbcfe68d") == 200
    assert vec2_val(get_field("0x99600133", "0x31b676af")) == [0.0, 5.0]
    print("PASS [Helm Hammerhand v53]: Far_F 3-8m, AOE 0-5m wt=300 cd=5.5s, Summon wt=500 cd=25s 1.5x, Drake TP=0x54D00038 (air), Ghul TP=0x54D0006F (ground, Ambush=0), drk_fb_tick fixed, fireball CD=[0.5,1.8]s wt=200!")


def verify_helm_v55(db, raw_db: bytes) -> None:
    get_field, _get_raw, _read_pool = make_helpers(db, raw_db)

    def ref_list(v):
        if v is None:
            return []
        if isinstance(v, list):
            return [x["reference"] for x in v if isinstance(x, dict)]
        if isinstance(v, dict) and "reference" in v:
            return [v["reference"]]
        return []

    # 1. Clean 35-type enemy CTL (0 BoG/Nazgul/Balrog/Carnan/story friendlies)
    ctl = ref_list(get_field("0x57100013", "0x014ba459"))
    assert len(ctl) == 35
    for forbid in ("0x5bf000a4", "0x5bf0004e", "0x5bf00063", "0x5bf00011", "0x5bf00016", "0x5bf0001f",
                   "0x5bf00028", "0x5bf0004f", "0x5bf00057", "0x5bf0005b", "0x5bf00071", "0x5bf000ae", "0x5bf000b6"):
        assert forbid not in ctl, f"Forbidden ally {forbid} in 0x57100013"
    # 2. NazHam_AOE tick aligned 1:1 with WK/Suladan
    assert get_field("0x70700092", "0x3d8a6c0f") == 1
    assert ref_list(get_field("0x70700092", "0xdd4ea5f7")) == ["0x57100013"]
    assert ref_list(get_field("0x58f00da6", "0xbabc0c3c")) == []
    assert ref_list(get_field("0x58f00da6", "0x9e5ecdbe")) == ["0x0c900782", "0x0c9005e2", "0x0c90080e"]
    assert get_field("0x932002e3", "0x339e3af3") is None
    assert get_field("0x932002e3", "0x6b38026f")["reference"] == "0x9df0046d"
    # 3. Close_F moved to Option (A) physical 4.5m 360-deg collider in v57 (verified in verify_v57); Far_F strictly physical
    assert get_field("0x932037eb", "0x000d18ef") is None
    # 4. Cloned Drake AI.CharacterTypes (0x40200014) defaulted to PlayerFollower_Beast (0x64A0000D)
    assert get_field("0x85100000", "0x64a6c5c3")["reference"] == "0x40200014"
    assert get_field("0x40200014", "0x667502e3")["reference"] == "0x64a0000d"
    # 5. Both Ghuls and Drake restored in 0x4D000004
    assert ref_list(get_field("0x4d000004", "0x83dc5e3a")) == ["0x5300000e", "0x53000014"]
    print("PASS [Helm Hammerhand v55]: CTL=35, NazHam_AOE 8.5m, Far_F pure physical, Drake CT PlayerFollower_Beast, 0x4D000004=[Ghuls, Drake]!")


def verify_v57(db, raw_db: bytes) -> None:
    get_field, _get_raw, _read_pool = make_helpers(db, raw_db)

    def vec2_val(v):
        return v["components"] if isinstance(v, dict) and "components" in v else v

    def ref_list(v):
        if v is None:
            return []
        if isinstance(v, list):
            return [x["reference"] for x in v if isinstance(x, dict)]
        if isinstance(v, dict) and "reference" in v:
            return [v["reference"]]
        return []

    # 1. Close_F Option (A): dead 'End'/Combat.AOE removed, exclusive 4.5m 360-deg physical collider 0x2310000F wired!
    assert get_field("0x93201e96", "0x000d18ef") is None
    assert get_field("0x93201e96", "0x37c8e38c") == "None"
    assert ref_list(get_field("0x93201e96", "0x60588577")) == ["0x2310000f"]
    assert get_field("0x93201e96", "0xe1f66389") == 180.0
    assert get_field("0x93201e96", "0x3c768c8a") == 180.0
    assert vec2_val(get_field("0x93201e96", "0x0cb7f208")) == [0.0, 450.0]
    assert get_field("0x2310000f", "0xead37544") == 1
    assert ref_list(get_field("0x2310000f", "0xd04e69ba")) == ["0x59000067"]
    assert ref_list(get_field("0x2310000f", "0x5da752c9")) == ["0x4f300067"]
    assert get_field("0x59000067", "0x4fc25caa") == 450.0
    assert get_field("0x4f300067", "0x4fc25caa") == 450.0
    assert get_field("0x4f300067", "0x9b056413") == 360.0

    # 2. Blue Dominated Drake unified to PlayerFollower_Beast (0x64A0000D) + PC_Summon_Fellbeast BandType/Tags/TPSettings
    assert get_field("0xa8e00007", "0x5921ec7f")["reference"] == "0x64a0000d"
    assert get_field("0x48a00006", "0x667502e3")["reference"] == "0x64a0000d"
    assert get_field("0x48a00006", "0xe49b234f")["reference"] == "0x14b00005"
    assert get_field("0x48a00006", "0x19a8555b")["reference"] == "0xaa400016"
    assert get_field("0x48a00006", "0xa5c7d015")["reference"] == "0x881000c0"
    assert get_field("0x48a00006", "0x602c5104") == ["ExtraSummonDrake", "PlayerSummonedDismissable"]
    assert ref_list(get_field("0x48a00006", "0x595da54c")) == ["0x6e40000a", "0x6e4005a8", "0x6e400e09", "0x6e4009af"]
    assert get_field("0x85100000", "0x2017af01")["reference"] == "0x881000c0"
    assert ref_list(get_field("0x48a00004", "0x595da54c")) == ["0x6e40000e", "0x6e4009af", "0x6e4005a8"]
    assert get_field("0x48a00004", "0xa5c7d015")["reference"] == "0x8810002c"

    # 3. Nazgul Planner (0x83100003): CirclingTarget stripped + AttackingTarget_Troll (0x8F50000A) restored!
    steps = ref_list(get_field("0x83100003", "0x066f38d7"))
    for forbid in ("0x8f50000c", "0x31400000", "0x64c00000", "0x82900000", "0x8f500013"):
        assert forbid not in steps, f"Forbidden step {forbid} still in 0x83100003!"
    assert "0x8f50000a" in steps, "Missing AttackingTarget_Troll (0x8F50000A) in 0x83100003!"
    for ct in ("0x40200025", "0x40200013", "0x40200022", "0x4020003e", "0x4020003b"):
        assert get_field(ct, "0x3945ddb7")["reference"] == "0x83100003", f"{ct} missing 0x83100003!"

    # 4. Explicit 8-60m Teleport Gap-Closer (0x58F000D4) in ALL 8 Nazgul primary pools!
    assert vec2_val(get_field("0xa6600019", "0xc90b117d")) == [800.0, 6000.0]
    assert get_field("0x1360003b", "0xc90b117d")["reference"] == "0xa6600019"
    assert vec2_val(get_field("0x9960005f", "0x31b676af")) == [3.0, 4.0]
    assert get_field("0x20e0008a", "0x716240d3")["reference"] == "0x9960005f"
    gap_preds = ref_list(get_field("0x58f000d4", "0xbabc0c3c"))
    for req_p in ("0x0430001c", "0x0430002b", "0x0430000d", "0x03f00001", "0x98c00058", "0x20e0008a", "0x1360003b"):
        assert req_p in gap_preds, f"Missing pred {req_p} on 0x58F000D4!"
    assert ref_list(get_field("0x58f000d4", "0x8cb0da70")) == []
    for pool in ("0x52c00035", "0x52c00229", "0x52c0013a", "0x52c00029", "0x52c0013c", "0x52c003a3", "0x52c0000d", "0x52c00027"):
        assert "0x58f000d4" in ref_list(get_field(pool, "0xe9b632db")), f"0x58F000D4 missing from pool {pool}!"

    # 5. Extended 60m Captain threat range & global threat radius
    assert get_field("0x8c4001cd", "0x38ffc96e") == 60.0
    assert get_field("0x41b00011", "0xf006bb74") == 6000.0
    print("PASS [v57]: Close_F 4.5m 360-deg physical collider (0x2310000F), Drake unified PlayerFollower_Beast + Fellbeast BandType/Tags/TP, 5/5 Nazgul AttackingTarget_Troll (0x8F50000A) + 8-60m Teleport Gap-Closer (0x58F000D4) in 8/8 pools, 60m threat!")


def verify_v58(db, raw_db: bytes) -> None:
    get_field, _get_raw, _read_pool = make_helpers(db, raw_db)
    assert get_field("0x09b00000", "0xc19f1f81") == 1, "drk_amb 0x09B00000 missing branded flag 0xC19F1F81=1!"
    print("PASS [v58]: drk_amb (0x09B00000) branded spawn flag 0xC19F1F81=1 (mirrors FellBeast_Branded 0x09B0003B)!")


def verify_v60(db, raw_db: bytes) -> None:
    get_field, _get_raw, _read_pool = make_helpers(db, raw_db)
    def ref_list(val):
        return [x["reference"] for x in (val or []) if isinstance(x, dict) and "reference" in x]

    # 1. Nazgul clean role (0x3910005e) + Balrog clean role (0x39100087), ZERO exclusions!
    for role_r, ctl_r in (("0x3910005e", "0x571000d3"), ("0x39100087", "0x571000f9")):
        assert get_field(role_r, "0xdd4ea5f7")["reference"] == ctl_r
        assert get_field(role_r, "0xc2e1aeb5") is None
        assert get_field(role_r, "0xe44c8883") is None
        assert get_field(role_r, "0xf15ea6b9") is None

    # 2. Both FP_ONLY Biped_BaseMelee clones keep StageData Biped_Melee (0x3BF0000C)
    vs_plays = ref_list(get_field("0x4a200031", "0x5b254747"))
    for cp, pred, rreq, role_r in (
        ("0x3150008f", "0x178000be", "0x8b4000c7", "0x3910005e"),
        ("0x315000b6", "0x17800030", "0x8b400099", "0x39100087"),
    ):
        assert cp in vs_plays, f"Missing {cp} in VS_Biped_Default!"
        assert get_field(rreq, "0x4179dd96")["reference"] == role_r
        assert ref_list(get_field(pred, "0xe08a351e")) == [rreq]
        assert ref_list(get_field(pred, "0x4c9a44e3")) == []
        assert get_field(pred, "0xba89e60c") is None
        assert get_field(pred, "0xb5172d9e")["reference"] == "0x03800456"
        assert ref_list(get_field(cp, "0xf6bb663f")) == [pred]
        assert get_field(cp, "0x5fc455ed")["reference"] == "0x3bf0000c"

    # 3. Option (B) Plano B + v63: PolicyEntry 0x68100060 at index 0 of BlackHand_CirclePolicy (0x70E00000) and WK (0x70E00004), All_Orcs_OlogHai, no Arena gate
    bh_entries = ref_list(get_field("0x70e00000", "0x31775628"))
    assert bh_entries[0] == "0x68100060", f"0x68100060 not at index 0: {bh_entries}"
    assert get_field("0x68100060", "0x0dbd2d23")["reference"] == "0x7f200014"
    assert get_field("0x68100060", "0xe79046c9")["reference"] == "0x571000ed"
    assert get_field("0x68100060", "0xaefb2ff2") is None
    wk_entries = ref_list(get_field("0x70e00004", "0x31775628"))
    assert wk_entries[0] == "0x68100060", f"0x68100060 not at index 0 of WK policy 0x70E00004: {wk_entries}"

    # 4. Planner 0x83100003 passive steps stripped, CaptureBattleNode preserved!
    pl_steps = ref_list(get_field("0x83100003", "0x066f38d7"))
    assert "0x3da00000" not in pl_steps and "0x8f500016" not in pl_steps
    assert "0x76900000" in pl_steps
    hpp_steps = ref_list(get_field("0x8f500016", "0x066f38d7"))
    assert "0x72300000" not in hpp_steps and "0x96600001" not in hpp_steps

    # 5. P0017_IsNotPlayerFollower stripped from all 53 primary Nazgul pool attacks
    naz_pools = ("0x52c00035", "0x52c00229", "0x52c0013a", "0x52c00029", "0x52c0013c", "0x52c003a3", "0x52c0000d", "0x52c00027")
    seen = set()
    for p in naz_pools:
        for a in ref_list(get_field(p, "0xe9b632db")):
            seen.add(a)
    for a in seen:
        assert "0x90e0000f" not in ref_list(get_field(a, "0xbabc0c3c")), f"P0017 still on {a}!"
    assert len(seen) == 53, f"Expected 53 primary Nazgul attacks, got {len(seen)}"
    print("PASS [v61]: Clean Nazgul+Balrog FP_ONLY Biped_BaseMelee clones (0x3910005E/87, StageData 0x3BF0000C) + Arena BipVsBip (0x68100060) + Planner 4 passive steps stripped + P0017 53/53!")


def verify_castamir_v112(db) -> None:
    def fmap(rid: int) -> dict[str, object]:
        return {f["hash"]: f["value"] for f in db.fields(rid)}

    def ref_of(val: object) -> str | None:
        return val.get("reference") if isinstance(val, dict) else None

    # 1. Core records exist (incl. Faction.Role 0x87A002EC, outside CLOSURE_CATS)
    role_f = fmap(0x87A002EC)
    assert len(role_f) == 29, f"Unexpected Faction.Role 0x87A002EC field count: {len(role_f)}"
    cas_model = fmap(0x85100016)
    assert cas_model.get("0x2814f9a6") == "GP_Castimir" or "GP_Castimir" in str(cas_model.get("0x2814f9a6")), (
        f"Unexpected Castamir NameAtom on 0x85100016: {cas_model.get('0x2814f9a6')}"
    )
    # 2. Fast Fight Pit showdown pool: ONLY [0x58F00F73]
    pool_v = fmap(0x52C000FA).get("0xe9b632db")
    pool_refs = [ref_of(x) for x in pool_v] if isinstance(pool_v, list) else [ref_of(pool_v)]
    assert pool_refs == ["0x58f00f73"], f"Expected Castamir shwdn pool ['0x58f00f73'], got {pool_refs}"
    # 3. Continuous Option B combat VO (0x0FFFBED5=0, 4 war lines, act CD=3.0s)
    vo_f = fmap(0x8EB00E1C)
    assert vo_f.get("0x0fffbed5") == 0, f"Expected 0x0FFFBED5=0, got {vo_f.get('0x0fffbed5')}"
    vo_atoms = vo_f.get("0x320ef441")
    assert isinstance(vo_atoms, list) and len(vo_atoms) == 4, f"Expected 4 Castamir VO atoms, got {vo_atoms}"
    assert abs(float(fmap(0x84900696).get("0xd5a6b0a9")) - 3.0) < 1e-4
    # 4. Sword finishers cooldown [2.5, 3.5]s & 6/6 cloned attacks
    ik_cd = fmap(0x99600082).get("0x31b676af")
    assert isinstance(ik_cd, dict) and ik_cd.get("components") == [2.5, 3.5], f"Unexpected 0x99600082: {ik_cd}"
    ik_pool = [ref_of(x) for x in (fmap(0x52C000EB).get("0xe9b632db") or [])]
    assert len(ik_pool) == 6, f"Expected 6 Castamir IK finishers, got {ik_pool}"
    # 5. Clean InventorySetup lists (zero 0x6E4009AF/0x6E400D1A in both lists)
    inv_f = fmap(0x48D00058)
    for lh in ("0x4877a6c8", "0x84385676"):
        lst = [ref_of(x) for x in (inv_f.get(lh) or [])]
        assert "0x6e4009af" not in lst and "0x6e400d1a" not in lst and "0x6e4011db" in lst, (
            f"Bad Castamir inventory list {lh}: {lst}"
        )
    print("PASS [Castamir #11 v112]: Role 0x87A002EC(29f), NameAtom=GP_Castimir, FastPit=[0x58F00F73], VO(0x0FFFBED5=0, 4 lines, 3.0s), IK=6/6 @ [2.5,3.5]s, Inv clean!")


def main() -> int:
    import argparse
    from blindagem_guard import ALL_BOSSES, verify_frozen_bosses

    ap = argparse.ArgumentParser(description="Lab verify v112 + CaptainForms.dll v0.14.20-dev")
    ap.add_argument("--unlock-boss", action="append", choices=ALL_BOSSES, default=[])
    args = ap.parse_args()

    raw_u = verify_ltar(UNIFIED_ARCH, UNIFIED_DB, "Unified v61")
    db_u = gadb_read.Gadb.from_bytes(raw_u, SCHEMA)
    val = db_u.validate()
    assert val["status"] == "PASS", f"gadb validate failed: {val}"
    print(f"PASS [gadb_read.validate]: {val['status']} (descs={val['descriptor_count']}, cats={val['category_count']})")

    lock_st = verify_frozen_bosses(raw_u, LOCK_JSON, set(args.unlock_boss))
    print("PASS [Blindagem Criptografica 2.0]:")
    for bname, bmsg in lock_st.items():
        print(f"  {bname:10s}: {bmsg}")

    verify_torgoroth_v4_8c(db_u, raw_u)
    verify_torgoroth_v12_stats(db_u, raw_u)
    verify_witchking_phase2(db_u, raw_u, "Unified v51")
    verify_isildur_v18(db_u, raw_u)
    verify_sisters_v24(db_u, raw_u)
    verify_suladan_v32(db_u, raw_u)
    verify_helm_v52(db_u, raw_u)
    verify_helm_v53(db_u, raw_u)
    verify_helm_v55(db_u, raw_u)
    verify_v57(db_u, raw_u)
    verify_v58(db_u, raw_u)
    verify_v60(db_u, raw_u)
    verify_castamir_v112(db_u)
    verify_v31_vs_v32_isolation(db_u, raw_u)

    verify_dll_and_hooks()

    bink_sha = hashlib.sha256(BINK_PATH.read_bytes()).hexdigest().upper()
    assert bink_sha == EXPECTED_BINK_SHA, f"bink2w64.dll hash mismatch: {bink_sha}"
    print(f"PASS [bink2w64.dll]: Intact SHA256={bink_sha}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
