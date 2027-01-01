"""Invariant verifier for v105 BossCaptains_Unified.arch06 (Captain #10 Idril complete + 9/9 sealed bosses)."""
from __future__ import annotations

import sqlite3
import struct
import sys
from pathlib import Path

sys.path.insert(0, r"C:\Users\Rafael\.gemini\config\skills\shadow-of-war-modding\references\lordmonstey\sow-weapon-modding-guide\tools")
import gadb_read
sys.path.insert(0, r"C:\Users\Rafael\.gemini\config\skills\sow-fast-workbench\scripts")
from fast_gadb import FastGadb

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blindagem_guard import verify_frozen_bosses

SCHEMA = Path(r"C:\Users\Rafael\.gemini\config\skills\shadow-of-war-modding\references\lordmonstey\sow-weapon-modding-guide\schema\field_names.json")
V47_IDX = Path(r"C:\Users\Rafael\.gemini\antigravity\scratch\balrog-mod\cache\sow_index_v4_7.sqlite")
PROJECT_ROOT = Path(r"C:\Users\Rafael\Desktop\Projetos Pendentes\WitchKing_Captain_Mod")
V89_DB = PROJECT_ROOT / "build_v89_final" / "unified" / "database" / "game" / "game.gamedb"
V104_DB = PROJECT_ROOT / "build_v104_final" / "unified" / "database" / "game" / "game.gamedb"
V105_DB = PROJECT_ROOT / "build_v105_final" / "unified" / "database" / "game" / "game.gamedb"
LOCK_JSON = Path(__file__).with_name("frozen_bosses_hashes.json")

raw105 = V105_DB.read_bytes()
raw104 = V104_DB.read_bytes()
raw89 = V89_DB.read_bytes()
db105 = gadb_read.Gadb.from_bytes(raw105, SCHEMA)
db104 = gadb_read.Gadb.from_bytes(raw104, SCHEMA)
db89 = gadb_read.Gadb.from_bytes(raw89, SCHEMA)
fg105 = FastGadb(V105_DB, V47_IDX)

conn = sqlite3.connect(str(V47_IDX))
rows = conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall()
conn.close()
ord_to_ref = {(ci, o): r for r, ci, o, _ in rows}
all_refs = {r for r, _, _, _ in rows}

