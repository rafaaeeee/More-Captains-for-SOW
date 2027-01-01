"""Invariant verifier for v90 BossCaptains_Unified.arch06 (Baranor Stage 1 + 8/8 LOCKED_OK)."""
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
V90_DB = PROJECT_ROOT / "build_v90_final" / "unified" / "database" / "game" / "game.gamedb"
LOCK_JSON = Path(__file__).with_name("frozen_bosses_hashes.json")

raw90 = V90_DB.read_bytes()
raw89 = V89_DB.read_bytes()
db90 = gadb_read.Gadb.from_bytes(raw90, SCHEMA)
db89 = gadb_read.Gadb.from_bytes(raw89, SCHEMA)

conn = sqlite3.connect(str(V47_IDX))
rows = conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall()
conn.close()
ord_to_ref = {(ci, o): r for r, ci, o, _ in rows}
all_refs = {r for r, _, _, _ in rows}

rmap90, rmap89 = {}, {}
used90 = set()
for ci, cat in enumerate(db90.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap90[ref] = rec
            if rec.value_count > 0:
                for w in struct.unpack_from(f"<{rec.value_count}I", raw90, rec.values_offset):
                    if w in all_refs and w != ref:
                        used90.add(w)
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


def rec_bytes(raw, rec):
    return raw[rec.values_offset : rec.values_offset + rec.value_count * 4]


# 1. 8/8 LOCKED_OK cryptographic check
statuses = verify_frozen_bosses(raw90, LOCK_JSON, unlocked_bosses=set())
assert len(statuses) == 8, f"Expected 8 locked bosses, got {len(statuses)}"
for b, msg in statuses.items():
    assert "LOCKED_OK" in msg, f"Lock failed for {b}: {msg}"

# 2. Protected globals: ci=137==16977, 0x58F00105->0x08904250, 0x27800001 vanilla, 5 dc=54 free, 0x27800051 still 9 models
assert len(db90.categories[137].records) == 16977
assert [x["reference"] for x in get_val(db90, rmap90, 0x58F00105, "0xa7fe524e")] == ["0x08904250"]
assert rec_bytes(raw90, rmap90[0x27800001]) == rec_bytes(raw89, rmap89[0x27800001]), "0x27800001 MUTATED!"
for r in (0x08901FFD, 0x08902875, 0x08902981, 0x089037C5, 0x08903E12):
    assert r not in used90 and rmap90[r].descriptor_count == 54, f"dc=54 slot 0x{r:08X} compromised!"
m051 = get_val(db90, rmap90, 0x27800051, "0x94e7cd80")
assert isinstance(m051, list) and len(m051) == 9, f"0x27800051 count changed: {m051}"

# 3. Baranor Stage 1 invariants
wcl = [x["reference"] for x in get_val(db90, rmap90, 0x84200065, "0x7ab8b862")]
assert "0x1170003a" in wcl, "Baranor bundle 0x1170003A missing from World_Common_Load!"
assert get_val(db90, rmap90, 0x851000A5, "0x55ed7ab2")["reference"] == "0x21f000df", "0x851000A5 tree != 0x21F000DF"
assert get_val(db90, rmap90, 0x851000A5, "0x64a6c5c3")["reference"] == "0x40200017", "0x851000A5 ct != 0x40200017"
assert get_val(db90, rmap90, 0x851000A5, "0x2814f9a6") == "App_Name_Baranor"
assert get_val(db90, rmap90, 0x851000A5, "0x588838fb") is None

# Cloned tree persistence & siege capture rates
assert get_val(db90, rmap90, 0x21F000DF, "0x745c1217") is True, "CanBecomeFactionMember != True"
assert get_val(db90, rmap90, 0x21F000DF, "0xb515b665")["reference"] == "0x2f500000", "XPSetup != Orc"
assert get_val(db90, rmap90, 0x21F000DF, "0xc65536f9")["reference"] == "0x35200114", "Off_Rate mismatch"
assert get_val(db90, rmap90, 0x21F000DF, "0xca514967")["reference"] == "0x35200234", "Def_Rate mismatch"

# Original Minas Ithil tree & ct untouched (byte-identical to v89!)
assert rec_bytes(raw90, rmap90[0x21F00069]) == rec_bytes(raw89, rmap89[0x21F00069]), "0x21F00069 MUTATED!"
assert rec_bytes(raw90, rmap90[0x4020002F]) == rec_bytes(raw89, rmap89[0x4020002F]), "0x4020002F MUTATED!"

# Cloned HP = 18000.0 & linked in 0x48D00021
hp_val = get_val(db90, rmap90, 0x32600002, "0xbdd44fbb")
assert abs(hp_val - 18000.0) < 1e-3, f"Baranor HP mismatch: {hp_val}"
inv_stats = [x["reference"] for x in get_val(db90, rmap90, 0x48D00021, "0x88679579")]
assert "0x32600002" in inv_stats, "0x32600002 not linked in InventorySetup 0x48D00021!"

# Cloned AI.CharacterTypes alignment = PlayerFollower
assert get_val(db90, rmap90, 0x40200017, "0x667502e3")["reference"] == "0x64a0000b"
assert get_val(db90, rmap90, 0x40200017, "0x8ec536bc")["reference"] == "0x64a0000b"

# Army Screen role & pose selector
assert get_val(db90, rmap90, 0x3C500028, "0x4179dd96")["reference"] == "0x87a00333"
assert get_val(db90, rmap90, 0x3EB000FD, "0x2ef7ad51") == "UI_Orc_pr1_Inf_Idle_Subtle_A"
assert get_val(db90, rmap90, 0x0E500014, "0xf6bb663f")["reference"] == "0x3c500028"
assert get_val(db90, rmap90, 0x0E500014, "0x06e938d4")["reference"] == "0x3eb000fd"
for grp in (0x9BD00044, 0x9BD0003D, 0x9BD0003E, 0x9BD00088, 0x9BD00089):
    lst = [x["reference"] for x in get_val(db90, rmap90, grp, "0xa1894fc9")]
    assert "0x0e500014" in lst, f"0x0E500014 missing in UI group 0x{grp:08X}"

print("PASS [V90_INVARIANTS]: 8/8 LOCKED_OK + ci=137=16977 + 5x dc=54 free + 0x27800051=9 + Baranor Stage 1 OK!")
for b, msg in statuses.items():
    print(f"  {b:14s}: {msg}")
