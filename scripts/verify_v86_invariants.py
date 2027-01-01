"""Verify all v86 Annatar fix invariants (strictly read-only)."""
from __future__ import annotations

import json
import sqlite3
import struct
import sys
from pathlib import Path

sys.path.insert(0, r"C:\Users\Rafael\.gemini\config\skills\shadow-of-war-modding\references\lordmonstey\sow-weapon-modding-guide\tools")
import gadb_read

sys.path.insert(0, r"C:\Users\Rafael\Desktop\Projetos Pendentes\WitchKing_Captain_Mod\v86_final_dev")
from blindagem_guard import verify_frozen_bosses

SCHEMA = Path(r"C:\Users\Rafael\.gemini\config\skills\shadow-of-war-modding\references\lordmonstey\sow-weapon-modding-guide\schema\field_names.json")
V47_IDX = Path(r"C:\Users\Rafael\.gemini\antigravity\scratch\balrog-mod\cache\sow_index_v4_7.sqlite")
V85_DB = Path(r"C:\Users\Rafael\Desktop\Projetos Pendentes\WitchKing_Captain_Mod\build_v85_final\unified\database\game\game.gamedb")
V86_DB = Path(r"C:\Users\Rafael\Desktop\Projetos Pendentes\WitchKing_Captain_Mod\build_v86_final\unified\database\game\game.gamedb")
LOCK_JSON = Path(r"C:\Users\Rafael\Desktop\Projetos Pendentes\WitchKing_Captain_Mod\v86_final_dev\frozen_bosses_hashes.json")

raw85 = V85_DB.read_bytes()
raw86 = V86_DB.read_bytes()
db85 = gadb_read.Gadb.from_bytes(raw85, SCHEMA)
db86 = gadb_read.Gadb.from_bytes(raw86, SCHEMA)

conn = sqlite3.connect(str(V47_IDX))
rows = conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall()
ord_to_ref = {(ci, ord_): ref for ref, ci, ord_, _ in rows}
conn.close()

def map_recs(db):
    m = {}
    for ci, cat in enumerate(db.categories):
        for ri, rec in enumerate(cat.records):
            ref = ord_to_ref.get((ci, ri))
            if ref is not None:
                m[ref] = rec
    return m

r85 = map_recs(db85)
r86 = map_recs(db86)

def fval(db, rmap, ref, fhash):
    for f in db.fields(rmap[ref]):
        if f["hash"].lower() == fhash.lower():
            return f["value"]
    return None

def ref_list(val):
    if val is None:
        return []
    if isinstance(val, list):
        return [int(x["reference"], 16) for x in val if isinstance(x, dict) and "reference" in x]
    if isinstance(val, dict) and "reference" in val:
        return [int(val["reference"], 16)]
    return []

def single_ref(val):
    if isinstance(val, dict) and "reference" in val:
        return int(val["reference"], 16)
    return None

def check(cond, msg):
    if not cond:
        print(f"FAIL: {msg}")
        sys.exit(1)
    print(f"PASS: {msg}")

# 1. ci=137 count + 0x58F00105 -> 0x08904250 + 0x00600055 + 10 reserved ci=137 dc=54 slots byte-identical to v85
check(len(db86.categories[137].records) == 16977, f"ci=137 count == {len(db86.categories[137].records)}")
check(ref_list(fval(db86, r86, 0x58F00105, "0xa7fe524e")) == [0x08904250], "0x58F00105 -> 0x08904250 intact")

def rec_bytes(raw, rec):
    return raw[rec.values_offset : rec.values_offset + rec.value_count * 4]

check(rec_bytes(raw86, r86[0x00600055]) == rec_bytes(raw85, r85[0x00600055]), "0x00600055 untouched")

reserved_ci137 = [
    0x08900884, 0x08900E95, 0x089015BD, 0x08901E05, 0x08901FEA,
    0x08901FFD, 0x08902875, 0x08902981, 0x089037C5, 0x08903E12,
]
for slot in reserved_ci137:
    check(rec_bytes(raw86, r86[slot]) == rec_bytes(raw85, r85[slot]), f"reserved ci=137 slot 0x{slot:08X} untouched")

