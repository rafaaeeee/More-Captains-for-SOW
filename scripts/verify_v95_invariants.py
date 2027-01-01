"""Invariant verifier for v95 BossCaptains_Unified.arch06 (Baranor Fight Pit, Bomb, Crossbow, 9/10 Exec + 8/8 LOCKED_OK)."""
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
V94_DB = PROJECT_ROOT / "build_v94_final" / "unified" / "database" / "game" / "game.gamedb"
V95_DB = PROJECT_ROOT / "build_v95_final" / "unified" / "database" / "game" / "game.gamedb"
LOCK_JSON = Path(__file__).with_name("frozen_bosses_hashes.json")

raw95 = V95_DB.read_bytes()
raw94 = V94_DB.read_bytes()
raw89 = V89_DB.read_bytes()
db95 = gadb_read.Gadb.from_bytes(raw95, SCHEMA)
db94 = gadb_read.Gadb.from_bytes(raw94, SCHEMA)
db89 = gadb_read.Gadb.from_bytes(raw89, SCHEMA)

conn = sqlite3.connect(str(V47_IDX))
rows = conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall()
conn.close()
ord_to_ref = {(ci, o): r for r, ci, o, _ in rows}
all_refs = {r for r, _, _, _ in rows}

rmap95, rmap94, rmap89 = {}, {}, {}
used95 = set()
for ci, cat in enumerate(db95.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap95[ref] = rec
            if rec.value_count > 0:
                for w in struct.unpack_from(f"<{rec.value_count}I", raw95, rec.values_offset):
                    if w in all_refs and w != ref:
                        used95.add(w)
for ci, cat in enumerate(db94.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap94[ref] = rec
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
statuses = verify_frozen_bosses(raw95, LOCK_JSON, unlocked_bosses=set())
assert len(statuses) == 8
for b, msg in statuses.items():
    assert "LOCKED_OK" in msg, f"Lock failed for {b}: {msg}"

# 2. Protected globals & AnimDef invariants
assert len(db95.categories[137].records) == 16977
assert ref_list(get_val(db95, rmap95, 0x58F00105, "0xa7fe524e")) == ["0x08904250"]
assert rec_bytes(raw95, rmap95[0x08900001]) == rec_bytes(raw94, rmap94[0x08900001]), "Sauron 0x08900001 modified!"
assert rec_bytes(raw95, rmap95[0x27800001]) == rec_bytes(raw89, rmap89[0x27800001])
assert rec_bytes(raw95, rmap95[0x76F00000]) == rec_bytes(raw89, rmap89[0x76F00000])
assert abs(get_val(db95, rmap95, 0x76F00000, "0x67b82581") - 0.5) < 1e-4
for r in (0x08901FFD, 0x08902875, 0x08902981, 0x089037C5, 0x08903E12):
    assert r not in used95 and rmap95[r].descriptor_count == 54, f"Reserved dc=54 slot broken: 0x{r:08X}"
assert len(get_val(db95, rmap95, 0x27800051, "0x94e7cd80")) == 9

# 3. Shared originals byte-identical to v94
shared_ro = [
    0x9960005E, 0x58F019B9, 0x18600082, 0x6E400D68, 0x50D00009,
    0x142000C7, 0x52C000B6, 0x8D70000A, 0x7F200014, 0x70E00000,
    0x14200195, 0x142002C9, 0x2C9025A7,
]
for r in shared_ro:
    assert rec_bytes(raw95, rmap95[r]) == rec_bytes(raw94, rmap94[r]), f"Shared record modified: 0x{r:08X}"

# 4. Fight Pit fix on Baranor tree 0x21F000DF
assert ref_list(get_val(db95, rmap95, 0x21F000DF, "0x23f4e9cd")) == ["0x14200195", "0x142002c9"]
assert ref_val(get_val(db95, rmap95, 0x21F000DF, "0x30c0534a")) == "0x70e00000"
assert ref_val(get_val(db95, rmap95, 0x21F000DF, "0xbf882c20")) == "0x8d70000a"
assert ref_val(get_val(db95, rmap95, 0x21F000DF, "0x82279a03")) == "0x7f200014"
assert get_val(db95, rmap95, 0x21F000DF, "0xc4bfb7c9") is None
assert get_val(db95, rmap95, 0x21F000DF, "0x308f091f") is None
assert get_val(db95, rmap95, 0x21F000DF, "0xfd00997d") is None
assert abs(get_val(db95, rmap95, 0x32600002, "0xbdd44fbb") - 100000.0) < 1e-2

# 5. Bomb idx 0 unlocked
nodes = ref_list(get_val(db95, rmap95, 0x21F000DF, "0xc016c081"))
assert nodes[0] == "0x142001d5", f"Bomb not idx0: {nodes[0]}"
assert nodes[1] == "0x1420020f", f"Crossbow not idx1: {nodes[1]}"
assert "0x142001fe" not in nodes, "Dagger still active in node list!"
assert "0x142000c7" not in nodes and "0x14200210" in nodes, "Melee fallback clone missing!"
assert "0x142001e3" in nodes, "Bip_Bip_IK missing!"
assert "0x9e80147f" not in ref_list(get_val(db95, rmap95, 0x58F00A24, "0xbabc0c3c"))
assert get_val(db95, rmap95, 0x6E400011, "0x8cd69037") == 1
assert ref_val(get_val(db95, rmap95, 0x93200571, "0xa8bfb05c")) == "0x87900004"
assert get_val(db95, rmap95, 0x93200571, "0x34d48955") is True
assert get_val(db95, rmap95, 0x93200571, "0x61652833") is True
assert ref_val(get_val(db95, rmap95, 0x93200571, "0x5921ec7f")) == "0x64a0000b"

# 6. Crossbow Option A idx 1 (using 0x089000B4, free dc=54)
assert ref_list(get_val(db95, rmap95, 0x58F00C1D, "0xa7fe524e")) == ["0x089000b4"]
assert get_val(db95, rmap95, 0x089000B4, "0x87b8ee23") == "OrcMrd_RangedMiniXbowShot_F"
assert ref_val(get_val(db95, rmap95, 0x932003F3, "0x5921ec7f")) == "0x64a0000b"
assert ref_val(get_val(db95, rmap95, 0x932003F3, "0xe68a68ec")) == "0x50d00009"
assert ref_val(get_val(db95, rmap95, 0x932003F3, "0xa8bfb05c")) == "0x87900004"
assert ref_val(get_val(db95, rmap95, 0x932003F3, "0xb1b44a0f")) == "0x6e40001f"
assert get_val(db95, rmap95, 0x932003F3, "0xfb4d75e1") is None
assert get_val(db95, rmap95, 0x932003F3, "0xb9f51a3e") is None
assert get_val(db95, rmap95, 0x2C900487, "0xfbcfe68d") == 1600
xb_cd = vec2_val(get_val(db95, rmap95, 0x99600072, "0x31b676af"))
assert abs(xb_cd[0] - 3.0) < 1e-4 and abs(xb_cd[1] - 5.0) < 1e-4
xb_d = vec2_val(get_val(db95, rmap95, 0xA6600022, "0xc90b117d"))
assert abs(xb_d[0] - 400.0) < 1e-2 and abs(xb_d[1] - 2500.0) < 1e-2
assert "0x6e40001f" in ref_list(get_val(db95, rmap95, 0x48D00021, "0x4877a6c8"))
assert "0x6e40001f" in ref_list(get_val(db95, rmap95, 0x48D00021, "0x84385676"))

# 7. Dagger fallback updated
assert ref_val(get_val(db95, rmap95, 0x932001CF, "0xe68a68ec")) == "0x50d00009"
assert get_val(db95, rmap95, 0x932001CF, "0xb9f51a3e") is None

# 8. IK 9/10 Executions & Melee AP=50 fallback
for r in (0x99600074, 0x99600065):
    c = vec2_val(get_val(db95, rmap95, r, "0x31b676af"))
    assert abs(c[0] - 0.0) < 1e-5 and abs(c[1] - 0.1) < 1e-5, f"Bad IK CD on 0x{r:08X}: {c}"
for atk_r in (0x58F00A3F, 0x58F00A91, 0x58F00A94, 0x58F00AA1, 0x58F00AEB, 0x58F00AEC):
    ad_r = int(ref_list(get_val(db95, rmap95, atk_r, "0x8a2ba672"))[0], 16)
    assert ref_list(get_val(db95, rmap95, ad_r, "0x2083ac7a")) == ["0x99600074"], f"Unrewired IK CD on 0x{atk_r:08X}"
assert abs(get_val(db95, rmap95, 0x6D200274, "0x0a9f2d31") - 10.0) < 1e-4
assert get_val(db95, rmap95, 0x2C900154, "0xfbcfe68d") == 3000
assert get_val(db95, rmap95, 0x2C900094, "0xfbcfe68d") == 2800
assert get_val(db95, rmap95, 0x2C90087D, "0xfbcfe68d") == 50
for dst_a in (0x58F00C1E, 0x58F00C23, 0x58F00C24, 0x58F00C25, 0x58F00C73, 0x58F00C98):
    assert ref_list(get_val(db95, rmap95, dst_a, "0xf6bb663f")) == ["0x2c90087d"]

print("PASS [V95_INVARIANTS]: 8/8 LOCKED_OK, ci=137=16977, 0x08900001 untouched, 5x dc=54 reserved free, 0x089000B4=MiniXbow, 13/13 shared RO intact, FightPit=Biped/BipVsBip, Bomb idx0 unlocked, Xbow idx1, IK CD=0.0-0.1s AP=3000/2800, Melee fallback AP=50!")
