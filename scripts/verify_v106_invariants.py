"""Invariant verifier for v106 BossCaptains_Unified.arch06 (Idril #10 complete: FireBomb PF + No Taunts + 9/9 LOCKED_OK)."""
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
V105_DB = PROJECT_ROOT / "build_v105_final" / "unified" / "database" / "game" / "game.gamedb"
V106_DB = PROJECT_ROOT / "build_v106_final" / "unified" / "database" / "game" / "game.gamedb"
LOCK_JSON = Path(__file__).with_name("frozen_bosses_hashes.json")

raw106 = V106_DB.read_bytes()
raw105 = V105_DB.read_bytes()
raw89 = V89_DB.read_bytes()
db106 = gadb_read.Gadb.from_bytes(raw106, SCHEMA)
db105 = gadb_read.Gadb.from_bytes(raw105, SCHEMA)
db89 = gadb_read.Gadb.from_bytes(raw89, SCHEMA)
fg106 = FastGadb(V106_DB, V47_IDX)

conn = sqlite3.connect(str(V47_IDX))
rows = conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall()
conn.close()
ord_to_ref = {(ci, o): r for r, ci, o, _ in rows}
all_refs = {r for r, _, _, _ in rows}

rmap106, rmap105, rmap89 = {}, {}, {}
used106 = set()
for ci, cat in enumerate(db106.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap106[ref] = rec
            if rec.value_count > 0:
                for w in struct.unpack_from(f"<{rec.value_count}I", raw106, rec.values_offset):
                    if w in all_refs:
                        used106.add(w)
for ci, cat in enumerate(db105.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap105[ref] = rec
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
    if off < fg106.pool_size:
        ao = fg106.pool_start + off
        e = fg106.raw.find(b"\x00", ao, fg106.pool_end)
        return bytes(fg106.raw[ao:e]).decode("utf-8", errors="replace") if e >= 0 else f"<{off}>"
    return f"<extra:{off}>"
def rec_bytes(raw, rec): return raw[rec.values_offset : rec.values_offset + rec.value_count * 4]

# 1. 9/9 sealed bosses LOCKED_OK
locks = verify_frozen_bosses(raw106, LOCK_JSON, None)
assert len(locks) == 9 and all("LOCKED_OK" in m for m in locks.values()), locks

# 2. Global invariants
assert len(db106.categories[137].records) == 16977
recs_006 = [r for r in rmap106 if (r >> 20) == 0x006]
assert len(recs_006) == 187
for r in recs_006:
    assert rec_bytes(raw106, rmap106[r]) == rec_bytes(raw89, rmap89[r]), f"0x006 mutated: 0x{r:08X}"

dc54_free = [r for r, rec in rmap106.items() if (r >> 20) == 0x089 and rec.descriptor_count == 54 and r not in used106]
assert 0x08901FFD in dc54_free and 0x08903E12 in dc54_free

# 3. Protected RO records intact vs v105
for ro in (0x08900001, 0x27800001, 0x4A200031, 0x571000D7, 0x52C0007E, 0x142000F8, 0x14200195, 0x142002C9, 0x142004E7, 0x52C00193, 0x52C0018B, 0x6E400011, 0x1330002B):
    assert rec_bytes(raw106, rmap106[ro]) == rec_bytes(raw105, rmap105[ro]), f"RO mutated: 0x{ro:08X}"
assert abs(fdict(db106, rmap106, 0x76F00000)[0x67B82581]["value"] - 0.5) < 1e-4

# 4. Super Armor & InventorySetup intact + Fire Bomb item 0x6E400011
recoils = list_refs(db106, rmap106, 0x21F00026, 0x8BE6057F)
assert recoils == [0x142003B6, 0x142004E7, 0x1420055B, 0x14200384]
for lh in (0x4877A6C8, 0x84385676):
    inv = list_refs(db106, rmap106, 0x48D0000E, lh)
    assert 0xA85000FC not in inv and 0xA85000FD not in inv
    for need in (0x6E40080D, 0x6E400E50, 0x6E400011, 0x6E400C3B, 0x6E400C3C, 0x6E4001DE, 0x6E400132, 0x6E401025, 0x6E400612, 0x6E40078F, 0x6E400AB9):
        assert need in inv, f"Missing 0x{need:08X} in 0x48D0000E.0x{lh:08X}"

# 5. Sup_Smoke removed, Fire Bomb added (PF, 4-25m, CD 12-18s, AP=1550, type=5)
nodes = list_refs(db106, rmap106, 0x21F00026, 0xC016C081)
assert 0x14200278 not in nodes, "Sup_Smoke 0x14200278 still present!"
assert 0x1420052E not in nodes and 0x1420040E not in nodes and 0x14200347 not in nodes and 0x1420018C not in nodes
assert 0x1420037E in nodes
assert nodes[:5] == [0x14200311, 0x14200318, 0x142000F8, 0x14200252, 0x14200250], [hex(x) for x in nodes[:5]]

assert scalar_word(db106, rmap106, 0x932007EF, 0x5921EC7F) == 0x64A0000B
assert scalar_word(db106, rmap106, 0x932007EF, 0xB1B44A0F) == 0x6E400011
assert scalar_word(db106, rmap106, 0x932007EF, 0x363AEA4F) == 0x6AC000F4
assert scalar_word(db106, rmap106, 0x1330002B, 0x667502E3) == 0x64A0000B
assert fdict(db106, rmap106, 0xA6600028)[0xC90B117D]["value"]["components"] == [400.0, 2500.0]
assert fdict(db106, rmap106, 0x99600081)[0x31B676AF]["value"]["components"] == [12.0, 18.0]
assert fdict(db106, rmap106, 0x2C9008D6)[0xFBCFE68D]["value"] == 1550
assert fdict(db106, rmap106, 0x14200318)[0x9E810EAA]["value"] == 5

# 6. Sword-pointing/taunt poses stripped in clones
cc_list = list_refs(db106, rmap106, 0x21F00026, 0x23F4E9CD)
assert cc_list == [0x14200325, 0x142002C9], [hex(x) for x in cc_list]
cc_atks = list_refs(db106, rmap106, 0x52C000DE, 0xE9B632DB)
for dropped in (0x58F01CEE, 0x58F040E6, 0x58F02048, 0x58F03D70, 0x58F032AE, 0x58F03844, 0x58F013BA, 0x58F02B34, 0x58F00E27):
    assert dropped not in cc_atks
assert len(cc_atks) == 22
cp_atks = list_refs(db106, rmap106, 0x52C000E8, 0xE9B632DB)
assert 0x58F03023 not in cp_atks and len(cp_atks) == 24

# 7. v97 node type safety
assert fdict(db106, rmap106, 0x14200252)[0x9E810EAA]["value"] == 5
assert fdict(db106, rmap106, 0x14200250)[0x9E810EAA]["value"] == 5
assert fdict(db106, rmap106, 0x142000F8)[0x9E810EAA]["value"] == 5
assert fdict(db106, rmap106, 0x142004E7)[0x9E810EAA]["value"] == 6

# 8. PT-BR Audio preserved
sh_atoms = [s_at(a) for a in list_refs(db106, rmap106, 0x8EB0000D, 0x320EF441)]
assert sorted(sh_atoms) == ["dx_pr_sh_NPCSavior_Idril_02", "dx_pr_sh_NPCSavior_Idril_03", "dx_pr_sh_NPCSavior_Idril_06"]
cbt_atoms = [s_at(a) for a in list_refs(db106, rmap106, 0x8EB00D32, 0x320EF441)]
assert len(cbt_atoms) == 10 and "dx_GoS03_060_010_Idril" not in cbt_atoms

print("PASS [V106_INVARIANTS]")
print(f"  LOCKED_BOSSES=9/9 | ci137=16977 | 0x006=187/187 | dc54_free={len(dc54_free)}")
print(f"  FIRE_BOMB=0x14200318 (PF, 4-25m, CD=12-18s, AP=1550) | SUP_SMOKE=REMOVED")
print(f"  CC_CLONE=0x14200325 (22/31 kept, 9 taunt/det/cheer dropped) | CP_CLONE=0x1420037E (24/25 kept, taunt dropped)")
print(f"  V97_SAFE: IK=5 Melee=5 GYT=5 Recoil=6 | SHWDN={len(sh_atoms)} CBT={len(cbt_atoms)}")
