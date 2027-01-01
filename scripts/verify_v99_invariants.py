"""Invariant verifier for v99 BossCaptains_Unified.arch06 (Baranor Stage 3: Option B PT-BR VO, 3-slot 95-bone Showdown, ZERO 0x006 touch, 8/8 LOCKED_OK)."""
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
V98_DB = PROJECT_ROOT / "build_v98_final" / "unified" / "database" / "game" / "game.gamedb"
V99_DB = PROJECT_ROOT / "build_v99_final" / "unified" / "database" / "game" / "game.gamedb"
LOCK_JSON = Path(__file__).with_name("frozen_bosses_hashes.json")

raw99 = V99_DB.read_bytes()
raw98 = V98_DB.read_bytes()
raw89 = V89_DB.read_bytes()
db99 = gadb_read.Gadb.from_bytes(raw99, SCHEMA)
db98 = gadb_read.Gadb.from_bytes(raw98, SCHEMA)
db89 = gadb_read.Gadb.from_bytes(raw89, SCHEMA)

conn = sqlite3.connect(str(V47_IDX))
rows = conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall()
conn.close()
ord_to_ref = {(ci, o): r for r, ci, o, _ in rows}
all_refs = {r for r, _, _, _ in rows}

rmap99, rmap98, rmap89 = {}, {}, {}
used99 = set()
for ci, cat in enumerate(db99.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap99[ref] = rec
            if rec.value_count > 0:
                for w in struct.unpack_from(f"<{rec.value_count}I", raw99, rec.values_offset):
                    if w in all_refs and w != ref:
                        used99.add(w)
for ci, cat in enumerate(db98.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap98[ref] = rec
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


def ref_list(v):
    if isinstance(v, dict) and "reference" in v:
        return [v["reference"]]
    if not isinstance(v, list):
        return []
    return [x["reference"] for x in v if isinstance(x, dict) and "reference" in x]


def rec_bytes(raw, rec):
    return raw[rec.values_offset : rec.values_offset + rec.value_count * 4]


# 1. 8/8 LOCKED_OK
statuses = verify_frozen_bosses(raw99, LOCK_JSON, unlocked_bosses=set())
assert len(statuses) == 8
for b, msg in statuses.items():
    assert "LOCKED_OK" in msg, f"Lock failed for {b}: {msg}"

# 2. Protected globals & AnimDef invariants
assert len(db99.categories[137].records) == 16977
assert ref_list(get_val(db99, rmap99, 0x58F00105, "0xa7fe524e")) == ["0x08904250"]
assert rec_bytes(raw99, rmap99[0x08900001]) == rec_bytes(raw98, rmap98[0x08900001])
assert rec_bytes(raw99, rmap99[0x27800001]) == rec_bytes(raw89, rmap89[0x27800001])
assert rec_bytes(raw99, rmap99[0x76F00000]) == rec_bytes(raw89, rmap89[0x76F00000])
assert abs(get_val(db99, rmap99, 0x76F00000, "0x67b82581") - 0.5) < 1e-4

# 3. ZERO touch to ENTIRE Combat.Action.AudioKey (0x006) table vs v98!
c006_refs = [r for r in rmap98 if (r >> 20) == 0x006]
assert len(c006_refs) == 187
for r in c006_refs:
    assert rec_bytes(raw99, rmap99[r]) == rec_bytes(raw98, rmap98[r]), f"0x006 modified: 0x{r:08X}"

# 4. ALL v98 combat + Fight Pit (VS_Biped_Default) records byte-identical to v98!
frozen_v98 = [
    0x4A200031, 0x3910008C, 0x8B400061, 0x17800032, 0x3150004C,
    0x40200017, 0x48D00021, 0x14200165, 0x14200210, 0x142001D5,
    0x1420020F, 0x142004E7, 0x6E40001F, 0x6E4000E3, 0x3910005E,
    0x39100087, 0x8B400099, 0x8B4000C7, 0x3150008F, 0x315000B6,
    0x8EB00B03, 0x8EB01549,
]
for r in frozen_v98:
    assert rec_bytes(raw99, rmap99[r]) == rec_bytes(raw98, rmap98[r]), f"v98 record changed: 0x{r:08X}"

# 5. Showdown slots: 3 used (0x08902875, 0x08902981, 0x089037C5), 2 preserved FREE (0x08901FFD, 0x08903E12)!
assert get_val(db99, rmap99, 0x08902875, "0x87b8ee23") == "BipInf_UnSheathe"
assert get_val(db99, rmap99, 0x08902981, "0x87b8ee23") == "dis_shwdwn_gond_A"
assert get_val(db99, rmap99, 0x089037C5, "0x87b8ee23") == "dis_shwdwn_gond_B"
for free_ad in (0x08901FFD, 0x08903E12):
    assert free_ad not in used99 and rmap99[free_ad].descriptor_count == 54, f"Reserved slot used: 0x{free_ad:08X}"

# 6. 0x27800051 expanded 9 -> 10 with 'Gondorian_Baranor'
gc51 = get_val(db99, rmap99, 0x27800051, "0x94e7cd80")
assert len(gc51) == 10 and "Gondorian_Baranor" in gc51, f"Unexpected 0x27800051: {gc51}"

# 7. Baranor Showdown node wired at index 0 + Option B voice key 0xA6E0000D -> 0xA0D0022D -> 0x84900692 -> 0x8EB00218
assert ref_list(get_val(db99, rmap99, 0x21F000DF, "0xb73057c2"))[0] == "0x14200255"
assert ref_list(get_val(db99, rmap99, 0xA6E0000D, "0x4ea9ad00")) == ["0xa0d0022d"]
bar_atoms = get_val(db99, rmap99, 0x8EB00218, "0x320ef441")
assert isinstance(bar_atoms, list) and len(bar_atoms) >= 30

print(f"PASS [V99_INVARIANTS]: 8/8 LOCKED_OK, ci=137=16977, 0x006={len(c006_refs)}/{len(c006_refs)} BYTE-IDENTICAL, 22/22 v98+v61 frozen intact, 0x27800051=10 (incl. Gondorian_Baranor), dc=54 used=3 (0x08902875,0x08902981,0x089037C5) free=2 (0x08901FFD,0x08903E12), VO=0xA6E0000D->0x8EB00218 ({len(bar_atoms)} PT-BR atoms)!")
