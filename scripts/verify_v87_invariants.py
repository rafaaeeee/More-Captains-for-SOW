"""Verify all v87 Annatar rig-safe fix invariants (strictly read-only)."""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, r"C:\Users\Rafael\.gemini\config\skills\shadow-of-war-modding\references\lordmonstey\sow-weapon-modding-guide\tools")
import gadb_read

sys.path.insert(0, r"C:\Users\Rafael\Desktop\Projetos Pendentes\WitchKing_Captain_Mod\v87_final_dev")
from blindagem_guard import verify_frozen_bosses

SCHEMA = Path(r"C:\Users\Rafael\.gemini\config\skills\shadow-of-war-modding\references\lordmonstey\sow-weapon-modding-guide\schema\field_names.json")
V47_IDX = Path(r"C:\Users\Rafael\.gemini\antigravity\scratch\balrog-mod\cache\sow_index_v4_7.sqlite")
V85_DB = Path(r"C:\Users\Rafael\Desktop\Projetos Pendentes\WitchKing_Captain_Mod\build_v85_final\unified\database\game\game.gamedb")
V87_DB = Path(r"C:\Users\Rafael\Desktop\Projetos Pendentes\WitchKing_Captain_Mod\build_v87_final\unified\database\game\game.gamedb")
LOCK_JSON = Path(r"C:\Users\Rafael\Desktop\Projetos Pendentes\WitchKing_Captain_Mod\v87_final_dev\frozen_bosses_hashes.json")

raw85 = V85_DB.read_bytes()
raw87 = V87_DB.read_bytes()
db85 = gadb_read.Gadb.from_bytes(raw85, SCHEMA)
db87 = gadb_read.Gadb.from_bytes(raw87, SCHEMA)

conn = sqlite3.connect(str(V47_IDX))
rows = conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall()
ord_to_ref = {(ci, ord_): ref for ref, ci, ord_, _ in rows}
conn.close()

def map_recs(db):
    return {ord_to_ref[(ci, ri)]: rec for ci, cat in enumerate(db.categories) for ri, rec in enumerate(cat.records) if (ci, ri) in ord_to_ref}

r85 = map_recs(db85)
r87 = map_recs(db87)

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

def rec_bytes(raw, rec):
    return raw[rec.values_offset : rec.values_offset + rec.value_count * 4]

def check(cond, msg):
    if not cond:
        print(f"FAIL: {msg}")
        sys.exit(1)
    print(f"PASS: {msg}")

# 1. ci=137 count, 0x58F00105 -> 0x08904250, 0x00600055 & 10 reserved ci=137 slots
check(len(db87.categories[137].records) == 16977, f"ci=137 count == {len(db87.categories[137].records)}")
check(ref_list(fval(db87, r87, 0x58F00105, "0xa7fe524e")) == [0x08904250], "0x58F00105 -> 0x08904250 intact")
check(rec_bytes(raw87, r87[0x00600055]) == rec_bytes(raw85, r85[0x00600055]), "0x00600055 untouched")
for slot in [0x08900884, 0x08900E95, 0x089015BD, 0x08901E05, 0x08901FEA, 0x08901FFD, 0x08902875, 0x08902981, 0x089037C5, 0x08903E12]:
    check(rec_bytes(raw87, r87[slot]) == rec_bytes(raw85, r85[slot]), f"reserved ci=137 slot 0x{slot:08X} untouched")

# 2. 0x0890358E restored to CHUNK[20] (169 bones)
check(fval(db87, r87, 0x0890358E, "0x87b8ee23") == "Nazgul_Melee_Light_Close_F_Longer", "0x0890358E clip restored to Nazgul_Melee_Light_Close_F_Longer")
check(single_ref(fval(db87, r87, 0x0890358E, "0xd84fe95e")) == 0x33C0010E, "0x0890358E override restored to 0x33C0010E")

# 3. Curse_AoE disarmed (zero Sauron_Transition FX, zero BUFFTRANS AnimDef active in 0x21F00077)
check(single_ref(fval(db87, r87, 0x0BA0042D, "0x3fbf8876")) is None, "0x0BA0042D.0x3FBF8876 (Sauron_Transition) cleared")
check(ref_list(fval(db87, r87, 0x58F0006D, "0xa7fe524e")) == [0x08901812], "0x58F0006D -> read-only 0x08901812 (Decimate_Faster, 169 bones)")
check(fval(db87, r87, 0x08901812, "0x87b8ee23") == "Nazgul_ArPharazon_Curse_AoE_Decimate_Faster", "0x08901812 clip = Nazgul_ArPharazon_Curse_AoE_Decimate_Faster")
check(rec_bytes(raw87, r87[0x08901812]) == rec_bytes(raw85, r85[0x08901812]), "shared 0x08901812 untouched")