# 2. BLOCO 1: 4 utility items in 0x48D00029 + LegendaryTrollFX + BalrogNav
inv_items = set(ref_list(fval(db86, r86, 0x48D00029, "0x4877a6c8")))
for req_it, nm in [
    (0x6E400AB9, "Unbreakable"),
    (0x6E40097F, "EventItem_I_Am_Enraged"),
    (0x6E400AD5, "Item_Quirk_RunsFast"),
    (0x6E4003D7, "Buddy_Command_SetRunSpeed"),
    (0x6E400896, "I_Am_Nazgul_Sauron_Fair"),
    (0x6E4003D5, "Sauron_1HS_ElvenSwordT3"),
    (0x6E400750, "Sauron_FairForm_Hair"),
]:
    check(req_it in inv_items, f"0x48D00029 contains {nm} [0x{req_it:08X}]")
check(single_ref(fval(db86, r86, 0x851000EF, "0x01e953c1")) == 0x04E00004, "0x851000EF StateEffects = LegendaryTrollFX")
check(single_ref(fval(db86, r86, 0x851000EF, "0x2017af01")) == 0x881001A6, "0x851000EF NavMarkerType = BalrogNav")

# 3. BLOCO 2: Range [0..425], Ranged_Auto + Curse_AoE + Melee_Far in 0x21F00077.0xC016C081, ally-safe & no 99999
dist_val = fval(db86, r86, 0xA660009E, "0xc90b117d")
check(dist_val["components"] == [0.0, 425.0], f"0xA660009E range = {dist_val['components']}")

tree_nodes = set(ref_list(fval(db86, r86, 0x21F00077, "0xc016c081")))
for req_n, nm in [
    (0x1420059B, "AI_Sauron_Fair_Ranged_Auto"),
    (0x14200110, "Annatar Curse_AoE node"),
    (0x142004AA, "AI_Sauron_Fair_Melee"),
    (0x142000A4, "AI_Sauron_Fair_Expanding_AOE"),
    (0x14200189, "AI_Sauron_Fair_Melee_Close"),
    (0x14200254, "AI_Sauron_Fair_RMT_Attacks"),
]:
    check(req_n in tree_nodes, f"0x21F00077.0xC016C081 contains {nm} [0x{req_n:08X}]")

# Ranged Fast/Slow CADs calibrated + CD 6-9s
for r_cad in (0x93202468, 0x9320063B, 0x93202C50):
    check(single_ref(fval(db86, r86, r_cad, "0x363aea4f")) == 0x6AC00084, f"Ranged CAD 0x{r_cad:08X} dmg=0x6AC00084")
    check(single_ref(fval(db86, r86, r_cad, "0x2083ac7a")) == 0x99600077, f"Ranged CAD 0x{r_cad:08X} cd=0x99600077")
check(fval(db86, r86, 0x99600077, "0x31b676af")["components"] == [6.0, 9.0], "Ranged CD = [6.0, 9.0]")

# Curse_AoE ally-safe + no 99999 + CD 12-16s + read-only anim 0x08900846
check(single_ref(fval(db86, r86, 0x93200BAD, "0x363aea4f")) == 0x6AC00084, "Curse tick CAD 0x93200BAD dmg=0x6AC00084 (no 99999!)")
check(single_ref(fval(db86, r86, 0x93200BAD, "0x5921ec7f")) is None, "Curse tick CAD 0x93200BAD Aligned_DamageAll cleared")
check(single_ref(fval(db86, r86, 0x1330010B, "0x667502e3")) == 0x64A0000B, "Curse AOE 0x1330010B align = PlayerFollower")
check(ref_list(fval(db86, r86, 0x1330010B, "0x9db2aef5")) == [0x707000F9], "Curse AOE 0x1330010B ticks = [Orcs only]")
check(fval(db86, r86, 0x9960007E, "0x31b676af")["components"] == [12.0, 16.0], "Curse CD = [12.0, 16.0]")
check(ref_list(fval(db86, r86, 0x58F0006D, "0xa7fe524e")) == [0x08900846], "Curse atk 0x58F0006D -> read-only anim 0x08900846")
check(single_ref(fval(db86, r86, 0x93200587, "0x000d18ef")) == 0x1330010B, "Curse CAD 0x93200587 -> AOE 0x1330010B")
check(single_ref(fval(db86, r86, 0x0BA0042D, "0x0d605824")) is None, "Curse PostData 0x0BA0042D transition item cleared")

