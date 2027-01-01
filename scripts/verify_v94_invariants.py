"""Invariant verifier for v94 BossCaptains_Unified.arch06 (Baranor Offline Fix + 8/8 LOCKED_OK)."""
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
V93_DB = PROJECT_ROOT / "build_v93_final" / "unified" / "database" / "game" / "game.gamedb"
V94_DB = PROJECT_ROOT / "build_v94_final" / "unified" / "database" / "game" / "game.gamedb"
LOCK_JSON = Path(__file__).with_name("frozen_bosses_hashes.json")

raw94 = V94_DB.read_bytes()
raw93 = V93_DB.read_bytes()
raw89 = V89_DB.read_bytes()
db94 = gadb_read.Gadb.from_bytes(raw94, SCHEMA)
db93 = gadb_read.Gadb.from_bytes(raw93, SCHEMA)
db89 = gadb_read.Gadb.from_bytes(raw89, SCHEMA)

conn = sqlite3.connect(str(V47_IDX))
rows = conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall()
conn.close()
ord_to_ref = {(ci, o): r for r, ci, o, _ in rows}
all_refs = {r for r, _, _, _ in rows}

rmap94, rmap93, rmap89 = {}, {}, {}
used94 = set()
for ci, cat in enumerate(db94.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap94[ref] = rec
            if rec.value_count > 0:
                for w in struct.unpack_from(f"<{rec.value_count}I", raw94, rec.values_offset):
                    if w in all_refs and w != ref:
                        used94.add(w)
for ci, cat in enumerate(db93.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap93[ref] = rec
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
statuses = verify_frozen_bosses(raw94, LOCK_JSON, unlocked_bosses=set())
assert len(statuses) == 8
for b, msg in statuses.items():
    assert "LOCKED_OK" in msg, f"Lock failed for {b}: {msg}"

# 2. Protected globals & read-only records byte-identical to v93/v89
assert len(db94.categories[137].records) == 16977
assert ref_list(get_val(db94, rmap94, 0x58F00105, "0xa7fe524e")) == ["0x08904250"]
assert rec_bytes(raw94, rmap94[0x27800001]) == rec_bytes(raw89, rmap89[0x27800001])
assert rec_bytes(raw94, rmap94[0x76F00000]) == rec_bytes(raw89, rmap89[0x76F00000])
assert abs(get_val(db94, rmap94, 0x76F00000, "0x67b82581") - 0.5) < 1e-4
for r in (0x08901FFD, 0x08902875, 0x08902981, 0x089037C5, 0x08903E12):
    assert r not in used94 and rmap94[r].descriptor_count == 54
assert len(get_val(db94, rmap94, 0x27800051, "0x94e7cd80")) == 9

for ro_ref in (0x70E00000, 0x14200195, 0x142002C9, 0x2C9012BF, 0x58F035F1, 0x186000A7, 0x13300121, 0x13300122):
    assert rec_bytes(raw94, rmap94[ro_ref]) == rec_bytes(raw93, rmap93[ro_ref]), f"RO 0x{ro_ref:08X} MUTATED vs v93!"

# 3. Zero A-pose + preserved v93 HP & 10 items
assert ref_list(get_val(db94, rmap94, 0x21F000DF, "0x23f4e9cd")) == ["0x14200195", "0x142002c9"]
assert ref_val(get_val(db94, rmap94, 0x21F000DF, "0x30c0534a")) == "0x70e00000"
assert abs(get_val(db94, rmap94, 0x32600002, "0xbdd44fbb") - 100000.0) < 1e-3
req_items = (
    "0x6e400c3b", "0x6e400c3c", "0x6e400397",
    "0x6e40091e", "0x6e400b71", "0x6e4001de", "0x6e400132", "0x6e401025", "0x6e400612",
    "0x6e400011",
)
for fld in ("0x4877a6c8", "0x84385676"):
    items = ref_list(get_val(db94, rmap94, 0x48D00021, fld))
    for req in req_items:
        assert req in items, f"{req} missing from 0x48D00021.{fld}"

# 4. Bomb at idx 0 (AP=2000, no 0x84B00024) + Throwing Dagger at idx 1 (AP=1600, 4-25m, 4-6s, PF, no SapperPack)
nodes = ref_list(get_val(db94, rmap94, 0x21F000DF, "0xc016c081"))
assert nodes[0] == "0x142001d5", f"nodes[0]={nodes[0]} != 0x142001d5"
assert nodes[1] == "0x142001fe", f"nodes[1]={nodes[1]} != 0x142001fe"

assert get_val(db94, rmap94, 0x2C900275, "0xfbcfe68d") == 2000
assert ref_list(get_val(db94, rmap94, 0x58F00A24, "0xf6bb663f")) == ["0x2c900275"]
assert "0x84b00024" not in ref_list(get_val(db94, rmap94, 0x58F00A24, "0xbabc0c3c"))

assert get_val(db94, rmap94, 0x2C900433, "0xfbcfe68d") == 1600
assert ref_list(get_val(db94, rmap94, 0x58F0005B, "0xf6bb663f")) == ["0x2c900433"]
assert ref_list(get_val(db94, rmap94, 0x58F0005B, "0x8a2ba672")) == ["0x932001cf"]
assert ref_val(get_val(db94, rmap94, 0x932001CF, "0x5921ec7f")) == "0x64a0000b"
assert ref_val(get_val(db94, rmap94, 0x932001CF, "0xb1b44a0f")) == "0x6e400016"
assert ref_val(get_val(db94, rmap94, 0x6E400016, "0x328ca2cd")) == "0x18600074"
assert vec2_val(get_val(db94, rmap94, 0x18600074, "0xa7da07bd")) == [300.0, 2500.0]
assert vec2_val(get_val(db94, rmap94, 0x99600071, "0x31b676af")) == [4.0, 6.0]
assert vec2_val(get_val(db94, rmap94, 0xA6600021, "0xc90b117d")) == [400.0, 2500.0]
dpreds = ref_list(get_val(db94, rmap94, 0x58F0005B, "0xbabc0c3c"))
for bad_p in ("0x1310009a", "0x7f400001", "0x2f200000"):
    assert bad_p not in dpreds, f"Bad pred {bad_p} still in dagger attack!"
for req_p in ("0x13600050", "0x20e00090", "0x52900000"):
    assert req_p in dpreds, f"Missing pred {req_p} in dagger attack!"

print("PASS [V94_INVARIANTS]: 8/8 LOCKED_OK + ci=137=16977 + 0x76F00000=0.5 + 8 RO records byte-identical + Zero A-Pose + 100k HP + Bomb idx0 AP=2000 + Dagger idx1 AP=1600 OK!")
for b, msg in statuses.items():
    print(f"  {b:14s}: {msg}")
print(f"  First 4 nodes of 0x21F000DF: {nodes[:4]}")
