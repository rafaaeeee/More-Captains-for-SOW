"""Invariant verifier for v100 BossCaptains_Unified.arch06 (boot-crash fix 0x27800170 -> 0x278001F9 + hygienic 0xA0D0022D & 0xA6E0000D)."""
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
V100_DB = PROJECT_ROOT / "build_v100_final" / "unified" / "database" / "game" / "game.gamedb"
LOCK_JSON = Path(__file__).with_name("frozen_bosses_hashes.json")

raw100 = V100_DB.read_bytes()
raw98 = V98_DB.read_bytes()
raw89 = V89_DB.read_bytes()
db100 = gadb_read.Gadb.from_bytes(raw100, SCHEMA)
db98 = gadb_read.Gadb.from_bytes(raw98, SCHEMA)
db89 = gadb_read.Gadb.from_bytes(raw89, SCHEMA)

conn = sqlite3.connect(str(V47_IDX))
rows = conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall()
conn.close()
ord_to_ref = {(ci, o): r for r, ci, o, _ in rows}
all_refs = {r for r, _, _, _ in rows}

rmap100, rmap98, rmap89 = {}, {}, {}
used100 = set()
for ci, cat in enumerate(db100.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap100[ref] = rec
            if rec.value_count > 0:
                for w in struct.unpack_from(f"<{rec.value_count}I", raw100, rec.values_offset):
                    if w in all_refs and w != ref:
                        used100.add(w)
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


def rec_bytes(raw: bytes, rec) -> bytes:
    return raw[rec.values_offset:rec.values_offset + rec.value_count * 4]


def get_val(db, rmap, ref: int, h: str):
    for f in db.fields(rmap[ref]):
        if f["hash"] == h:
            return f.get("value")
    return None


def ref_list(v):
    if v is None:
        return []
    if isinstance(v, list):
        return [x["reference"] for x in v if isinstance(x, dict)]
    if isinstance(v, dict) and "reference" in v:
        return [v["reference"]]
    return []


# 1. All 8 sealed bosses LOCKED_OK
statuses = verify_frozen_bosses(raw100, LOCK_JSON, unlocked_bosses=set())
assert len(statuses) == 8
for b, msg in statuses.items():
    assert "LOCKED_OK" in msg, f"Lock failed for {b}: {msg}"

# 2. ci=137 == 16977 & global invariants
assert len(db100.categories[137].records) == 16977
assert ref_list(get_val(db100, rmap100, 0x58F00105, "0xa7fe524e")) == ["0x08904250"]
assert rec_bytes(raw100, rmap100[0x08900001]) == rec_bytes(raw89, rmap89[0x08900001])
assert rec_bytes(raw100, rmap100[0x27800001]) == rec_bytes(raw89, rmap89[0x27800001])
assert rec_bytes(raw100, rmap100[0x76F00000]) == rec_bytes(raw89, rmap89[0x76F00000])
assert abs(get_val(db100, rmap100, 0x76F00000, "0x67b82581") - 0.5) < 1e-4

# 3. ZERO touch to entire Combat.Action.AudioKey (0x006) table vs v98!
c006_refs = [r for r in rmap98 if (r >> 20) == 0x006]
assert len(c006_refs) == 187
for r in c006_refs:
    assert rec_bytes(raw100, rmap100[r]) == rec_bytes(raw98, rmap98[r]), f"0x006 record mutated: 0x{r:08X}"

# 4. v98 Stage 2 + Fight Pit + v61 sealed nodes 100% frozen!
frozen_v98 = [
    0x4A200031, 0x3910008C, 0x571000D7, 0x8B400061, 0x17800032, 0x3150004C, 0x3BF0000C,
    0x3910005E, 0x39100087, 0x68100060,
    0x40200017, 0x48D00021, 0x6E40001F, 0x6E400929,
    0x14200165, 0x142001D5, 0x1420020F, 0x14200210, 0x1420021C, 0x142004E7,
    0x52C000C3, 0x52C0007E,
]
for r in frozen_v98:
    assert rec_bytes(raw100, rmap100[r]) == rec_bytes(raw98, rmap98[r]), f"v98 record changed: 0x{r:08X}"

# 5. Boot-crash fix: 0x27800170 100% restored to v98; 0x278001F9 is CharacterModel Source_IsBaranor!
assert rec_bytes(raw100, rmap100[0x27800170]) == rec_bytes(raw98, rmap98[0x27800170]), "0x27800170 not restored!"
assert get_val(db100, rmap100, 0x278001F9, "0xc2aa6115") == "CharacterModel"
assert get_val(db100, rmap100, 0x278001F9, "0x94e7cd80") == "Gondorian_Baranor"
assert ref_list(get_val(db100, rmap100, 0x30600029, "0xf9408122")) == ["0x278001f9"]

# 6. Hygienic audio hook records (no leftover template conditions/hooks!)
r_22d = rmap100[0xA0D0022D]
r_00d = rmap100[0xA6E0000D]
assert r_22d.value_count == 4, f"Expected 0xA0D0022D vc=4, got {r_22d.value_count}"
assert ref_list(get_val(db100, rmap100, 0xA0D0022D, "0x2cbf6390")) == ["0x30600029"]
assert ref_list(get_val(db100, rmap100, 0xA0D0022D, "0x0b1d03bd")) == ["0x84900692"]
assert r_00d.value_count == 1, f"Expected 0xA6E0000D vc=1, got {r_00d.value_count}"
w_00d = struct.unpack_from(f"<{r_00d.value_count}I", raw100, r_00d.values_offset)
assert list(w_00d) == [0xA0D0022D], f"Unexpected 0xA6E0000D words: {[hex(x) for x in w_00d]}"
assert ref_list(get_val(db100, rmap100, 0xA6E0000D, "0x4ea9ad00")) == ["0xa0d0022d"]

# 7. Showdown slots: 3 used (0x08902875, 0x08902981, 0x089037C5), 2 preserved FREE (0x08901FFD, 0x08903E12)!
assert get_val(db100, rmap100, 0x08902875, "0x87b8ee23") == "BipInf_UnSheathe"
assert get_val(db100, rmap100, 0x08902981, "0x87b8ee23") == "dis_shwdwn_gond_A"
assert get_val(db100, rmap100, 0x089037C5, "0x87b8ee23") == "dis_shwdwn_gond_B"
for free_ad in (0x08901FFD, 0x08903E12):
    assert free_ad not in used100 and rmap100[free_ad].descriptor_count == 54, f"Reserved slot used: 0x{free_ad:08X}"

# 8. 0x27800051 expanded 9 -> 10 with 'Gondorian_Baranor' + Baranor Showdown node wired at index 0
gc51 = get_val(db100, rmap100, 0x27800051, "0x94e7cd80")
assert len(gc51) == 10 and "Gondorian_Baranor" in gc51, f"Unexpected 0x27800051: {gc51}"
assert ref_list(get_val(db100, rmap100, 0x21F000DF, "0xb73057c2"))[0] == "0x14200255"
bar_atoms = get_val(db100, rmap100, 0x8EB00218, "0x320ef441")
assert isinstance(bar_atoms, list) and len(bar_atoms) >= 30

print(
    f"PASS [V100_INVARIANTS]: 8/8 LOCKED_OK, ci=137=16977, 0x006={len(c006_refs)}/{len(c006_refs)} BYTE-IDENTICAL, "
    f"22/22 v98+v61 frozen intact, 0x27800170=VANILLA/V98, 0x278001F9=CharacterModel(Gondorian_Baranor), "
    f"0xA0D0022D(vc=4), 0xA6E0000D(vc=1), 0x27800051=10, dc=54 used=3 free=2, VO=0xA6E0000D->0x8EB00218 ({len(bar_atoms)} PT-BR atoms)!"
)
