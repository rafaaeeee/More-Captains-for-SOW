"""Invariant verifier for v109 BossCaptains_Unified.arch06 (Castamir #11: 135k HP, Super Armor, Execs, 7/7 GVM=1 VO, 10/10 LOCKED_OK)."""
from __future__ import annotations

import sqlite3
import struct
import sys
from pathlib import Path

sys.path.insert(0, r"C:\Users\Rafael\.gemini\config\skills\shadow-of-war-modding\references\lordmonstey\sow-weapon-modding-guide\tools")
import archive_read
import gadb_read
sys.path.insert(0, r"C:\Users\Rafael\.gemini\config\skills\sow-fast-workbench\scripts")
from fast_gadb import FastGadb

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blindagem_guard import verify_frozen_bosses

SCHEMA = Path(r"C:\Users\Rafael\.gemini\config\skills\shadow-of-war-modding\references\lordmonstey\sow-weapon-modding-guide\schema\field_names.json")
V47_IDX = Path(r"C:\Users\Rafael\.gemini\antigravity\scratch\balrog-mod\cache\sow_index_v4_7.sqlite")
PROJECT_ROOT = Path(r"C:\Users\Rafael\Desktop\Projetos Pendentes\WitchKing_Captain_Mod")
GAME_DIR = Path(r"D:\SteamLibrary\steamapps\common\ShadowOfWar")
V89_DB = PROJECT_ROOT / "build_v89_final" / "unified" / "database" / "game" / "game.gamedb"
V108_DB = PROJECT_ROOT / "build_v108_final" / "unified" / "database" / "game" / "game.gamedb"
V109_DB = PROJECT_ROOT / "build_v109_final" / "unified" / "database" / "game" / "game.gamedb"
LOCK_JSON = Path(__file__).with_name("frozen_bosses_hashes.json")

raw109 = V109_DB.read_bytes()
raw108 = V108_DB.read_bytes()
raw89 = V89_DB.read_bytes()
db109 = gadb_read.Gadb.from_bytes(raw109, SCHEMA)
db108 = gadb_read.Gadb.from_bytes(raw108, SCHEMA)
db89 = gadb_read.Gadb.from_bytes(raw89, SCHEMA)
fg109 = FastGadb(V109_DB, V47_IDX)

conn = sqlite3.connect(str(V47_IDX))
rows = conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall()
conn.close()
ord_to_ref = {(ci, o): r for r, ci, o, _ in rows}
all_refs = {r for r, _, _, _ in rows}