rmap105, rmap104, rmap89 = {}, {}, {}
used105 = set()
for ci, cat in enumerate(db105.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap105[ref] = rec
            if rec.value_count > 0:
                for w in struct.unpack_from(f"<{rec.value_count}I", raw105, rec.values_offset):
                    if w in all_refs:
                        used105.add(w)
for ci, cat in enumerate(db104.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap104[ref] = rec
for ci, cat in enumerate(db89.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap89[ref] = rec

def fhi(f): return int(f["hash"], 16)
def fdict(db, rmap, ref):
    return {fhi(f): f for f in db.fields(rmap[ref])}
def list_refs(db, rmap, ref, fh):
    f = fdict(db, rmap, ref).get(fh)
    return [x for x in f.get("raw_words", []) if x not in (0xFFFFFFFF, 0)] if f else []
def scalar_word(db, rmap, ref, fh):
    f = fdict(db, rmap, ref).get(fh)
    return f["raw_words"][0] if (f and f.get("raw_words")) else None
def s_at(off):
    if off < fg105.pool_size:
        ao = fg105.pool_start + off
        e = fg105.raw.find(b"\x00", ao, fg105.pool_end)
        return bytes(fg105.raw[ao:e]).decode("utf-8", errors="replace") if e >= 0 else f"<{off}>"
    return f"<extra:{off}>"
def rec_bytes(raw, rec):
    return raw[rec.values_offset : rec.values_offset + rec.value_count * 4]

# 1. 9/9 sealed bosses LOCKED_OK
locks = verify_frozen_bosses(raw105, LOCK_JSON, None)
assert len(locks) == 9 and all("LOCKED_OK" in m for m in locks.values()), f"Lock failure: {locks}"

# 2. ci=137 unchanged (16977), 0x006 187/187 byte-identical, 2 free dc=54 slots
assert len(db105.categories[137].records) == 16977, len(db105.categories[137].records)
recs_006 = [r for r in rmap105 if (r >> 20) == 0x006]
assert len(recs_006) == 187, len(recs_006)
for r in recs_006:
    assert rec_bytes(raw105, rmap105[r]) == rec_bytes(raw89, rmap89[r]), f"0x006 mutated: 0x{r:08X}"

dc54_free = [r for r, rec in rmap105.items() if (r >> 20) == 0x089 and rec.descriptor_count == 54 and r not in used105]
assert 0x08901FFD in dc54_free and 0x08903E12 in dc54_free and len(dc54_free) >= 2, f"dc54 free bad: {[hex(x) for x in dc54_free]}"

# 3. Protected RO records byte-identical to v104
for ro in (0x52C0007E, 0x52C00022, 0x186000A7, 0x142000F8, 0x4A200031, 0x571000D7, 0x08900001, 0x27800001):
    assert rec_bytes(raw105, rmap105[ro]) == rec_bytes(raw104, rmap104[ro]), f"RO mutated: 0x{ro:08X}"
assert abs(fdict(db105, rmap105, 0x76F00000)[0x67B82581]["value"] - 0.5) < 1e-4

# 4. Super Armor & InventorySetup on Idril
recoils = list_refs(db105, rmap105, 0x21F00026, 0x8BE6057F)
assert recoils == [0x142003B6, 0x142004E7, 0x1420055B, 0x14200384], f"Bad recoils: {[hex(x) for x in recoils]}"
for bad in (0x142003D8, 0x14200445, 0x1420005D):
    assert bad not in recoils
assert scalar_word(db105, rmap105, 0x21F00026, 0x9C6644DA) == 0x3AA0000D
assert scalar_word(db105, rmap105, 0x21F00026, 0x308F091F) == 0xFFFFFFFF
assert scalar_word(db105, rmap105, 0x21F00026, 0xFD00997D) == 0xFFFFFFFF
assert scalar_word(db105, rmap105, 0x21F00026, 0xC4BFB7C9) == 0xFFFFFFFF
assert scalar_word(db105, rmap105, 0x21F00026, 0x30C0534A) == 0x70E00000
assert scalar_word(db105, rmap105, 0x21F00026, 0xBF882C20) == 0x8D70000A
assert scalar_word(db105, rmap105, 0x21F00026, 0x82279A03) == 0x7F200014

for lh in (0x4877A6C8, 0x84385676):
    inv = list_refs(db105, rmap105, 0x48D0000E, lh)
    assert 0xA85000FC not in inv and 0xA85000FD not in inv
    for need in (0x6E40080D, 0x6E400E50, 0x6E400C3B, 0x6E400C3C, 0x6E4001DE, 0x6E400132, 0x6E401025, 0x6E400612, 0x6E40078F, 0x6E400AB9):
        assert need in inv, f"Missing 0x{need:08X} in 0x48D0000E.0x{lh:08X}"

# 5. Combat.Tree ordering, ThrowingAxe 4-25m, Sup_Smoke PF-safe, High Executions
nodes = list_refs(db105, rmap105, 0x21F00026, 0xC016C081)
assert nodes[:5] == [0x14200311, 0x14200278, 0x142000F8, 0x14200252, 0x14200250], [hex(x) for x in nodes[:5]]
assert 0x14200029 not in nodes

# ThrowingAxe checks
assert scalar_word(db105, rmap105, 0x932004B2, 0x5921EC7F) == 0x64A0000B
assert scalar_word(db105, rmap105, 0x932004B2, 0xB1B44A0F) == 0x6E400E50
assert scalar_word(db105, rmap105, 0x932004B2, 0xE68A68EC) == 0x50D00009
assert scalar_word(db105, rmap105, 0x932004B2, 0x363AEA4F) == 0x6AC00095
assert fdict(db105, rmap105, 0xA6600023)[0xC90B117D]["value"]["components"] == [400.0, 2500.0]
assert fdict(db105, rmap105, 0x2C9004D3)[0xFBCFE68D]["value"] == 1600

# Sup_Smoke PlayerFollower checks (ZERO Aligned_DamageAll anywhere in chain!)
for ad_r in (0x93200BBB, 0x93200716, 0x932007B4):
    al = scalar_word(db105, rmap105, ad_r, 0x5921EC7F)
    assert al == 0x64A0000B, f"Bad alignment on 0x{ad_r:08X}: 0x{al:08X}"
assert scalar_word(db105, rmap105, 0x13300030, 0x667502E3) == 0x64A0000B
for tk in (0x707002CE, 0x707002BB):
    ex = list_refs(db105, rmap105, tk, 0xF15EA6B9)
    assert 0x57100050 in ex and 0x571000D7 in ex and 0x57100197 in ex, f"Bad excl on 0x{tk:08X}: {ex}"

# NFT melee AP=50 in 0x52C000C5
assert fdict(db105, rmap105, 0x2C9008B8)[0xFBCFE68D]["value"] == 50
melee_atks = list_refs(db105, rmap105, 0x52C000C5, 0xE9B632DB)
for dst_a in (0x58F00EE8, 0x58F00EF3, 0x58F00EF8, 0x58F00EFF, 0x58F00F31, 0x58F00F3C):
    assert dst_a in melee_atks
    assert scalar_word(db105, rmap105, dst_a, 0xF6BB663F) == 0x2C9008B8

# 6. PT-BR Audio (Showdown = 3 RIFF _02/_03/_06, Combat = 10 clean without 0x8EB014F2 stub)
sh_atoms = [s_at(a) for a in list_refs(db105, rmap105, 0x8EB0000D, 0x320EF441)]
assert len(sh_atoms) == 3 and sorted(sh_atoms) == [
    "dx_pr_sh_NPCSavior_Idril_02",
    "dx_pr_sh_NPCSavior_Idril_03",
    "dx_pr_sh_NPCSavior_Idril_06",
], sh_atoms
cbt_atoms = [s_at(a) for a in list_refs(db105, rmap105, 0x8EB00D32, 0x320EF441)]
assert len(cbt_atoms) == 10 and "dx_GoS03_060_010_Idril" not in cbt_atoms, cbt_atoms

print("PASS [V105_INVARIANTS]")
print(f"  LOCKED_BOSSES=9/9 | ci137=16977 | 0x006=187/187 BYTE-IDENTICAL | dc54_free={len(dc54_free)}")
print(f"  IDR_RECOILS={[hex(x) for x in recoils]} | IDR_NODES_TOP5={[hex(x) for x in nodes[:5]]}")
print(f"  AXE_DIST=[400,2500] PF AP=1600 | SUP_SMOKE AOE=0x13300030 PF (3-layer safe) | NFT_MELEE_AP=50")
print(f"  SHWDN={sh_atoms} | CBT_COUNT={len(cbt_atoms)} (no 16B stub)")
