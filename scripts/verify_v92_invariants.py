"""Invariant verifier for v92 BossCaptains_Unified.arch06 (Baranor Stage 2 Polish + 8/8 LOCKED_OK)."""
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
V91_DB = PROJECT_ROOT / "build_v91_final" / "unified" / "database" / "game" / "game.gamedb"
V92_DB = PROJECT_ROOT / "build_v92_final" / "unified" / "database" / "game" / "game.gamedb"
LOCK_JSON = Path(__file__).with_name("frozen_bosses_hashes.json")

raw92 = V92_DB.read_bytes()
raw91 = V91_DB.read_bytes()
raw89 = V89_DB.read_bytes()
db92 = gadb_read.Gadb.from_bytes(raw92, SCHEMA)
db91 = gadb_read.Gadb.from_bytes(raw91, SCHEMA)
db89 = gadb_read.Gadb.from_bytes(raw89, SCHEMA)

conn = sqlite3.connect(str(V47_IDX))
rows = conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall()
conn.close()
ord_to_ref = {(ci, o): r for r, ci, o, _ in rows}
all_refs = {r for r, _, _, _ in rows}

rmap92, rmap91, rmap89 = {}, {}, {}
used92 = set()
for ci, cat in enumerate(db92.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap92[ref] = rec
            if rec.value_count > 0:
                for w in struct.unpack_from(f"<{rec.value_count}I", raw92, rec.values_offset):
                    if w in all_refs and w != ref:
                        used92.add(w)
for ci, cat in enumerate(db91.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap91[ref] = rec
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
statuses = verify_frozen_bosses(raw92, LOCK_JSON, unlocked_bosses=set())
assert len(statuses) == 8
for b, msg in statuses.items():
    assert "LOCKED_OK" in msg, f"Lock failed for {b}: {msg}"

# 2. Protected globals
assert len(db92.categories[137].records) == 16977
assert ref_list(get_val(db92, rmap92, 0x58F00105, "0xa7fe524e")) == ["0x08904250"]
assert rec_bytes(raw92, rmap92[0x27800001]) == rec_bytes(raw89, rmap89[0x27800001])
assert rec_bytes(raw92, rmap92[0x76F00000]) == rec_bytes(raw89, rmap89[0x76F00000])
assert abs(get_val(db92, rmap92, 0x76F00000, "0x67b82581") - 0.5) < 1e-4
for r in (0x08901FFD, 0x08902875, 0x08902981, 0x089037C5, 0x08903E12):
    assert r not in used92 and rmap92[r].descriptor_count == 54
assert len(get_val(db92, rmap92, 0x27800051, "0x94e7cd80")) == 9

# 3. ALL shared records MUST be byte-identical to v91
shared_refs = (
    0x70E00006, 0x9960005E, 0x20E00037, 0xA6600050, 0x1360002C,
    0x58F00039, 0x58F0003A, 0x58F0003B, 0x58F0003C, 0x58F036FE, 0x58F036FF,
    0x93200FC3, 0x932029BA, 0x52C004C6, 0x98900331, 0x142002F8,
    0x58F00771, 0x58F01018, 0x58F03386, 0x58F02C9B, 0x58F00EB2,
    0x186000E9, 0x8920001F, 0x133000E8, 0x70700173, 0x7070020E, 0x707000A5,
    0x58F02D1D, 0x58F036E6, 0x932005BC, 0x93203C99, 0x6E4015AB,
    0xA6600093, 0x13600052, 0x20E00023, 0x98900116, 0x6D200CFE,
)
for sr in shared_refs:
    assert rec_bytes(raw92, rmap92[sr]) == rec_bytes(raw91, rmap91[sr]), f"Shared 0x{sr:08X} MUTATED vs v91!"

# 4. Aggressiveness & Defense
assert abs(get_val(db92, rmap92, 0x6D200113, "0x0a9f2d31") - 1.5) < 1e-4
assert abs(get_val(db92, rmap92, 0x6D20021F, "0x0a9f2d31") - 2.0) < 1e-4
assert abs(get_val(db92, rmap92, 0x7F200027, "0x734a3ec2") - 0.05) < 1e-4
assert abs(get_val(db92, rmap92, 0x7F200027, "0xb006ee2c") - 0.02) < 1e-4
assert abs(get_val(db92, rmap92, 0x7F200027, "0x8b30f0e4") - 0.0) < 1e-4
assert abs(get_val(db92, rmap92, 0x7F200027, "0x62eda95b") - 3500.0) < 1e-3
for fld in ("0x4877a6c8", "0x84385676"):
    items = ref_list(get_val(db92, rmap92, 0x48D00021, fld))
    for req in ("0x6e400c3b", "0x6e400c3c", "0x6e400397"):
        assert req in items, f"{req} missing from 0x48D00021.{fld}"

# 5. Instakills (1.5-2.5s, 0-300cm, 8 atks in 0x52C0007E, Captain ADs ~8k, Bip_Bip_IK clone)
assert vec2_val(get_val(db92, rmap92, 0x99600065, "0x31b676af")) == [1.5, 2.5]
assert ref_val(get_val(db92, rmap92, 0x20E00095, "0x716240d3")) == "0x99600065"
assert vec2_val(get_val(db92, rmap92, 0xA6600003, "0xc90b117d")) == [0.0, 300.0]
assert ref_val(get_val(db92, rmap92, 0x13600042, "0xc90b117d")) == "0xa6600003"
ik_atks = ref_list(get_val(db92, rmap92, 0x52C0007E, "0xe9b632db"))
assert len(ik_atks) == 8, f"Expected 8 IK atks, got {len(ik_atks)}"
for cap_a, cap_ad in ((0x58F00AFF, 0x93200691), (0x58F00B09, 0x9320074D)):
    preds = ref_list(get_val(db92, rmap92, cap_a, "0xbabc0c3c"))
    assert "0x6a80003b" not in preds and "0x20e00095" in preds and "0x13600042" in preds
    assert ref_val(get_val(db92, rmap92, cap_ad, "0x363aea4f")) == "0x6ac00146"
assert "0x142001e3" in ref_list(get_val(db92, rmap92, 0x21F000DF, "0xc016c081"))
assert ref_list(get_val(db92, rmap92, 0x142001E3, "0xe6a2e99f")) == ["0x52c000a3"]
assert ref_val(get_val(db92, rmap92, 0x98900058, "0xa582699f")) is None
for bb_a in (0x58F00B57, 0x58F00BA6, 0x58F00BB6, 0x58F00BB7, 0x58F00BCF):
    preds = ref_list(get_val(db92, rmap92, bb_a, "0xbabc0c3c"))
    assert "0x90e0000f" not in preds and "0xa850017b" not in preds

# 6. Fire Grenade full ally-safe chain
assert vec2_val(get_val(db92, rmap92, 0xA660001F, "0xc90b117d")) == [700.0, 2500.0]
assert ref_val(get_val(db92, rmap92, 0x13600043, "0xc90b117d")) == "0xa660001f"
assert ref_val(get_val(db92, rmap92, 0x20E0009C, "0x716240d3")) == "0x9960006d"
assert abs(get_val(db92, rmap92, 0x6D2002AB, "0x0a9f2d31") - 1.5) < 1e-4
assert ref_list(get_val(db92, rmap92, 0x52C000AD, "0xf6bb663f")) == ["0x989000a6"]
assert ref_val(get_val(db92, rmap92, 0x93200571, "0xb1b44a0f")) == "0x6e400011"
assert ref_val(get_val(db92, rmap92, 0x6E400011, "0x328ca2cd")) == "0x18600069"
assert ref_val(get_val(db92, rmap92, 0x18600069, "0x4bb56664")) == "0x89200005"
assert vec2_val(get_val(db92, rmap92, 0x18600069, "0xa7da07bd")) == [500.0, 2000.0]
assert ref_val(get_val(db92, rmap92, 0x89200005, "0x000d18ef")) == "0x1330002b"
assert ref_val(get_val(db92, rmap92, 0x1330002B, "0x667502e3")) == "0x64a0000b"
for ad in (0x93200571, 0x932009B1, 0x932009C0):
    assert ref_val(get_val(db92, rmap92, ad, "0x5921ec7f")) == "0x64a0000b", f"AD 0x{ad:08X} != PlayerFollower"
for atk in (0x58F00A24, 0x58F00BD5, 0x58F00BEF):
    assert "0x0c900480" not in ref_list(get_val(db92, rmap92, atk, "0x9e5ecdbe")), f"Bypass_PLBar_Shield still on 0x{atk:08X}"
gpreds = ref_list(get_val(db92, rmap92, 0x58F00A24, "0xbabc0c3c"))
assert "0xa850007e" not in gpreds and "0x20e0009c" in gpreds and "0x13600043" in gpreds

print(f"PASS [V92_INVARIANTS]: 8/8 LOCKED_OK + ci=137=16977 + 0x76F00000=0.5 + 5x dc=54 free + 0x27800051=9 + {len(shared_refs)} shared records byte-identical + Baranor Stage 2 Polish OK!")
for b, msg in statuses.items():
    print(f"  {b:14s}: {msg}")