# Ensure 0x08900846 (BUFFTRANS) is NOT reachable from 0x21F00077.0xC016C081 direct node pools
tree_nodes = ref_list(fval(db87, r87, 0x21F00077, "0xc016c081"))
check(0x14200110 in tree_nodes and 0x1420059B in tree_nodes and 0x142004AA in tree_nodes, "v86+v87 nodes active in 0x21F00077.0xC016C081")
used_anims = set()
for n in tree_nodes:
    for pool in ref_list(fval(db87, r87, n, "0xe6a2e99f")):
        for atk in ref_list(fval(db87, r87, pool, "0xe9b632db")):
            used_anims.update(ref_list(fval(db87, r87, atk, "0xa7fe524e")))
check(0x08900846 not in used_anims, "0x08900846 (BUFFTRANS) NOT active in 0x21F00077")

# 4. Keep all v86 CHUNK[20] wins
inv_items = set(ref_list(fval(db87, r87, 0x48D00029, "0x4877a6c8")))
for req_it in (0x6E400AB9, 0x6E40097F, 0x6E400AD5, 0x6E4003D7, 0x6E400896, 0x6E4003D5, 0x6E400750):
    check(req_it in inv_items, f"0x48D00029 keeps 0x{req_it:08X}")
check(fval(db87, r87, 0xA660009E, "0xc90b117d")["components"] == [0.0, 425.0], "0xA660009E keeps [0.0, 425.0]")
check(single_ref(fval(db87, r87, 0x851000EF, "0x01e953c1")) == 0x04E00004, "0x851000EF keeps LegendaryTrollFX")
check(single_ref(fval(db87, r87, 0x851000EF, "0x2017af01")) == 0x881001A6, "0x851000EF keeps BalrogNav")
check(single_ref(fval(db87, r87, 0x93200BAD, "0x363aea4f")) == 0x6AC00084, "Curse tick dmg = 0x6AC00084")
check(single_ref(fval(db87, r87, 0x1330010B, "0x667502e3")) == 0x64A0000B, "Curse AOE align = PlayerFollower")
check(ref_list(fval(db87, r87, 0x1330010B, "0x9db2aef5")) == [0x707000F9], "Curse AOE ticks = [Orcs only]")
check(0x90100014 not in ref_list(fval(db87, r87, 0x58F018E2, "0xbabc0c3c")), "0x58F018E2 keeps P0016 cleared")
check(0x90100014 not in ref_list(fval(db87, r87, 0x58F00911, "0xbabc0c3c")), "0x58F00911 keeps P0016 cleared")
check(0x90100014 not in ref_list(fval(db87, r87, 0x58F0091D, "0xbabc0c3c")), "0x58F0091D keeps P0016 cleared")

# 5. Army UI -> Naz_Gen_Combat_Idle / Null
check(fval(db87, r87, 0x3EB000A4, "0x2ef7ad51") == "Naz_Gen_Combat_Idle", "0x3EB000A4 anim = Naz_Gen_Combat_Idle")
check(fval(db87, r87, 0x3EB000A4, "0xbc3fb732") == "Null", "0x3EB000A4 layer = Null")
check(fval(db87, r87, 0x3EB000A4, "0x1139eb86") == 1 or isinstance(fval(db87, r87, 0x3EB000A4, "0x1139eb86"), dict), "0x3EB000A4 0x1139EB86 = 1")
check(abs(float(fval(db87, r87, 0x3EB000A4, "0x8736d826")) - 0.2) < 1e-4, "0x3EB000A4 0x8736D826 = 0.2")

# 6. Shared records untouched
for sh in [0x33C0010E, 0x08900846, 0x70E00000, 0x70E0000D, 0x83100004, 0x58F02152, 0x58F03756, 0x58F03757, 0x3EB002C5, 0x08901812]:
    check(rec_bytes(raw87, r87[sh]) == rec_bytes(raw85, r85[sh]), f"shared 0x{sh:08X} untouched")

# 7. 7/7 LOCKED_OK
locks = verify_frozen_bosses(raw87, LOCK_JSON, None)
check(len(locks) == 7 and all("LOCKED_OK" in v for v in locks.values()), f"7/7 LOCKED_OK: {locks}")

print("V87_INVARIANTS=ALL_PASS")
