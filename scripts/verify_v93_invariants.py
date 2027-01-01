"""Invariant verifier for v93 BossCaptains_Unified.arch06 (Baranor Stage 2 Final + 8/8 LOCKED_OK)."""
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
V89_DB = PROJECT_ROOT / "build_v89_final" / "unified" / "database" / "game" / "game.gamedb"
V92_DB = PROJECT_ROOT / "build_v92_final" / "unified" / "database" / "game" / "game.gamedb"
V93_DB = PROJECT_ROOT / "build_v93_final" / "unified" / "database" / "game" / "game.gamedb"
LOCK_JSON = Path(__file__).with_name("frozen_bosses_hashes.json")

raw93 = V93_DB.read_bytes()
raw92 = V92_DB.read_bytes()
raw89 = V89_DB.read_bytes()
db93 = gadb_read.Gadb.from_bytes(raw93, SCHEMA)
db92 = gadb_read.Gadb.from_bytes(raw92, SCHEMA)
db89 = gadb_read.Gadb.from_bytes(raw89, SCHEMA)

conn = sqlite3.connect(str(V47_IDX))
rows = conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall()
conn.close()
ord_to_ref = {(ci, o): r for r, ci, o, _ in rows}
all_refs = {r for r, _, _, _ in rows}

rmap93, rmap92, rmap89 = {}, {}, {}
used93 = set()
for ci, cat in enumerate(db93.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap93[ref] = rec
            if rec.value_count > 0:
                for w in struct.unpack_from(f"<{rec.value_count}I", raw93, rec.values_offset):
                    if w in all_refs and w != ref:
                        used93.add(w)
for ci, cat in enumerate(db92.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap92[ref] = rec
for ci, cat in enumerate(db89.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap89[ref] = rec


def get_val(db, rmap, ref, h):
    for f in db.fields(rmap[ref]):
        if f["hash"] == h:
            return f["value"]
    return None


def ref_val(v):
    return v["reference"] if isinstance(v, dict) and "reference" in v else None


def ref_list(v):
    if isinstance(v, dict) and "reference" in v:
        return [v["reference"]]
    if not isinstance(v, list):
        return []
    return [x["reference"] for x in v if isinstance(x, dict) and "reference" in x]


def vec2_val(v):
    return v["components"] if isinstance(v, dict) and "components" in v else v


def rec_bytes(raw, rec):
    return raw[rec.values_offset : rec.values_offset + rec.value_count * 4]


# 1. 8/8 LOCKED_OK
statuses = verify_frozen_bosses(raw93, LOCK_JSON, unlocked_bosses=set())
assert len(statuses) == 8
for b, msg in statuses.items():
    assert "LOCKED_OK" in msg, f"Lock failed for {b}: {msg}"

# 2. Protected globals & read-only shared records byte-identical to v92/v89
assert len(db93.categories[137].records) == 16977
assert ref_list(get_val(db93, rmap93, 0x58F00105, "0xa7fe524e")) == ["0x08904250"]
assert rec_bytes(raw93, rmap93[0x27800001]) == rec_bytes(raw89, rmap89[0x27800001])
assert rec_bytes(raw93, rmap93[0x76F00000]) == rec_bytes(raw89, rmap89[0x76F00000])
assert abs(get_val(db93, rmap93, 0x76F00000, "0x67b82581") - 0.5) < 1e-4
for r in (0x08901FFD, 0x08902875, 0x08902981, 0x089037C5, 0x08903E12):
    assert r not in used93 and rmap93[r].descriptor_count == 54
assert len(get_val(db93, rmap93, 0x27800051, "0x94e7cd80")) == 9

for ro_ref in (0x70E00000, 0x142004AF, 0x2C9011D5, 0x2C900E9C, 0x13300121, 0x13300122):
    assert rec_bytes(raw93, rmap93[ro_ref]) == rec_bytes(raw92, rmap92[ro_ref]), f"RO 0x{ro_ref:08X} MUTATED vs v92!"

# 3. HP = 100000.0 & items in 0x48D00021
assert abs(get_val(db93, rmap93, 0x32600002, "0xbdd44fbb") - 100000.0) < 1e-3
req_items = (
    "0x6e400c3b", "0x6e400c3c", "0x6e400397",
    "0x6e40091e", "0x6e400b71", "0x6e4001de", "0x6e400132", "0x6e401025", "0x6e400612",
    "0x6e400011",
)
for fld in ("0x4877a6c8", "0x84385676"):
    items = ref_list(get_val(db93, rmap93, 0x48D00021, fld))
    for req in req_items:
        assert req in items, f"{req} missing from 0x48D00021.{fld}"

# 4. Super Armor recoil stripping + Fight Pit refs + node order
recoils = ref_list(get_val(db93, rmap93, 0x21F000DF, "0x8be6057f"))
assert "0x142004e7" in recoils and "0x142003b6" in recoils
for bad in ("0x14200011", "0x14200445", "0x142003d8", "0x1420005d", "0x14200274", "0x14200571", "0x14200401"):
    assert bad not in recoils, f"Recoil node {bad} still present!"

assert ref_val(get_val(db93, rmap93, 0x21F000DF, "0x30c0534a")) == "0x70e00000"
assert ref_list(get_val(db93, rmap93, 0x21F000DF, "0x23f4e9cd")) == ["0x142004af"]
nodes = ref_list(get_val(db93, rmap93, 0x21F000DF, "0xc016c081"))
assert nodes.index("0x142001e3") > nodes.index("0x14200165")
assert nodes.index("0x142001e3") > nodes.index("0x142000c7")

# 5. Bomb unlocked (4-25m, 8-12s, wt=5.0, 0x2618CED8=True, no AIMustSee)
assert vec2_val(get_val(db93, rmap93, 0xA660001F, "0xc90b117d")) == [400.0, 2500.0]
assert vec2_val(get_val(db93, rmap93, 0x18600069, "0xa7da07bd")) == [300.0, 2000.0]
assert vec2_val(get_val(db93, rmap93, 0x9960006D, "0x31b676af")) == [8.0, 12.0]
assert get_val(db93, rmap93, 0x989000A6, "0x2618ced8") in (1, True)
assert abs(get_val(db93, rmap93, 0x6D2002AB, "0x0a9f2d31") - 5.0) < 1e-4
assert "0x2f200000" not in ref_list(get_val(db93, rmap93, 0x58F00A24, "0xbabc0c3c"))

# 6. IK priority AP=1200, CD [0.4, 0.8]s, wt=1.0
assert get_val(db93, rmap93, 0x2C900094, "0xfbcfe68d") == 1200
assert get_val(db93, rmap93, 0x2C900154, "0xfbcfe68d") == 1200
for a in (0x58F00A3F, 0x58F00A91, 0x58F00A94, 0x58F00AA1):
    assert ref_list(get_val(db93, rmap93, a, "0xf6bb663f")) == ["0x2c900094"]
for a in (0x58F00AEB, 0x58F00AEC, 0x58F00AFF, 0x58F00B09):
    assert ref_list(get_val(db93, rmap93, a, "0xf6bb663f")) == ["0x2c900154"]
cd_v = vec2_val(get_val(db93, rmap93, 0x99600065, "0x31b676af"))
assert abs(cd_v[0] - 0.4) < 1e-5 and abs(cd_v[1] - 0.8) < 1e-5, f"cd_ik mismatch: {cd_v}"
assert abs(get_val(db93, rmap93, 0x6D200274, "0x0a9f2d31") - 1.0) < 1e-4

print("PASS [V93_INVARIANTS]: 8/8 LOCKED_OK + ci=137=16977 + 0x76F00000=0.5 + 0x70E00000/0x142004AF/0x2C9011D5/0x2C900E9C/PoisonAOE RO intact + 100k HP + Super Armor + Arrow-Proof + Bomb + IK AP=1200 OK!")
for b, msg in statuses.items():
    print(f"  {b:14s}: {msg}")
print(f"  Recoils kept ({len(recoils)}): {recoils}")
