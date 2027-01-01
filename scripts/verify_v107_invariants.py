"""Invariant verifier for v107 BossCaptains_Unified.arch06 (Idril #10: Axe RWD fix + 10/10 GVM=1 VO + 9/9 LOCKED_OK)."""
from __future__ import annotations

import sqlite3
import struct
import sys
from pathlib import Path

sys.path.insert(0, r"C:\Users\Rafael\.gemini\config\skills\shadow-of-war-modding\references\lordmonstey\sow-weapon-modding-guide\tools")
import gadb_read, archive_read
sys.path.insert(0, r"C:\Users\Rafael\.gemini\config\skills\sow-fast-workbench\scripts")
from fast_gadb import FastGadb

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blindagem_guard import verify_frozen_bosses

SCHEMA = Path(r"C:\Users\Rafael\.gemini\config\skills\shadow-of-war-modding\references\lordmonstey\sow-weapon-modding-guide\schema\field_names.json")
V47_IDX = Path(r"C:\Users\Rafael\.gemini\antigravity\scratch\balrog-mod\cache\sow_index_v4_7.sqlite")
PROJECT_ROOT = Path(r"C:\Users\Rafael\Desktop\Projetos Pendentes\WitchKing_Captain_Mod")
GAME_DIR = Path(r"D:\SteamLibrary\steamapps\common\ShadowOfWar")
V89_DB = PROJECT_ROOT / "build_v89_final" / "unified" / "database" / "game" / "game.gamedb"
V106_DB = PROJECT_ROOT / "build_v106_final" / "unified" / "database" / "game" / "game.gamedb"
V107_DB = PROJECT_ROOT / "build_v107_final" / "unified" / "database" / "game" / "game.gamedb"
LOCK_JSON = Path(__file__).with_name("frozen_bosses_hashes.json")

raw107 = V107_DB.read_bytes()
raw106 = V106_DB.read_bytes()
raw89 = V89_DB.read_bytes()
db107 = gadb_read.Gadb.from_bytes(raw107, SCHEMA)
db106 = gadb_read.Gadb.from_bytes(raw106, SCHEMA)
db89 = gadb_read.Gadb.from_bytes(raw89, SCHEMA)
fg107 = FastGadb(V107_DB, V47_IDX)

conn = sqlite3.connect(str(V47_IDX))
rows = conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall()
conn.close()
ord_to_ref = {(ci, o): r for r, ci, o, _ in rows}
all_refs = {r for r, _, _, _ in rows}

