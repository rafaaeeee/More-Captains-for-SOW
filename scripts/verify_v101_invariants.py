"""Invariant verifier for v101 BossCaptains_Unified.arch06 (base-campaign PT-BR voices + Super Armor States=[] + Resistant_Combat/Unbreakable)."""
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
V101_DB = PROJECT_ROOT / "build_v101_final" / "unified" / "database" / "game" / "game.gamedb"
LOCK_JSON = Path(__file__).with_name("frozen_bosses_hashes.json")

raw101 = V101_DB.read_bytes()
raw98 = V98_DB.read_bytes()
raw89 = V89_DB.read_bytes()
db101 = gadb_read.Gadb.from_bytes(raw101, SCHEMA)
db98 = gadb_read.Gadb.from_bytes(raw98, SCHEMA)
db89 = gadb_read.Gadb.from_bytes(raw89, SCHEMA)

conn = sqlite3.connect(str(V47_IDX))
rows = conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall()
conn.close()
ord_to_ref = {(ci, o): r for r, ci, o, _ in rows}
all_refs = {r for r, _, _, _ in rows}

rmap101, rmap98, rmap89 = {}, {}, {}
used101 = set()
for ci, cat in enumerate(db101.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap101[ref] = rec
            if rec.value_count > 0:
                for w in struct.unpack_from(f"<{rec.value_count}I", raw101, rec.values_offset):
                    if w in all_refs and w != ref:
                        used101.add(w)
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
statuses = verify_frozen_bosses(raw101, LOCK_JSON, unlocked_bosses=set())
assert len(statuses) == 8
for b, msg in statuses.items():
    assert "LOCKED_OK" in msg, f"Lock failed for {b}: {msg}"

# 2. ci=137 == 16977 & global invariants
assert len(db101.categories[137].records) == 16977
assert ref_list(get_val(db101, rmap101, 0x58F00105, "0xa7fe524e")) == ["0x08904250"]
assert rec_bytes(raw101, rmap101[0x08900001]) == rec_bytes(raw89, rmap89[0x08900001])
assert rec_bytes(raw101, rmap101[0x27800001]) == rec_bytes(raw89, rmap89[0x27800001])
assert rec_bytes(raw101, rmap101[0x76F00000]) == rec_bytes(raw89, rmap89[0x76F00000])
assert abs(get_val(db101, rmap101, 0x76F00000, "0x67b82581") - 0.5) < 1e-4

# 3. ZERO touch to entire Combat.Action.AudioKey (0x006) table vs v98!
c006_refs = [r for r in rmap98 if (r >> 20) == 0x006]
assert len(c006_refs) == 187
for r in c006_refs:
    assert rec_bytes(raw101, rmap101[r]) == rec_bytes(raw98, rmap98[r]), f"0x006 record mutated: 0x{r:08X}"

# 4. v98 Stage 2 + Fight Pit + v61 sealed nodes intact (0x48D00021 checked explicitly in step 7!)
frozen_v98 = [
    0x4A200031, 0x3910008C, 0x571000D7, 0x8B400061, 0x17800032, 0x3150004C, 0x3BF0000C,
    0x3910005E, 0x39100087, 0x68100060,
    0x40200017, 0x6E40001F, 0x6E400929,
    0x14200165, 0x142001D5, 0x1420020F, 0x14200210, 0x1420021C, 0x142004E7,
    0x52C000C3, 0x52C0007E,
]
for r in frozen_v98:
    assert rec_bytes(raw101, rmap101[r]) == rec_bytes(raw98, rmap98[r]), f"v98 record changed: 0x{r:08X}"

# 5. v100 boot-crash fix & hygienic hooks preserved
assert rec_bytes(raw101, rmap101[0x27800170]) == rec_bytes(raw98, rmap98[0x27800170])
assert get_val(db101, rmap101, 0x278001F9, "0xc2aa6115") == "CharacterModel"
assert get_val(db101, rmap101, 0x278001F9, "0x94e7cd80") == "Gondorian_Baranor"
assert ref_list(get_val(db101, rmap101, 0x30600029, "0xf9408122")) == ["0x278001f9"]
assert rmap101[0xA0D0022D].value_count == 4
assert rmap101[0xA6E0000D].value_count == 1
assert ref_list(get_val(db101, rmap101, 0xA6E0000D, "0x4ea9ad00")) == ["0xa0d0022d"]

# 6. v101 base-campaign PT-BR voices (10 atoms from presentations_ptbr.arch06) + 0x84900691 -> 0x8EB01F02
expected_base = {
    "dx_pr_sh_NPCSavior_Baranor_01", "dx_pr_sh_NPCSavior_Baranor_02", "dx_pr_sh_NPCSavior_Baranor_03",
    "dx_pr_sh_NPCSavior_Baranor_04", "dx_pr_sh_NPCSavior_Baranor_05", "dx_pr_sh_NPCSavior_Baranor_06",
    "dx_Go015_010_020_Baranor", "dx_Go015_120_010_Baranor", "dx_GoS02_010_020_Baranor", "dx_Sh02_020_020_Baranor",
}
bar_atoms = get_val(db101, rmap101, 0x8EB00218, "0x320ef441")
assert isinstance(bar_atoms, list) and len(bar_atoms) == 10 and set(bar_atoms) == expected_base, f"Bad atoms: {bar_atoms}"
assert ref_list(get_val(db101, rmap101, 0x84900691, "0x55d509e8")) == ["0x8eb01f02"]

# 7. v101 Super Armor: 0x21F000DF.0x540E3618 == [] + Item_Resistant_Combat & Unbreakable in BOTH 0x48D00021 lists (NO 0x6E4001C8!)
assert ref_list(get_val(db101, rmap101, 0x21F000DF, "0x540e3618")) == [], f"States not cleared: {get_val(db101, rmap101, 0x21F000DF, '0x540e3618')}"
for lhash in ("0x4877a6c8", "0x84385676"):
    cur_it = set(ref_list(get_val(db101, rmap101, 0x48D00021, lhash)))
    prev_it = set(ref_list(get_val(db98, rmap98, 0x48D00021, lhash)))
    assert prev_it.issubset(cur_it), f"Lost item on 0x48D00021.{lhash}"
    assert "0x6e40078f" in cur_it and "0x6e400ab9" in cur_it and "0x6e4000e3" in cur_it
    assert "0x6e4001c8" not in cur_it, "Item_SkipOnFireState must NOT be present!"

# 8. Showdown slots (3 used, 2 free) + 0x27800051 == 10
assert get_val(db101, rmap101, 0x08902875, "0x87b8ee23") == "BipInf_UnSheathe"
assert get_val(db101, rmap101, 0x08902981, "0x87b8ee23") == "dis_shwdwn_gond_A"
assert get_val(db101, rmap101, 0x089037C5, "0x87b8ee23") == "dis_shwdwn_gond_B"
for free_ad in (0x08901FFD, 0x08903E12):
    assert free_ad not in used101 and rmap101[free_ad].descriptor_count == 54
gc51 = get_val(db101, rmap101, 0x27800051, "0x94e7cd80")
assert len(gc51) == 10 and "Gondorian_Baranor" in gc51

print(
    f"PASS [V101_INVARIANTS]: 8/8 LOCKED_OK, ci=137=16977, 0x006={len(c006_refs)}/{len(c006_refs)} BYTE-IDENTICAL, "
    f"21/21 v98+v61 frozen intact, 0x27800170=VANILLA/V98, 0x278001F9=CharacterModel, "
    f"0xA0D0022D(vc=4), 0xA6E0000D(vc=1), 0x8EB00218=10 base PT-BR atoms, 0x84900691->0x8EB01F02, "
    f"0x21F000DF.0x540E3618=[], 0x48D00021 has Resistant_Combat+Unbreakable+Immune_Fire (NO SkipOnFire), "
    f"0x27800051=10, dc=54 used=3 free=2!"
)
