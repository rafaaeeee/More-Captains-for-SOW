"""Invariant verifier for v97 BossCaptains_Unified.arch06 (Baranor Stage 2 surgical fix + 8/8 LOCKED_OK)."""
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
V96_DB = PROJECT_ROOT / "build_v96_final" / "unified" / "database" / "game" / "game.gamedb"
V97_DB = PROJECT_ROOT / "build_v97_final" / "unified" / "database" / "game" / "game.gamedb"
LOCK_JSON = Path(__file__).with_name("frozen_bosses_hashes.json")

raw97 = V97_DB.read_bytes()
raw96 = V96_DB.read_bytes()
raw89 = V89_DB.read_bytes()
db97 = gadb_read.Gadb.from_bytes(raw97, SCHEMA)
db96 = gadb_read.Gadb.from_bytes(raw96, SCHEMA)
db89 = gadb_read.Gadb.from_bytes(raw89, SCHEMA)

conn = sqlite3.connect(str(V47_IDX))
rows = conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall()
conn.close()
ord_to_ref = {(ci, o): r for r, ci, o, _ in rows}
all_refs = {r for r, _, _, _ in rows}

rmap97, rmap96, rmap89 = {}, {}, {}
used97 = set()
for ci, cat in enumerate(db97.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap97[ref] = rec
            if rec.value_count > 0:
                for w in struct.unpack_from(f"<{rec.value_count}I", raw97, rec.values_offset):
                    if w in all_refs and w != ref:
                        used97.add(w)
for ci, cat in enumerate(db96.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap96[ref] = rec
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
statuses = verify_frozen_bosses(raw97, LOCK_JSON, unlocked_bosses=set())
assert len(statuses) == 8
for b, msg in statuses.items():
    assert "LOCKED_OK" in msg, f"Lock failed for {b}: {msg}"

# 2. Protected globals & AnimDef invariants
assert len(db97.categories[137].records) == 16977
assert ref_list(get_val(db97, rmap97, 0x58F00105, "0xa7fe524e")) == ["0x08904250"]
assert rec_bytes(raw97, rmap97[0x08900001]) == rec_bytes(raw96, rmap96[0x08900001])
assert rec_bytes(raw97, rmap97[0x27800001]) == rec_bytes(raw89, rmap89[0x27800001])
assert rec_bytes(raw97, rmap97[0x76F00000]) == rec_bytes(raw89, rmap89[0x76F00000])
assert abs(get_val(db97, rmap97, 0x76F00000, "0x67b82581") - 0.5) < 1e-4
for r in (0x08901FFD, 0x08902875, 0x08902981, 0x089037C5, 0x08903E12):
    assert r not in used97 and rmap97[r].descriptor_count == 54
assert get_val(db97, rmap97, 0x089000B4, "0x87b8ee23") == "OrcMrd_RangedMiniXbowShot_F"
assert len(get_val(db97, rmap97, 0x27800051, "0x94e7cd80")) == 9

# 3. Shared originals byte-identical to v96
shared_ro = [
    0xA730000D, 0x6E400929, 0x142004E7, 0x70E00000,
    0x8D70000A, 0x7F200014, 0x14200195, 0x142002C9,
    0x9960005E, 0x58F019B9, 0x18600082, 0x6E400D68,
    0x50D00009, 0x142000C7, 0x52C000B6,
]
for r in shared_ro:
    assert rec_bytes(raw97, rmap97[r]) == rec_bytes(raw96, rmap96[r]), f"Shared record modified: 0x{r:08X}"

# 4. v96 Fight Pit settings kept intact
assert get_val(db97, rmap97, 0x21F000DF, "0x3b143cd9") is True
assert ref_list(get_val(db97, rmap97, 0x21F000DF, "0x339a9805")) == []
assert ref_val(get_val(db97, rmap97, 0x21F000DF, "0x2f4cd573")) == "0xa730000d"
assert ref_list(get_val(db97, rmap97, 0x21F000DF, "0x23f4e9cd")) == ["0x14200195", "0x142002c9"]
assert ref_val(get_val(db97, rmap97, 0x21F000DF, "0x30c0534a")) == "0x70e00000"
assert ref_val(get_val(db97, rmap97, 0x21F000DF, "0xbf882c20")) == "0x8d70000a"
assert ref_val(get_val(db97, rmap97, 0x21F000DF, "0x82279a03")) == "0x7f200014"
assert get_val(db97, rmap97, 0x21F000DF, "0xc4bfb7c9") is None
assert abs(get_val(db97, rmap97, 0x32600002, "0xbdd44fbb") - 100000.0) < 1e-2

# 5. v97 Node-type regression reverted cleanly
nodes = ref_list(get_val(db97, rmap97, 0x21F000DF, "0xc016c081"))
assert nodes[0] == "0x142001d5" and nodes[1] == "0x1420020f" and nodes[2] == "0x14200165"
assert get_val(db97, rmap97, 0x14200165, "0x9e810eaa") == 5
assert get_val(db97, rmap97, 0x14200210, "0x9e810eaa") == 5
rec_nodes = ref_list(get_val(db97, rmap97, 0x21F000DF, "0x8be6057f"))
assert "0x142004e7" in rec_nodes and "0x1420021c" not in rec_nodes
assert get_val(db97, rmap97, 0x142004E7, "0x9e810eaa") == 6
dik = vec2_val(get_val(db97, rmap97, 0xA6600003, "0xc90b117d"))
assert abs(dik[0] - 0.0) < 1e-4 and abs(dik[1] - 400.0) < 1e-2

# 6. Item_Immune_Fire (0x6E4000E3) in BOTH 0x48D00021 lists
for h in ("0x4877a6c8", "0x84385676"):
    assert "0x6e4000e3" in ref_list(get_val(db97, rmap97, 0x48D00021, h)), f"Missing 0x6E4000E3 in 0x48D00021.{h}"

# 7. Crossbow 0x6E40001F intact
assert ref_val(get_val(db97, rmap97, 0x6E40001F, "0x25399090")) == "0x71500550"
assert get_val(db97, rmap97, 0x6E40001F, "0x1e65a29d") is None
assert get_val(db97, rmap97, 0x6E40001F, "0x8cd69037") == 1
assert ref_val(get_val(db97, rmap97, 0x6E40001F, "0x328ca2cd")) == "0x186000a8"

print("PASS [V97_INVARIANTS]: 8/8 LOCKED_OK, ci=137=16977, 0x08900001 untouched, 5x dc=54 free, 15/15 shared RO intact, FightPit 0x3b143cd9=True + Threat=AI_Base, 0x9E810EAA reverted (IK=5, Melee=5, Counter=0x142004E7:6), dist_ik=4m, Item_Immune_Fire in both 0x48D00021 lists!")