rmap107, rmap106, rmap89 = {}, {}, {}
used107 = set()
for ci, cat in enumerate(db107.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap107[ref] = rec
            if rec.value_count > 0:
                for w in struct.unpack_from(f"<{rec.value_count}I", raw107, rec.values_offset):
                    if w in all_refs: used107.add(w)
for ci, cat in enumerate(db106.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None: rmap106[ref] = rec
for ci, cat in enumerate(db89.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None: rmap89[ref] = rec

def fhi(f): return int(f["hash"], 16)
def fdict(db, rmap, ref): return {fhi(f): f for f in db.fields(rmap[ref])}
def list_refs(db, rmap, ref, fh):
    f = fdict(db, rmap, ref).get(fh)
    return [x for x in f.get("raw_words", []) if x not in (0xFFFFFFFF, 0)] if f else []
def scalar_word(db, rmap, ref, fh):
    f = fdict(db, rmap, ref).get(fh)
    return f["raw_words"][0] if (f and f.get("raw_words")) else None
def s_at(off):
    if off < fg107.pool_size:
        ao = fg107.pool_start + off
        e = fg107.raw.find(b"\x00", ao, fg107.pool_end)
        return bytes(fg107.raw[ao:e]).decode("utf-8", errors="replace") if e >= 0 else f"<{off}>"
    return f"<extra:{off}>"
def rec_bytes(raw, rec): return raw[rec.values_offset : rec.values_offset + rec.value_count * 4]
def fnv1_32(s: str) -> int:
    h = 2166136261
    for b in s.lower().encode("ascii"):
        h = ((h * 16777619) ^ b) & 0xFFFFFFFF
    return h

# 1. 9/9 sealed bosses LOCKED_OK
locks = verify_frozen_bosses(raw107, LOCK_JSON, None)
assert len(locks) == 9 and all("LOCKED_OK" in m for m in locks.values()), locks

# 2. Global invariants
assert len(db107.categories[137].records) == 16977
recs_006 = [r for r in rmap107 if (r >> 20) == 0x006]
assert len(recs_006) == 187
for r in recs_006:
    assert rec_bytes(raw107, rmap107[r]) == rec_bytes(raw89, rmap89[r])
dc54_free = [r for r, rec in rmap107.items() if (r >> 20) == 0x089 and rec.descriptor_count == 54 and r not in used107]
assert 0x08901FFD in dc54_free and 0x08903E12 in dc54_free

# 3. Original Axe RWD/Item & key v106 nodes intact vs v106
for ro in (0x186000A7, 0x6E400E50, 0x08900001, 0x27800001, 0x52C0007E, 0x142000F8, 0x14200195, 0x142002C9, 0x142004E7, 0x14200318, 0x14200325, 0x1420037E):
    assert rec_bytes(raw107, rmap107[ro]) == rec_bytes(raw106, rmap106[ro]), f"RO mutated: 0x{ro:08X}"

# 4. Cloned Axe RWD (0x186000B5) & Item (0x6E400022)
assert scalar_word(db107, rmap107, 0x186000B5, 0xE12237CD) == 0x50D00009
assert fdict(db107, rmap107, 0x186000B5)[0xA7DA07BD]["value"]["components"] == [300.0, 2500.0]
assert scalar_word(db107, rmap107, 0x6E400022, 0x328CA2CD) == 0x186000B5
for lh in (0x4877A6C8, 0x84385676):
    inv = list_refs(db107, rmap107, 0x48D0000E, lh)
    assert 0x6E400022 in inv and 0x6E400E50 not in inv
    assert 0x6E400011 in inv and 0x6E40080D in inv and 0x6E400C3B in inv and 0x6E400C3C in inv
assert scalar_word(db107, rmap107, 0x932004B2, 0xB1B44A0F) == 0x6E400022
assert scalar_word(db107, rmap107, 0x932004B2, 0x5921EC7F) == 0x64A0000B

# 5. 10/10 Combat VO atoms verified GVM=1 in global_vox_metadata.bnk + Showdown intact
oodle = archive_read.Monstey_Oodle(GAME_DIR / "x64" / "oo2core_5_win64.dll")
ar = archive_read.Monstey_Archive(GAME_DIR / "soundbundles.arch06")
gvm = b"".join(ar.chunks(ar.find("sound/englishus/global_vox_metadata.bnk"), oodle))

cbt_atoms = [s_at(a) for a in list_refs(db107, rmap107, 0x8EB00D32, 0x320EF441)]
assert len(cbt_atoms) == 10 and len(set(cbt_atoms)) == 10, cbt_atoms
gvm_ok = [struct.pack("<I", fnv1_32(nm)) in gvm for nm in cbt_atoms]
assert all(gvm_ok), f"Some combat atoms not in GVM: {list(zip(cbt_atoms, gvm_ok))}"

sh_atoms = [s_at(a) for a in list_refs(db107, rmap107, 0x8EB0000D, 0x320EF441)]
assert sorted(sh_atoms) == ["dx_pr_sh_NPCSavior_Idril_02", "dx_pr_sh_NPCSavior_Idril_03", "dx_pr_sh_NPCSavior_Idril_06"]

print("PASS [V107_INVARIANTS]")
print(f"  LOCKED_BOSSES=9/9 | ci137=16977 | 0x006=187/187 | dc54_free={len(dc54_free)}")
print(f"  AXE_RWD=0x186000B5 (TotallyAccurate, [300,2500]) | AXE_ITEM=0x6E400022 (orig RO)")
print(f"  CBT_GVM=10/10 VERIFIED | SHWDN={len(sh_atoms)}")