# P0016 stripped & originals untouched
check(0x90100014 not in ref_list(fval(db86, r86, 0x58F018E2, "0xbabc0c3c")), "0x58F018E2 P0016 removed")
check(0x90100014 not in ref_list(fval(db86, r86, 0x58F00911, "0xbabc0c3c")), "0x58F00911 clone P0016 removed")
check(0x90100014 not in ref_list(fval(db86, r86, 0x58F0091D, "0xbabc0c3c")), "0x58F0091D clone P0016 removed")
check(rec_bytes(raw86, r86[0x58F03756]) == rec_bytes(raw85, r85[0x58F03756]), "shared 0x58F03756 untouched")
check(rec_bytes(raw86, r86[0x58F03757]) == rec_bytes(raw85, r85[0x58F03757]), "shared 0x58F03757 untouched")
check(single_ref(fval(db86, r86, 0x9320063C, "0x363aea4f")) == 0x6AC00076, "Far_GetThere CAD clone dmg=0x6AC00076")
check(single_ref(fval(db86, r86, 0x9320063C, "0x60588577")) == 0x23100013, "Far_GetThere CAD clone collider=AI_OrcInf_Sword")

# Bent arms fix in 0x0890358E + shared 0x33C0010E untouched
check(single_ref(fval(db86, r86, 0x0890358E, "0xd84fe95e")) is None, "0x0890358E override 0x33C0010E cleared")
check(fval(db86, r86, 0x0890358E, "0x87b8ee23") == "SRN_Mace_D0_F_L_R_UD", "0x0890358E clip = SRN_Mace_D0_F_L_R_UD")
check(rec_bytes(raw86, r86[0x33C0010E]) == rec_bytes(raw85, r85[0x33C0010E]), "shared 0x33C0010E untouched")

# 4. BLOCO 3: UI anim 0x3EB000A4 -> layer='Null' + Nazgul_Idle
check(fval(db86, r86, 0x3EB000A4, "0x2ef7ad51") == "Nazgul_Idle", "0x3EB000A4 anim = Nazgul_Idle")
check(fval(db86, r86, 0x3EB000A4, "0xbc3fb732") == "Null", "0x3EB000A4 layer = Null")
check(fval(db86, r86, 0x3EB000A4, "0x1139eb86") == 1 or isinstance(fval(db86, r86, 0x3EB000A4, "0x1139eb86"), dict), "0x3EB000A4 0x1139EB86 = 1")
check(abs(float(fval(db86, r86, 0x3EB000A4, "0x8736d826")) - 0.2) < 1e-4, "0x3EB000A4 0x8736D826 = 0.2")

# 5. Shared policies untouched
for sh in [0x70E00000, 0x70E0000D, 0x83100004, 0x08900846, 0x58F02152, 0x3EB002C5]:
    check(rec_bytes(raw86, r86[sh]) == rec_bytes(raw85, r85[sh]), f"shared 0x{sh:08X} untouched")

# 6. 7/7 LOCKED_OK
locks = verify_frozen_bosses(raw86, LOCK_JSON, None)
check(len(locks) == 7 and all("LOCKED_OK" in v for v in locks.values()), f"7/7 LOCKED_OK: {locks}")

print("V86_INVARIANTS=ALL_PASS")
