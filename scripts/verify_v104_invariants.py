"""Invariant verifier for v104 BossCaptains_Unified.arch06 (Captain #10 Idril + 9/9 sealed bosses)."""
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
V103_DB = PROJECT_ROOT / "build_v103_final" / "unified" / "database" / "game" / "game.gamedb"
V104_DB = PROJECT_ROOT / "build_v104_final" / "unified" / "database" / "game" / "game.gamedb"
LOCK_JSON = Path(__file__).with_name("frozen_bosses_hashes.json")

raw104 = V104_DB.read_bytes()
raw103 = V103_DB.read_bytes()
raw89 = V89_DB.read_bytes()
db104 = gadb_read.Gadb.from_bytes(raw104, SCHEMA)
db103 = gadb_read.Gadb.from_bytes(raw103, SCHEMA)
db89 = gadb_read.Gadb.from_bytes(raw89, SCHEMA)

conn = sqlite3.connect(str(V47_IDX))
rows = conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall()
conn.close()
ord_to_ref = {(ci, o): r for r, ci, o, _ in rows}
all_refs = {r for r, _, _, _ in rows}

rmap104, rmap103, rmap89 = {}, {}, {}
used104 = set()
for ci, cat in enumerate(db104.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap104[ref] = rec
            if rec.value_count > 0:
                for w in struct.unpack_from(f"<{rec.value_count}I", raw104, rec.values_offset):
                    if w in all_refs and w != ref:
                        used104.add(w)
for ci, cat in enumerate(db103.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap103[ref] = rec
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


# 1. All 9 sealed bosses LOCKED_OK (including Baranor!)
statuses = verify_frozen_bosses(raw104, LOCK_JSON, unlocked_bosses=set())
assert len(statuses) == 9
for b, msg in statuses.items():
    assert "LOCKED_OK" in msg, f"Lock failed for {b}: {msg}"

# 2. Global invariants & ZERO touch to 0x006 (187/187 vs v103!)
assert len(db104.categories[137].records) == 16977
assert rec_bytes(raw104, rmap104[0x08900001]) == rec_bytes(raw89, rmap89[0x08900001])
assert rec_bytes(raw104, rmap104[0x27800001]) == rec_bytes(raw89, rmap89[0x27800001])
assert rec_bytes(raw104, rmap104[0x76F00000]) == rec_bytes(raw89, rmap89[0x76F00000])
assert abs(get_val(db104, rmap104, 0x76F00000, "0x67b82581") - 0.5) < 1e-4
assert rec_bytes(raw104, rmap104[0x4A200031]) == rec_bytes(raw103, rmap103[0x4A200031])
assert rec_bytes(raw104, rmap104[0x571000D7]) == rec_bytes(raw103, rmap103[0x571000D7])

c006_refs = [r for r in rmap103 if (r >> 20) == 0x006]
assert len(c006_refs) == 187
for r in c006_refs:
    assert rec_bytes(raw104, rmap104[r]) == rec_bytes(raw103, rmap103[r]), f"0x006 mutated: 0x{r:08X}"

# 3. World_Common_Load == 14 (Idril included!)
wcl = ref_list(get_val(db104, rmap104, 0x84200065, "0x7ab8b862"))
assert len(wcl) == 14 and "0x11700038" in wcl, f"WCL bad: {wcl}"

# 4. Idril 0x27800334 (CharacterModel), 0xA6E00014 (dc=1), 0xA0D00348 (vc=4), 0x27800051 == 11
assert get_val(db104, rmap104, 0x27800334, "0xc2aa6115") == "CharacterModel"
assert get_val(db104, rmap104, 0x27800334, "0x94e7cd80") == "Gondorian_Idril"
assert rmap104[0xA6E00014].descriptor_count == 1
assert ref_list(get_val(db104, rmap104, 0xA6E00014, "0x4ea9ad00")) == ["0xa0d00348"]
assert rmap104[0xA0D00348].value_count == 4
gc51 = get_val(db104, rmap104, 0x27800051, "0x94e7cd80")
assert len(gc51) == 11 and "Gondorian_Idril" in gc51

# 5. Combat.Tree:AI_Gondorian_Idril [0x21F00026]
assert ref_list(get_val(db104, rmap104, 0x21F00026, "0x540e3618")) == []
assert ref_list(get_val(db104, rmap104, 0x21F00026, "0x339a9805")) == []
assert get_val(db104, rmap104, 0x21F00026, "0x3b143cd9") is True
assert ref_list(get_val(db104, rmap104, 0x21F00026, "0xacdeb7b3")) == ["0x64800070"]

# 6. InventorySetup:AI_Gondorian_Idril [0x48D0000E]
for lhash in ("0x4877a6c8", "0x84385676"):
    its = set(ref_list(get_val(db104, rmap104, 0x48D0000E, lhash)))
    for req in ("0x6e40080d", "0x6e40078f", "0x6e400ab9", "0x6e4000e3", "0x6e400397", "0x6e40091e", "0x6e400b71", "0xa85000fc", "0xa85000fd"):
        assert req in its, f"Missing {req} in 0x48D0000E.{lhash}"
    assert "0x6e4001c8" not in its, "SkipOnFire leaked!"
    assert "0x6e401417" not in its, "InfiniteBleedOut leaked!"
assert get_val(db104, rmap104, 0x32600005, "0xbdd44fbb") == 90000.0
assert get_val(db104, rmap104, 0x32600006, "0xbdd44fbb") == 7500.0
assert get_val(db104, rmap104, 0x32600009, "0xbdd44fbb") == 5500.0

# 7. Idril curated PT-BR lines: 11 combat atoms (0x8EB00D32) + 8 Showdown atoms (0x8EB0000D)
expected_cbt = {
    "dx_In01_125_010_Idril", "dx_Go01_010a_170_Idril", "dx_Go01_010a_150_Idril",
    "dx_Go05_040a_010_Idril", "dx_In01_127_010_Idril", "dx_In01_127_030_Idril",
    "dx_Go01_010_130_Idril", "dx_Go03_030c_040_Idril", "dx_GoS03_060_010_Idril",
    "dx_g_cbt_NPCBleed_Idril_04", "dx_g_cbt_NPCBleed_Idril_06",
}
expected_shwdn = {
    "dx_pr_sh_NPCSavior_Idril_02", "dx_pr_sh_NPCSavior_Idril_06",
    "dx_In01_125_010_Idril", "dx_Go01_010a_150_Idril", "dx_Go05_040a_010_Idril",
    "dx_In01_127_010_Idril", "dx_In01_127_030_Idril", "dx_GoS03_060_010_Idril",
}
cbt_atoms = get_val(db104, rmap104, 0x8EB00D32, "0x320ef441")
shwdn_atoms = get_val(db104, rmap104, 0x8EB0000D, "0x320ef441")
assert isinstance(cbt_atoms, list) and len(cbt_atoms) == 11 and set(cbt_atoms) == expected_cbt
assert isinstance(shwdn_atoms, list) and len(shwdn_atoms) == 8 and set(shwdn_atoms) == expected_shwdn
assert get_val(db104, rmap104, 0x8EB0000D, "0x0fffbed5") == 3
assert get_val(db104, rmap104, 0x8EB0000D, "0xb0913038") == ""
assert get_val(db104, rmap104, 0x8EB0000D, "0x4712593b") == 1100.0
assert get_val(db104, rmap104, 0x8EB0000D, "0xc0efbe12") == 1
assert get_val(db104, rmap104, 0x8EB0000D, "0x867e6d63") is True
assert get_val(db104, rmap104, 0x8EB0000D, "0x96d5312c") is True
assert get_val(db104, rmap104, 0x3EB00143, "0x2ef7ad51") == "Fem_Base02_Idle"

# 8. Showdown dc=54: 3 reused (RO), 2 STILL FREE!
for free_ad in (0x08901FFD, 0x08903E12):
    assert free_ad not in used104 and rmap104[free_ad].descriptor_count == 54

print(
    "PASS [V104_INVARIANTS]: 9/9 LOCKED_OK, ci=137=16977, 0x006=187/187 BYTE-IDENTICAL, "
    "WCL=14 (incl. Idril), 0x27800334=CharacterModel, 0xA6E00014(dc=1)->0xA0D00348(vc=4), "
    "0x8EB00D32=11 curated combat atoms, 0x8EB0000D=8 curated Showdown atoms (prio=3, anim=''), "
    "0x21F00026 States=[] WS=[] Pit=True, 0x48D0000E hair+SA+imm (0 SkipOnFire/InfBleed), "
    "UI=Fem_Base02_Idle, 0x27800051=11, dc=54 used=3 free=2!"
)
