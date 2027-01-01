"""Invariant verifier for v98 BossCaptains_Unified.arch06 (Baranor FP_ONLY VS_Biped_Default + 8/8 LOCKED_OK)."""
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
V97_DB = PROJECT_ROOT / "build_v97_final" / "unified" / "database" / "game" / "game.gamedb"
V98_DB = PROJECT_ROOT / "build_v98_final" / "unified" / "database" / "game" / "game.gamedb"
LOCK_JSON = Path(__file__).with_name("frozen_bosses_hashes.json")

raw98 = V98_DB.read_bytes()
raw97 = V97_DB.read_bytes()
raw89 = V89_DB.read_bytes()
db98 = gadb_read.Gadb.from_bytes(raw98, SCHEMA)
db97 = gadb_read.Gadb.from_bytes(raw97, SCHEMA)
db89 = gadb_read.Gadb.from_bytes(raw89, SCHEMA)

conn = sqlite3.connect(str(V47_IDX))
rows = conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall()
conn.close()
ord_to_ref = {(ci, o): r for r, ci, o, _ in rows}
all_refs = {r for r, _, _, _ in rows}

rmap98, rmap97, rmap89 = {}, {}, {}
used98 = set()
for ci, cat in enumerate(db98.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap98[ref] = rec
            if rec.value_count > 0:
                for w in struct.unpack_from(f"<{rec.value_count}I", raw98, rec.values_offset):
                    if w in all_refs and w != ref:
                        used98.add(w)
for ci, cat in enumerate(db97.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap97[ref] = rec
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


def rec_bytes(raw, rec):
    return raw[rec.values_offset : rec.values_offset + rec.value_count * 4]


# 1. 8/8 LOCKED_OK
statuses = verify_frozen_bosses(raw98, LOCK_JSON, unlocked_bosses=set())
assert len(statuses) == 8
for b, msg in statuses.items():
    assert "LOCKED_OK" in msg, f"Lock failed for {b}: {msg}"

# 2. Protected globals & AnimDef invariants
assert len(db98.categories[137].records) == 16977
assert ref_list(get_val(db98, rmap98, 0x58F00105, "0xa7fe524e")) == ["0x08904250"]
assert rec_bytes(raw98, rmap98[0x08900001]) == rec_bytes(raw97, rmap97[0x08900001])
assert rec_bytes(raw98, rmap98[0x27800001]) == rec_bytes(raw89, rmap89[0x27800001])
assert rec_bytes(raw98, rmap98[0x76F00000]) == rec_bytes(raw89, rmap89[0x76F00000])
assert abs(get_val(db98, rmap98, 0x76F00000, "0x67b82581") - 0.5) < 1e-4
for r in (0x08901FFD, 0x08902875, 0x08902981, 0x089037C5, 0x08903E12):
    assert r not in used98 and rmap98[r].descriptor_count == 54
assert len(get_val(db98, rmap98, 0x27800051, "0x94e7cd80")) == 9

# 3. v61 sealed boss FP_ONLY entries + Family_Hallas + all v97 Baranor combat records byte-identical to v97
frozen_from_v97 = [
    0x3910005E, 0x39100087, 0x8B400099, 0x8B4000C7, 0x3150008F, 0x315000B6,
    0x178000BE, 0x17800030, 0x40200017, 0x21F000DF, 0x48D00021, 0x14200165,
    0x14200210, 0x142001D5, 0x1420020F, 0x142004E7, 0x6E40001F, 0x6E4000E3,
    0x3BF0000C, 0x571000D7, 0x3910002E, 0x8B400048, 0x17800058, 0x315000B4,
]
for r in frozen_from_v97:
    assert rec_bytes(raw98, rmap98[r]) == rec_bytes(raw97, rmap97[r]), f"Record changed vs v97: 0x{r:08X}"

# 4. Verify VS_Biped_Default [0x4A200031] now has EXACTLY 1 FP_ONLY Gondorian entry (0x3150004C)
plays98 = ref_list(get_val(db98, rmap98, 0x4A200031, "0x5b254747"))
plays97 = ref_list(get_val(db97, rmap97, 0x4A200031, "0x5b254747"))
assert plays98 == plays97 + ["0x3150004c"], f"Unexpected VS_Biped_Default delta: len97={len(plays97)} len98={len(plays98)}"

gond_allowed_fp = []
for p_hex in plays98:
    p = int(p_hex, 16)
    preds = [int(x, 16) for x in ref_list(get_val(db98, rmap98, p, "0xf6bb663f"))]
    is_fp = any("0x03800456" in ref_list(get_val(db98, rmap98, pr, "0xb5172d9e")) for pr in preds)
    if not is_fp:
        continue
    allows_gond = False
    for pr in preds:
        for rr_hex in ref_list(get_val(db98, rmap98, pr, "0xe08a351e")):
            rr = int(rr_hex, 16)
            for rl_hex in ref_list(get_val(db98, rmap98, rr, "0x4179dd96")):
                rl = int(rl_hex, 16)
                for ctl_hex in ref_list(get_val(db98, rmap98, rl, "0xdd4ea5f7")):
                    ctl = int(ctl_hex, 16)
                    if "0x5bf000b4" in ref_list(get_val(db98, rmap98, ctl, "0x014ba459")):
                        allows_gond = True
    if allows_gond:
        gond_allowed_fp.append(p_hex)
assert gond_allowed_fp == ["0x3150004c"], f"Expected gond_allowed_fp=['0x3150004c'], got {gond_allowed_fp}"

# Verify exact fields on the 4 claimed records
assert ref_val(get_val(db98, rmap98, 0x3910008C, "0xdd4ea5f7")) == "0x571000d7"
for h in ("0xde7afe44", "0xf15ea6b9", "0xc2e1aeb5", "0xe44c8883"):
    v = get_val(db98, rmap98, 0x3910008C, h)
    assert v is None or v == [], f"0x3910008C.{h} not cleared: {v}"
assert ref_val(get_val(db98, rmap98, 0x8B400061, "0x4179dd96")) == "0x3910008c"
assert get_val(db98, rmap98, 0x8B400061, "0xe65049ab") == 1
assert ref_list(get_val(db98, rmap98, 0x17800032, "0xe08a351e")) == ["0x8b400061"]
assert ref_list(get_val(db98, rmap98, 0x17800032, "0x4c9a44e3")) == []
assert get_val(db98, rmap98, 0x17800032, "0xba89e60c") is None
assert ref_val(get_val(db98, rmap98, 0x17800032, "0xb5172d9e")) == "0x03800456"
assert ref_list(get_val(db98, rmap98, 0x3150004C, "0xf6bb663f")) == ["0x17800032"]
assert ref_val(get_val(db98, rmap98, 0x3150004C, "0x5fc455ed")) == "0x3bf0000c"

print(f"PASS [V98_INVARIANTS]: 8/8 LOCKED_OK, ci=137=16977, 0x08900001 untouched, 5x dc=54 free, 24/24 v97+v61 frozen intact, gond_allowed_fp=1 (0x3150004c -> 0x17800032 FP_ONLY -> 0x8b400061 -> 0x3910008c -> Gondorian_Only), VS_Biped_Default={len(plays98)}!")
