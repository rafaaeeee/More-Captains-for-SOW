"""Invariant verifier for v96 BossCaptains_Unified.arch06 (Baranor Stage 2 Final + 8/8 LOCKED_OK)."""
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
V95_DB = PROJECT_ROOT / "build_v95_final" / "unified" / "database" / "game" / "game.gamedb"
V96_DB = PROJECT_ROOT / "build_v96_final" / "unified" / "database" / "game" / "game.gamedb"
LOCK_JSON = Path(__file__).with_name("frozen_bosses_hashes.json")

raw96 = V96_DB.read_bytes()
raw95 = V95_DB.read_bytes()
raw89 = V89_DB.read_bytes()
db96 = gadb_read.Gadb.from_bytes(raw96, SCHEMA)
db95 = gadb_read.Gadb.from_bytes(raw95, SCHEMA)
db89 = gadb_read.Gadb.from_bytes(raw89, SCHEMA)

conn = sqlite3.connect(str(V47_IDX))
rows = conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall()
conn.close()
ord_to_ref = {(ci, o): r for r, ci, o, _ in rows}
all_refs = {r for r, _, _, _ in rows}

rmap96, rmap95, rmap89 = {}, {}, {}
used96 = set()
for ci, cat in enumerate(db96.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap96[ref] = rec
            if rec.value_count > 0:
                for w in struct.unpack_from(f"<{rec.value_count}I", raw96, rec.values_offset):
                    if w in all_refs and w != ref:
                        used96.add(w)
for ci, cat in enumerate(db95.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap95[ref] = rec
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
statuses = verify_frozen_bosses(raw96, LOCK_JSON, unlocked_bosses=set())
assert len(statuses) == 8
for b, msg in statuses.items():
    assert "LOCKED_OK" in msg, f"Lock failed for {b}: {msg}"

# 2. Protected globals & AnimDef invariants
assert len(db96.categories[137].records) == 16977
assert ref_list(get_val(db96, rmap96, 0x58F00105, "0xa7fe524e")) == ["0x08904250"]
assert rec_bytes(raw96, rmap96[0x08900001]) == rec_bytes(raw95, rmap95[0x08900001])
assert rec_bytes(raw96, rmap96[0x27800001]) == rec_bytes(raw89, rmap89[0x27800001])
assert rec_bytes(raw96, rmap96[0x76F00000]) == rec_bytes(raw89, rmap89[0x76F00000])
assert abs(get_val(db96, rmap96, 0x76F00000, "0x67b82581") - 0.5) < 1e-4
for r in (0x08901FFD, 0x08902875, 0x08902981, 0x089037C5, 0x08903E12):
    assert r not in used96 and rmap96[r].descriptor_count == 54
assert get_val(db96, rmap96, 0x089000B4, "0x87b8ee23") == "OrcMrd_RangedMiniXbowShot_F"
assert len(get_val(db96, rmap96, 0x27800051, "0x94e7cd80")) == 9

# 3. Shared originals byte-identical to v95
shared_ro = [
    0xA730000D, 0x6E400929, 0x142004E7, 0x70E00000,
    0x8D70000A, 0x7F200014, 0x14200195, 0x142002C9,
    0x9960005E, 0x58F019B9, 0x18600082, 0x6E400D68, 0x50D00009,
]
for r in shared_ro:
    assert rec_bytes(raw96, rmap96[r]) == rec_bytes(raw95, rmap95[r]), f"Shared record modified: 0x{r:08X}"

# 4. Fight Pit definitivo (0x3b143cd9=True, 0x339a9805=[], 0x2f4cd573=0xA730000D)
assert get_val(db96, rmap96, 0x21F000DF, "0x3b143cd9") is True
assert ref_list(get_val(db96, rmap96, 0x21F000DF, "0x339a9805")) == []
assert ref_val(get_val(db96, rmap96, 0x21F000DF, "0x2f4cd573")) == "0xa730000d"
assert ref_list(get_val(db96, rmap96, 0x21F000DF, "0x23f4e9cd")) == ["0x14200195", "0x142002c9"]
assert ref_val(get_val(db96, rmap96, 0x21F000DF, "0x30c0534a")) == "0x70e00000"
assert ref_val(get_val(db96, rmap96, 0x21F000DF, "0xbf882c20")) == "0x8d70000a"
assert ref_val(get_val(db96, rmap96, 0x21F000DF, "0x82279a03")) == "0x7f200014"
assert get_val(db96, rmap96, 0x21F000DF, "0xc4bfb7c9") is None
assert abs(get_val(db96, rmap96, 0x32600002, "0xbdd44fbb") - 100000.0) < 1e-2

# 5. Besta visivel (0x6E40001F <- 0x6E400929, ChildItemPicker=None, MaxQuantity=1, RWD=0x186000A8)
assert ref_val(get_val(db96, rmap96, 0x6E40001F, "0x25399090")) == "0x71500550"
assert get_val(db96, rmap96, 0x6E40001F, "0x1e65a29d") is None
assert get_val(db96, rmap96, 0x6E40001F, "0x8cd69037") == 1
assert ref_val(get_val(db96, rmap96, 0x6E40001F, "0x328ca2cd")) == "0x186000a8"

# 6. Finalizacoes pri=6 idx 2, Melee pri=4, RecoilCounters clone 0x1420021C pri=4, dist_ik=[0, 400]
nodes = ref_list(get_val(db96, rmap96, 0x21F000DF, "0xc016c081"))
assert nodes[0] == "0x142001d5" and nodes[1] == "0x1420020f" and nodes[2] == "0x14200165"
assert get_val(db96, rmap96, 0x14200165, "0x9e810eaa") == 6
assert get_val(db96, rmap96, 0x14200210, "0x9e810eaa") == 4
rec_nodes = ref_list(get_val(db96, rmap96, 0x21F000DF, "0x8be6057f"))
assert "0x1420021c" in rec_nodes and "0x142004e7" not in rec_nodes
assert get_val(db96, rmap96, 0x1420021C, "0x9e810eaa") == 4
dik = vec2_val(get_val(db96, rmap96, 0xA6600003, "0xc90b117d"))
assert abs(dik[0] - 0.0) < 1e-4 and abs(dik[1] - 400.0) < 1e-2

print("PASS [V96_INVARIANTS]: 8/8 LOCKED_OK, ci=137=16977, 0x08900001 untouched, 5x dc=54 free, 13/13 shared RO intact, FightPit 0x3b143cd9=True + Threat=AI_Base, XbowVis=0x71500550/CIP=None, IK idx2 pri=6 4m, Melee pri=4, Counter=0x1420021C pri=4!")
