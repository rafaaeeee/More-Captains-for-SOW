"""Invariant verifier for v89 BossCaptains_Unified.arch06 (Annatar complete + 0x278001D8 fix + ~70% Ring of Fire)."""
from __future__ import annotations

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
V89_DB = PROJECT_ROOT / "build_v89_final" / "unified" / "database" / "game" / "game.gamedb"
LOCK_JSON = Path(__file__).with_name("frozen_bosses_hashes.json")

raw89 = V89_DB.read_bytes()
raw87 = V87_DB.read_bytes()
db89 = gadb_read.Gadb.from_bytes(raw89, SCHEMA)
db87 = gadb_read.Gadb.from_bytes(raw87, SCHEMA)

conn = sqlite3.connect(str(V47_IDX))
rows = conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall()
conn.close()
ord_to_ref = {(ci, o): r for r, ci, o, _ in rows}
all_refs = {r for r, _, _, _ in rows}

rmap89, rmap87 = {}, {}
used89 = set()
for ci, cat in enumerate(db89.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap89[ref] = rec
            if rec.value_count > 0:
                for w in struct.unpack_from(f"<{rec.value_count}I", raw89, rec.values_offset):
                    if w in all_refs:
                        used89.add(w)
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
    v = get_val(db89, rmap89, ref, h)
    comps = v["components"]
    assert abs(comps[0] - exp_a) < 1e-3 and abs(comps[1] - exp_b) < 1e-3, f"{label}: got {comps}, expected {[exp_a, exp_b]}"

# 1. 0x27800001 100% intact (vanilla / v87 byte-identical!) & 0x278001D8 -> Sauron_FairForm linked in 0x30600025
assert rec_bytes(raw89, rmap89[0x27800001]) == rec_bytes(raw87, rmap87[0x27800001]), "0x27800001 MUTATED!"
assert rmap89[0x27800001].descriptor_start == rmap87[0x27800001].descriptor_start, "0x27800001 ds MUTATED!"
assert get_val(db89, rmap89, 0x278001D8, "0xc2aa6115") == "CharacterModel"
assert get_raw(db89, rmap89, 0x278001D8, "0x94e7cd80") == [738684]
assert get_val(db89, rmap89, 0x278001D8, "0x94e7cd80") == "Sauron_FairForm"
assert get_val(db89, rmap89, 0x30600025, "0xf9408122")["reference"] == "0x278001d8"

# 2. ci=137 == 16977, 0x58F00105 -> 0x08904250 intact, 5 dc=54 slots free
assert len(db89.categories[137].records) == 16977
assert [x["reference"] for x in get_val(db89, rmap89, 0x58F00105, "0xa7fe524e")] == ["0x08904250"]
used_5 = [0x08900884, 0x08900E95, 0x089015BD, 0x08901E05, 0x08901FEA]
free_5 = [0x08901FFD, 0x08902875, 0x08902981, 0x089037C5, 0x08903E12]
for r in used_5:
    assert r in used89
for r in free_5:
    assert r not in used89 and rmap89[r].descriptor_count == 54

# 3. Expanding_AOE ~70% + anti-interrupt + non-empty AtkAdv AnimDef (BUFFTRANS=False)
check_vec2(0x99600022, "0x31b676af", 1.8, 2.5, "CD Expanding_AOE")
assert get_val(db89, rmap89, 0x93201D6B, "0xfb4d75e1") in (None, []), "0x1110000C still present on 0x93201D6B!"
assert get_val(db89, rmap89, 0x93201D6B, "0x61652833") is True, "0x93201D6B 0x61652833 must be True!"
exp_cats = get_val(db89, rmap89, 0x58F0385C, "0x9e5ecdbe")
if isinstance(exp_cats, dict): exp_cats = [exp_cats]
assert "0x0c9000a4" in [x["reference"] for x in exp_cats], "Missing 0x0C9000A4 on 0x58F0385C!"
atkadv_clip = get_val(db89, rmap89, 0x089030AB, "0x87b8ee23")
assert atkadv_clip == "Nazgul_ArPharazon_Curse_AoE_Decimate_Faster", f"Unexpected AtkAdv clip: {atkadv_clip!r}"
assert "CURSE_AOE" not in atkadv_clip.upper() or "ARPHARAZON" in atkadv_clip.upper()
assert atkadv_clip != "Nazgul_Sauron_Curse_AoE"

# 4. Melee_Close exclusive CD 1.5-2.0s + tree order Expanding_AOE -> Melee_Close -> Curse_AoE (CD 12-16s)
check_vec2(0x99600063, "0x31b676af", 1.5, 2.0, "CD Melee_Close orphan")
assert get_val(db89, rmap89, 0x20E0008D, "0x716240d3")["reference"] == "0x99600063"
assert get_val(db89, rmap89, 0x93200405, "0x2083ac7a")["reference"] == "0x99600063"
mc_preds = get_val(db89, rmap89, 0x58F035AA, "0xbabc0c3c")
assert "0x20e0008d" in [x["reference"] for x in mc_preds]
check_vec2(0x9960007E, "0x31b676af", 12.0, 16.0, "CD Curse_AoE")
nodes = [x["reference"] for x in get_val(db89, rmap89, 0x21F00077, "0xc016c081")]
i_exp, i_cls, i_cur = nodes.index("0x142000a4"), nodes.index("0x14200189"), nodes.index("0x14200110")
assert i_exp < i_cls < i_cur, f"Wrong tree order: exp={i_exp}, cls={i_cls}, cur={i_cur}"

# 5. Ranges + Cleave intact
check_vec2(0xA660009E, "0xc90b117d", 0.0, 220.0, "Melee_Close range")
check_vec2(0xA660011B, "0xc90b117d", 200.0, 650.0, "Melee_Far range")
check_vec2(0xA660000F, "0xc90b117d", 0.0, 3500.0, "ExpandingAOE range")
check_vec2(0xA660026C, "0xc90b117d", 450.0, 3500.0, "Ranged_Auto range")
assert get_val(db89, rmap89, 0x23100010, "0xead37544") == 1
assert abs(get_val(db89, rmap89, 0x59000051, "0x4fc25caa") - 260.0) < 1e-3
assert abs(get_val(db89, rmap89, 0x4F30001C, "0x9b056413") - 180.0) < 1e-3

# 6. Showdown + 13 PT-BR voices + 42 PR_* + 29 PR_Dialog_* + 4 Combatant2_DialogEnd flags
assert get_val(db89, rmap89, 0x00600055, "0x6fec1731")["reference"] == "0xa6e00008"
assert len(get_raw(db89, rmap89, 0x27800051, "0x94e7cd80")) == 9
assert get_val(db89, rmap89, 0x84900690, "0x55d509e8")["reference"] == "0x8eb0360d"
assert len(get_val(db89, rmap89, 0x52C00378, "0xe9b632db")) == 5
assert raw89.count(struct.pack("<I", 0xA0D00229)) == 42
assert raw89.count(struct.pack("<I", 0xA0D0022A)) == 29
for dref in (0x8EB0360D, 0x8EB01C1C, 0x8EB01328, 0x8EB03C00):
    assert get_val(db89, rmap89, dref, "0x867e6d63") is True
    assert get_val(db89, rmap89, dref, "0x96d5312c") is True
    assert get_val(db89, rmap89, dref, "0x77495903") == 1
expected_13 = [
    "dx_Fi01_220a_010_Sauron", "dx_Fi01_220a_020_Sauron", "dx_Fi01_220a_030_Sauron",
    "dx_Fi01_220a_040_Sauron", "dx_Fi01_220a_050_Sauron", "dx_Fi01_220a_060_Sauron",
    "dx_Fi01_220a_070_Sauron", "dx_Fi01_220e_010_Sauron", "dx_Fi01_220e_020_Sauron",
    "dx_Fi01_220e_030_Sauron", "dx_Fi01_220f_020_Sauron", "dx_Fi01_220g_040_Sauron",
    "dx_Fi01_220g_050_Sauron",
]
for dref in (0x8EB00A7D, 0x8EB00C57):
    assert [read_str(db89, raw89, a) for a in get_raw(db89, rmap89, dref, "0x320ef441")] == expected_13

# 7. Shared records byte-identical to v87
shared_ro = [0x23100013, 0x23100016, 0x5900004A, 0x4F300015, 0x70E00000, 0x70E0000D, 0x33C0010E, 0x08901812, 0x13300039, 0x996000DA, 0x27800001]
for sr in shared_ro:
    assert rec_bytes(raw89, rmap89[sr]) == rec_bytes(raw87, rmap87[sr]), f"SHARED RECORD MUTATED: 0x{sr:08X}!"

# 8. 8/8 frozen bosses LOCKED_OK
statuses = verify_frozen_bosses(raw89, LOCK_JSON, unlocked_bosses=set())
assert len(statuses) == 8
for bn, msg in statuses.items():
    assert "LOCKED_OK" in msg
    print(f"  LOCK {bn:15s}: {msg}")

print("V89_INVARIANTS=ALL_PASS")
print(f"  ci=137={len(db89.categories[137].records)}, free_dc54={[hex(x) for x in free_5]}")
print(f"  tree_order: exp@{i_exp}, close@{i_cls}, cur@{i_cur}")
print(f"  atkadv_clip={atkadv_clip}, shared_ro_untouched={len(shared_ro)}")