rmap109, rmap108, rmap89 = {}, {}, {}
used109 = set()
for ci, cat in enumerate(db109.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap109[ref] = rec
            if rec.value_count > 0:
                for w in struct.unpack_from(f"<{rec.value_count}I", raw109, rec.values_offset):
                    if w in all_refs:
                        used109.add(w)
for ci, cat in enumerate(db108.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap108[ref] = rec
for ci, cat in enumerate(db89.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap89[ref] = rec

def fhi(f): return int(f["hash"], 16)
def fdict(db, rmap, ref): return {fhi(f): f for f in db.fields(rmap[ref])}
def list_refs(db, rmap, ref, fh):
    f = fdict(db, rmap, ref).get(fh)
    return [x for x in f.get("raw_words", []) if x not in (0xFFFFFFFF, 0)] if f else []
def scalar_word(db, rmap, ref, fh):
    f = fdict(db, rmap, ref).get(fh)
    return f["raw_words"][0] if (f and f.get("raw_words")) else None
def s_at(off):
    if off < fg109.pool_size:
        ao = fg109.pool_start + off
        e = fg109.raw.find(b"\x00", ao, fg109.pool_end)
        return bytes(fg109.raw[ao:e]).decode("utf-8", errors="replace") if e >= 0 else f"<{off}>"
    return f"<extra:{off}>"
def rec_bytes(raw, rec): return raw[rec.values_offset : rec.values_offset + rec.value_count * 4]
def fnv1_32(s: str) -> int:
    h = 2166136261
    for b in s.lower().encode("ascii"):
        h = ((h * 16777619) ^ b) & 0xFFFFFFFF
    return h

# 1. 10/10 sealed bosses LOCKED_OK
locks = verify_frozen_bosses(raw109, LOCK_JSON, None)
assert len(locks) == 10 and all("LOCKED_OK" in m for m in locks.values()), locks

# 2. Global invariants
assert len(db109.categories[137].records) == 16977
recs_006 = [r for r in rmap109 if (r >> 20) == 0x006]
assert len(recs_006) == 187
for r in recs_006:
    assert rec_bytes(raw109, rmap109[r]) == rec_bytes(raw89, rmap89[r])
dc54_free = [r for r, rec in rmap109.items() if (r >> 20) == 0x089 and rec.descriptor_count == 54 and r not in used109]
assert 0x08901FFD in dc54_free and 0x08903E12 in dc54_free

# 3. Protected RO / shared records intact vs v108
for ro in (0x27800001, 0x278004C7, 0x08900001, 0x76F00000, 0x32600025, 0x326001C9, 0x326001CA, 0x142000C7, 0x142001A0, 0x142000F8, 0x14200195, 0x1420018C, 0x3C500035, 0x3EB000FD):
    assert rec_bytes(raw109, rmap109[ro]) == rec_bytes(raw108, rmap108[ro]), f"RO mutated: 0x{ro:08X}"

# 4. World_Common_Load = 15 (includes Castamir 0x11700040) & 0x27800051 = 12
wcl = list_refs(db109, rmap109, 0x84200065, 0x7AB8B862)
assert len(wcl) == 15 and 0x11700040 in wcl, f"Bad WCL: {len(wcl)}"
gc51 = [s_at(x) for x in list_refs(db109, rmap109, 0x27800051, 0x94E7CD80)]
assert len(gc51) == 12 and "Gondorian_Castamir" in gc51, gc51

# 5. Castamir Stats (135k HP, 8k M, 5.5k R), Inventory & Super Armor Tree
assert abs(fdict(db109, rmap109, 0x3260000A)[0xBDD44FBB]["value"] - 135000.0) < 0.01
assert abs(fdict(db109, rmap109, 0x3260000D)[0xBDD44FBB]["value"] - 8000.0) < 0.01
assert abs(fdict(db109, rmap109, 0x3260000E)[0xBDD44FBB]["value"] - 5500.0) < 0.01
for lh in (0x4877A6C8, 0x84385676):
    inv = list_refs(db109, rmap109, 0x48D00058, lh)
    assert 0x6E4011DB in inv and 0x6E400C3B in inv and 0x6E400C3C in inv
    assert 0x6E400E50 not in inv and 0x6E401417 not in inv and 0x6E400D07 not in inv
    assert 0xA85000FC not in inv and 0xA85000FD not in inv

recoils = list_refs(db109, rmap109, 0x21F00106, 0x8BE6057F)
assert all(bad not in recoils for bad in (0x142003D8, 0x14200445, 0x1420005D))
assert scalar_word(db109, rmap109, 0x21F00106, 0x540E3618) == 0xFFFFFFFF
assert fdict(db109, rmap109, 0x21F00106)[0x3B143CD9]["value"] is True
nodes = list_refs(db109, rmap109, 0x21F00106, 0xC016C081)
assert nodes[:3] == [0x142000F8, 0x142003EC, 0x142003EA], [hex(x) for x in nodes[:5]]
assert all(bad not in nodes for bad in (0x1420052E, 0x1420040E, 0x14200347, 0x14200029, 0x14200594))

# 6. 7/7 Combat VO atoms verified GVM=1 in global_vox_metadata.bnk + silent Showdown
oodle = archive_read.Monstey_Oodle(GAME_DIR / "x64" / "oo2core_5_win64.dll")
ar = archive_read.Monstey_Archive(GAME_DIR / "soundbundles.arch06")
gvm = b"".join(ar.chunks(ar.find("sound/englishus/global_vox_metadata.bnk"), oodle))
cbt_atoms = [s_at(a) for a in list_refs(db109, rmap109, 0x8EB00E1C, 0x320EF441)]
assert len(cbt_atoms) == 7 and len(set(cbt_atoms)) == 7, cbt_atoms
assert all(struct.pack("<I", fnv1_32(nm)) in gvm for nm in cbt_atoms), cbt_atoms
assert list_refs(db109, rmap109, 0x8EB00155, 0x320EF441) == []

print("PASS [V109_INVARIANTS]")
print(f"  LOCKED_BOSSES=10/10 | ci137=16977 | 0x006=187/187 | dc54_free={len(dc54_free)}")
print(f"  WCL={len(wcl)} | GC51={len(gc51)} | CASTAMIR_HP=135000 | DMG=8000/5500")
print(f"  CBT_GVM=7/7 VERIFIED | SHWDN=0x8EB00155(silent)")
