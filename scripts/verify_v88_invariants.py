"""Invariant verifier for v88 BossCaptains_Unified.arch06 (Annatar complete build)."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import struct
import sys
from pathlib import Path

sys.path.insert(0, r"C:\Users\Rafael\.gemini\config\skills\shadow-of-war-modding\references\lordmonstey\sow-weapon-modding-guide\tools")
import gadb_read

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blindagem_guard import verify_frozen_bosses

SCHEMA = Path(r"C:\Users\Rafael\.gemini\config\skills\shadow-of-war-modding\references\lordmonstey\sow-weapon-modding-guide\schema\field_names.json")
V47_IDX = Path(r"C:\Users\Rafael\.gemini\antigravity\scratch\balrog-mod\cache\sow_index_v4_7.sqlite")
PROJECT_ROOT = Path(r"C:\Users\Rafael\Desktop\Projetos Pendentes\WitchKing_Captain_Mod")
V87_DB = PROJECT_ROOT / "build_v87_final" / "unified" / "database" / "game" / "game.gamedb"
V88_DB = PROJECT_ROOT / "build_v88_final" / "unified" / "database" / "game" / "game.gamedb"
LOCK_JSON = Path(__file__).with_name("frozen_bosses_hashes.json")

raw88 = V88_DB.read_bytes()
raw87 = V87_DB.read_bytes()
db88 = gadb_read.Gadb.from_bytes(raw88, SCHEMA)
db87 = gadb_read.Gadb.from_bytes(raw87, SCHEMA)

conn = sqlite3.connect(str(V47_IDX))
rows = conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall()
conn.close()
ord_to_ref = {(ci, o): r for r, ci, o, _ in rows}
all_refs = {r for r, _, _, _ in rows}

rmap88, rmap87 = {}, {}
used88 = set()
for ci, cat in enumerate(db88.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap88[ref] = rec
            if rec.value_count > 0:
                for w in struct.unpack_from(f"<{rec.value_count}I", raw88, rec.values_offset):
                    if w in all_refs:
                        used88.add(w)
for ci, cat in enumerate(db87.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap87[ref] = rec

def get_val(db, rmap, ref, h):
    for f in db.fields(rmap[ref]):
        if f["hash"] == h:
            return f["value"]
    return None

def get_raw(db, rmap, ref, h):
    for f in db.fields(rmap[ref]):
        if f["hash"] == h:
            return f["raw_words"]
    return None

def rec_bytes(raw, rec):
    return raw[rec.values_offset : rec.values_offset + rec.value_count * 4]

def read_str(db, raw, atom):
    end = raw.find(b"\x00", db.string_base + atom)
    return raw[db.string_base + atom : end].decode("utf-8", "replace")

def check_vec2(ref, h, exp_a, exp_b, label):
    v = get_val(db88, rmap88, ref, h)
    comps = v["components"]
    assert abs(comps[0] - exp_a) < 1e-3 and abs(comps[1] - exp_b) < 1e-3, f"{label}: got {comps}, expected {[exp_a, exp_b]}"

# 1. ci=137 count == 16977 & 0x58F00105 -> 0x08904250 intact
assert len(db88.categories[137].records) == 16977, f"ci=137 changed: {len(db88.categories[137].records)}"
ad_105 = [x["reference"] for x in get_val(db88, rmap88, 0x58F00105, "0xa7fe524e")]
assert ad_105 == ["0x08904250"], f"0x58F00105 mutated: {ad_105}"

# 2. Exactly 5 of 10 reserved ci=137 dc=54 slots still free!
used_5 = [0x08900884, 0x08900E95, 0x089015BD, 0x08901E05, 0x08901FEA]
free_5 = [0x08901FFD, 0x08902875, 0x08902981, 0x089037C5, 0x08903E12]
for r in used_5:
    assert r in used88, f"Expected used Showdown slot 0x{r:08X} to be referenced"
for r in free_5:
    assert r not in used88, f"Reserved free slot 0x{r:08X} was unexpectedly used!"
    assert rmap88[r].descriptor_count == 54

# 3. Distances & cooldowns & tree ordering
check_vec2(0xA660009E, "0xc90b117d", 0.0, 220.0, "Melee_Close")
check_vec2(0xA660011B, "0xc90b117d", 200.0, 650.0, "Melee_Far")
check_vec2(0xA660000F, "0xc90b117d", 0.0, 3500.0, "ExpandingAOE")
check_vec2(0xA660026C, "0xc90b117d", 450.0, 3500.0, "Ranged_Auto")
check_vec2(0x99600022, "0x31b676af", 4.5, 6.0, "CD Expanding_AOE")
check_vec2(0x9960007E, "0x31b676af", 7.0, 9.5, "CD Curse_AoE")
check_vec2(0x99600077, "0x31b676af", 4.0, 6.0, "CD Ranged_Auto")

nodes = [x["reference"] for x in get_val(db88, rmap88, 0x21F00077, "0xc016c081")]
i_exp = nodes.index("0x142000a4")
i_cur = nodes.index("0x14200110")
i_cls = nodes.index("0x14200189")
assert i_exp < i_cls and i_cur < i_cls, f"Tree order wrong: exp={i_exp} cur={i_cur} cls={i_cls}"

# 4. 0x58F01D72 stripped from Ranged_Auto pools
for pr in (0x52C00221, 0x52C0042E, 0x52C005F4):
    atks = get_val(db88, rmap88, pr, "0xe9b632db")
    if isinstance(atks, dict): atks = [atks]
    refs = [a["reference"] for a in atks]
    assert "0x58f01d72" not in refs and len(refs) >= 1, f"0x58F01D72 still in 0x{pr:08X}: {refs}"

# 5. Cleave collider (0x23100010, 0x59000051, 0x4F30001C) r=260, cone=180
assert get_val(db88, rmap88, 0x23100010, "0xead37544") == 1
assert [x["reference"] for x in get_val(db88, rmap88, 0x23100010, "0xd04e69ba")] == ["0x59000051"]
assert [x["reference"] for x in get_val(db88, rmap88, 0x23100010, "0x5da752c9")] == ["0x4f30001c"]
assert abs(get_val(db88, rmap88, 0x59000051, "0x4fc25caa") - 260.0) < 1e-3
assert abs(get_val(db88, rmap88, 0x4F30001C, "0x4fc25caa") - 260.0) < 1e-3
assert abs(get_val(db88, rmap88, 0x4F30001C, "0x9b056413") - 180.0) < 1e-3
for cad in (0x93200405, 0x9320245F, 0x9320063C):
    col = get_val(db88, rmap88, cad, "0x60588577")
    if isinstance(col, dict): col = [col]
    assert [x["reference"] for x in col] == ["0x23100010"], f"CAD 0x{cad:08X} wrong collider: {col}"
    assert abs(get_val(db88, rmap88, cad, "0xe1f66389") - 180.0) < 1e-3
    check_vec2(cad, "0x0cb7f208", 0.0, 260.0, f"CAD 0x{cad:08X} range")

# 6. Voices: 0x00600055 -> 0xA6E00008 -> [0xA0D00227, 0xA0D00228] -> 13 PT-BR lines
assert get_val(db88, rmap88, 0x00600055, "0x6fec1731")["reference"] == "0xa6e00008"
hks = [x["reference"] for x in get_val(db88, rmap88, 0xA6E00008, "0x4ea9ad00")]
assert hks == ["0xa0d00227", "0xa0d00228"], f"Unexpected voice hooks: {hks}"
expected_13 = [
    "dx_Fi01_220a_010_Sauron", "dx_Fi01_220a_020_Sauron", "dx_Fi01_220a_030_Sauron",
    "dx_Fi01_220a_040_Sauron", "dx_Fi01_220a_050_Sauron", "dx_Fi01_220a_060_Sauron",
    "dx_Fi01_220a_070_Sauron", "dx_Fi01_220e_010_Sauron", "dx_Fi01_220e_020_Sauron",
    "dx_Fi01_220e_030_Sauron", "dx_Fi01_220f_020_Sauron", "dx_Fi01_220g_040_Sauron",
    "dx_Fi01_220g_050_Sauron",
]
for dref in (0x8EB00A7D, 0x8EB00C57):
    atoms = get_raw(db88, rmap88, dref, "0x320ef441")
    lines = [read_str(db88, raw88, a) for a in atoms]
    assert lines == expected_13, f"Dialog 0x{dref:08X} lines mismatch: {lines}"
for atk in (0x58F0385C, 0x58F0006D, 0x58F0306E, 0x58F005F4, 0x58F037EC, 0x58F035AA, 0x58F02984):
    acts = get_val(db88, rmap88, atk, "0x019c59d3")
    if isinstance(acts, dict): acts = [acts]
    assert "0x00600055" in [x["reference"] for x in acts], f"Missing 0x00600055 on 0x{atk:08X}"

# 7. Showdown: 5 safe clips in 0x52C00378 (no BUFFTRANS, no 141-bone WarForm clips)
exp_clips = [
    "Naz_Isildur_Taunt_Long",
    "Naz_Isildur_Taunt_Short",
    "Naz_Gen_Ranged_Attack_F_12_SwordCast",
    "Nazgul_ArPharazon_Curse_AoE_Decimate_Faster",
    "Naz_SaurFair_RangedThrow",
]
pres_atks = get_val(db88, rmap88, 0x52C00378, "0xe9b632db")
assert len(pres_atks) == 5, f"Expected 5 Showdown attacks, got {len(pres_atks)}"
got_clips = []
for pa in pres_atks:
    pref = int(pa["reference"], 16)
    ads = get_val(db88, rmap88, pref, "0xa7fe524e")
    assert len(ads) == 1
    ad_ref = int(ads[0]["reference"], 16)
    clip_val = get_val(db88, rmap88, ad_ref, "0x87b8ee23")
    assert "BUFFTRANS" not in clip_val.upper() and not clip_val.startswith("SRN_"), f"Unsafe clip {clip_val}!"
    got_clips.append(clip_val)
assert got_clips == exp_clips, f"Clip list mismatch: {got_clips}"
assert get_val(db88, rmap88, 0x1420041E, "0x2306f985") is True
assert get_val(db88, rmap88, 0x1420041E, "0x190951bf") is True
assert len(get_raw(db88, rmap88, 0x27800051, "0x94e7cd80")) == 9, "0x27800051 must have 9 boss models!"
assert get_val(db88, rmap88, 0x84900690, "0x55d509e8")["reference"] == "0x8eb0360d"

# 8. Shared records byte-identical to v87
shared_ro = [0x23100013, 0x23100016, 0x5900004A, 0x4F300015, 0x70E00000, 0x70E0000D, 0x33C0010E, 0x08901812]
for sr in shared_ro:
    assert rec_bytes(raw88, rmap88[sr]) == rec_bytes(raw87, rmap87[sr]), f"SHARED RECORD MUTATED: 0x{sr:08X}!"

# 9. All 7 frozen bosses LOCKED_OK
statuses = verify_frozen_bosses(raw88, LOCK_JSON, unlocked_bosses=set())
assert len(statuses) == 7
for bn, msg in statuses.items():
    assert "LOCKED_OK" in msg, f"{bn}: {msg}"
    print(f"  LOCK {bn:15s}: {msg}")

print("V88_INVARIANTS=ALL_PASS")
print(f"  ci=137={len(db88.categories[137].records)}, free_dc54={[hex(x) for x in free_5]}, used_dc54={[hex(x) for x in used_5]}")
print(f"  tree_order: exp@{i_exp}, cur@{i_cur}, close@{i_cls}")
print(f"  showdown_clips={got_clips}")
print(f"  0x27800051_models=9, shared_ro_untouched={len(shared_ro)}")
