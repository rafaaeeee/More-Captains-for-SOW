"""Invariant verifier for v91 BossCaptains_Unified.arch06 (Baranor Stage 2 + 8/8 LOCKED_OK)."""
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
V91_DB = PROJECT_ROOT / "build_v91_final" / "unified" / "database" / "game" / "game.gamedb"
LOCK_JSON = Path(__file__).with_name("frozen_bosses_hashes.json")

raw91 = V91_DB.read_bytes()
raw90 = V90_DB.read_bytes()
raw89 = V89_DB.read_bytes()
db91 = gadb_read.Gadb.from_bytes(raw91, SCHEMA)
db90 = gadb_read.Gadb.from_bytes(raw90, SCHEMA)
db89 = gadb_read.Gadb.from_bytes(raw89, SCHEMA)

conn = sqlite3.connect(str(V47_IDX))
rows = conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall()
conn.close()
ord_to_ref = {(ci, o): r for r, ci, o, _ in rows}
all_refs = {r for r, _, _, _ in rows}

rmap91, rmap90, rmap89 = {}, {}, {}
used91 = set()
for ci, cat in enumerate(db91.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap91[ref] = rec
            if rec.value_count > 0:
                for w in struct.unpack_from(f"<{rec.value_count}I", raw91, rec.values_offset):
                    if w in all_refs and w != ref:
                        used91.add(w)
for ci, cat in enumerate(db90.categories):
    for ri, rec in enumerate(cat.records):
        ref = ord_to_ref.get((ci, ri))
        if ref is not None:
            rmap90[ref] = rec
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


def ref_val(v):
    return v["reference"] if isinstance(v, dict) and "reference" in v else None


def ref_list(v):
    if isinstance(v, dict) and "reference" in v:
        return [v["reference"]]
    if not isinstance(v, list):
        return []
    return [x["reference"] for x in v if isinstance(x, dict) and "reference" in x]


def vec2_val(v):
    return v["components"] if isinstance(v, dict) and "components" in v else v


def rec_bytes(raw, rec):
    return raw[rec.values_offset : rec.values_offset + rec.value_count * 4]


# 1. 8/8 LOCKED_OK cryptographic check
statuses = verify_frozen_bosses(raw91, LOCK_JSON, unlocked_bosses=set())
assert len(statuses) == 8, f"Expected 8 locked bosses, got {len(statuses)}"
for b, msg in statuses.items():
    assert "LOCKED_OK" in msg, f"Lock failed for {b}: {msg}"

# 2. Protected globals: ci=137==16977, 0x58F00105->0x08904250, 0x27800001 vanilla, 5 dc=54 free, 0x27800051 still 9 models
assert len(db91.categories[137].records) == 16977
assert ref_list(get_val(db91, rmap91, 0x58F00105, "0xa7fe524e")) == ["0x08904250"]
assert rec_bytes(raw91, rmap91[0x27800001]) == rec_bytes(raw89, rmap89[0x27800001]), "0x27800001 MUTATED!"
assert rec_bytes(raw91, rmap91[0x27800001]) == rec_bytes(raw90, rmap90[0x27800001]), "0x27800001 MUTATED vs v90!"
for r in (0x08901FFD, 0x08902875, 0x08902981, 0x089037C5, 0x08903E12):
    assert r not in used91 and rmap91[r].descriptor_count == 54, f"dc=54 slot 0x{r:08X} compromised!"
m051 = get_val(db91, rmap91, 0x27800051, "0x94e7cd80")
assert isinstance(m051, list) and len(m051) == 9, f"0x27800051 count changed: {m051}"

# 3. Original shared records MUST be byte-identical to v90 and v89
for shared_ref in (
    0x21F00069, 0x4020002F, 0x50600000, 0x7F20002F,
    0x3AA0000C, 0x3AA0000B, 0x9960005E, 0x989001C4,
    0x326001C9, 0x326001CA,
    0x6D200FD1, 0x6D2011A0, 0x6D2010D3,
    0x52C001A2, 0x142001A0,
    0x99600034, 0x9320360D, 0x58F03B78, 0x52C004C7, 0x142004D4,
):
    assert rec_bytes(raw91, rmap91[shared_ref]) == rec_bytes(raw90, rmap90[shared_ref]), f"0x{shared_ref:08X} MUTATED vs v90!"
    assert rec_bytes(raw91, rmap91[shared_ref]) == rec_bytes(raw89, rmap89[shared_ref]), f"0x{shared_ref:08X} MUTATED vs v89!"

# 4. Baranor Stage 1 invariants preserved
wcl = ref_list(get_val(db91, rmap91, 0x84200065, "0x7ab8b862"))
assert "0x1170003a" in wcl, "Baranor bundle 0x1170003A missing from World_Common_Load!"
assert ref_val(get_val(db91, rmap91, 0x851000A5, "0x55ed7ab2")) == "0x21f000df", "0x851000A5 tree != 0x21F000DF"
assert ref_val(get_val(db91, rmap91, 0x851000A5, "0x64a6c5c3")) == "0x40200017", "0x851000A5 ct != 0x40200017"
assert get_val(db91, rmap91, 0x851000A5, "0x2814f9a6") == "App_Name_Baranor"
assert get_val(db91, rmap91, 0x851000A5, "0x588838fb") is None
assert ref_val(get_val(db91, rmap91, 0x851000A5, "0x8731dd42")) == "0x47700000", "posAct != 0x47700000"

# Cloned tree persistence & siege capture rates
assert get_val(db91, rmap91, 0x21F000DF, "0x745c1217") is True, "CanBecomeFactionMember != True"
assert ref_val(get_val(db91, rmap91, 0x21F000DF, "0xb515b665")) == "0x2f500000", "XPSetup != Orc"
assert ref_val(get_val(db91, rmap91, 0x21F000DF, "0xc65536f9")) == "0x35200114", "Off_Rate mismatch"
assert ref_val(get_val(db91, rmap91, 0x21F000DF, "0xca514967")) == "0x35200234", "Def_Rate mismatch"

# Army Screen role & pose selector preserved
assert ref_val(get_val(db91, rmap91, 0x3C500028, "0x4179dd96")) == "0x87a00333"
assert get_val(db91, rmap91, 0x3EB000FD, "0x2ef7ad51") == "UI_Orc_pr1_Inf_Idle_Subtle_A"
assert ref_val(get_val(db91, rmap91, 0x0E500014, "0xf6bb663f")) == "0x3c500028"
assert ref_val(get_val(db91, rmap91, 0x0E500014, "0x06e938d4")) == "0x3eb000fd"
for grp in (0x9BD00044, 0x9BD0003D, 0x9BD0003E, 0x9BD00088, 0x9BD00089):
    lst = ref_list(get_val(db91, rmap91, grp, "0xa1894fc9"))
    assert "0x0e500014" in lst, f"0x0E500014 missing in UI group 0x{grp:08X}"

# 5. Baranor Stage 2 invariants
# 5a. HP = 70000.0 & BaseDmg_M = 8000.0, BaseDmg_R = 5500.0
hp_val = get_val(db91, rmap91, 0x32600002, "0xbdd44fbb")
assert abs(hp_val - 70000.0) < 1e-3, f"Baranor HP mismatch: {hp_val}"
dmg_m = get_val(db91, rmap91, 0x32600003, "0xbdd44fbb")
dmg_r = get_val(db91, rmap91, 0x32600004, "0xbdd44fbb")
assert abs(dmg_m - 8000.0) < 1e-3, f"BaseDmg_M mismatch: {dmg_m}"
assert abs(dmg_r - 5500.0) < 1e-3, f"BaseDmg_R mismatch: {dmg_r}"
inv_stats = ref_list(get_val(db91, rmap91, 0x48D00021, "0x88679579"))
for req_s in ("0x32600002", "0x32600003", "0x32600004"):
    assert req_s in inv_stats, f"{req_s} missing in InventorySetup 0x48D00021"
for old_s in ("0x326001c9", "0x326001ca"):
    assert old_s not in inv_stats, f"Old {old_s} still in InventorySetup 0x48D00021"

# 5b. CCP clone 0x7F200027
assert ref_val(get_val(db91, rmap91, 0x21F000DF, "0x82279a03")) == "0x7f200027"
assert get_val(db91, rmap91, 0x7F200027, "0x31e9983e") in (0, False)
assert abs(get_val(db91, rmap91, 0x7F200027, "0x734a3ec2") - 1.6) < 1e-4
assert abs(get_val(db91, rmap91, 0x7F200027, "0xb006ee2c") - 2.8) < 1e-4
assert abs(get_val(db91, rmap91, 0x7F200027, "0x8b30f0e4") - 0.25) < 1e-4
assert abs(get_val(db91, rmap91, 0x7F200027, "0x62eda95b") - 3500.0) < 1e-3

# 5c. BlockCounter & RecoilCounter clones
assert ref_val(get_val(db91, rmap91, 0x21F000DF, "0x308f091f")) == "0x3aa00006"
assert ref_val(get_val(db91, rmap91, 0x21F000DF, "0x9c6644da")) == "0x3aa0000d"
assert ref_list(get_val(db91, rmap91, 0x3AA00006, "0x1044a656")) == ["0x6d200113"]
assert ref_list(get_val(db91, rmap91, 0x3AA0000D, "0x1044a656")) == ["0x6d20021f"]
assert abs(get_val(db91, rmap91, 0x6D200113, "0x0a9f2d31") - 22.0) < 1e-4
assert abs(get_val(db91, rmap91, 0x6D20021F, "0x0a9f2d31") - 20.0) < 1e-4

# 5d. Instakill clone chain + Bip_Bip_Instakill
assert abs(get_val(db91, rmap91, 0x6D200274, "0x0a9f2d31") - 0.85) < 1e-4
assert ref_list(get_val(db91, rmap91, 0x98900039, "0x5cd1372c")) == ["0x6d200274"]
assert ref_list(get_val(db91, rmap91, 0x52C0007E, "0xf6bb663f")) == ["0x98900039"]
assert ref_list(get_val(db91, rmap91, 0x14200165, "0xe6a2e99f")) == ["0x52c0007e"]

# 5e. Ally-safe Fire Grenade clone chain
assert vec2_val(get_val(db91, rmap91, 0x9960006D, "0x31b676af")) == [15.0, 20.0]
assert ref_val(get_val(db91, rmap91, 0x93200571, "0x5921ec7f")) == "0x64a0000b"
assert ref_val(get_val(db91, rmap91, 0x93200571, "0x2083ac7a")) == "0x9960006d"
assert ref_list(get_val(db91, rmap91, 0x58F00A24, "0x8a2ba672")) == ["0x93200571"]
assert ref_list(get_val(db91, rmap91, 0x52C000AD, "0xe9b632db")) == ["0x58f00a24"]
assert ref_list(get_val(db91, rmap91, 0x142001D5, "0xe6a2e99f")) == ["0x52c000ad"]

# Attack nodes in 0x21F000DF
nodes = ref_list(get_val(db91, rmap91, 0x21F000DF, "0xc016c081"))
assert "0x142001a0" not in nodes, "Old IK node 0x142001A0 still in 0x21F000DF!"
for req_n in ("0x14200165", "0x142002f8", "0x142000f8", "0x142001d5"):
    assert req_n in nodes, f"Node {req_n} missing in 0x21F000DF!"
if "0x142000c7" in nodes:
    idx_melee = nodes.index("0x142000c7")
    for req_n in ("0x142002f8", "0x142000f8", "0x142001d5"):
        assert nodes.index(req_n) < idx_melee, f"Node {req_n} not before 0x142000C7!"

# 5f. Siege Online fields in CT 0x40200017
assert ref_val(get_val(db91, rmap91, 0x40200017, "0x3945ddb7")) == "0x83100003"
assert ref_val(get_val(db91, rmap91, 0x40200017, "0xff4d88b6")) == "0x04800008"
assert ref_val(get_val(db91, rmap91, 0x40200017, "0x7f3c2cf5")) == "0x62d00003"
assert ref_val(get_val(db91, rmap91, 0x40200017, "0x666ec69c")) == "0x5a400013"
assert ref_val(get_val(db91, rmap91, 0x40200017, "0x667502e3")) == "0x64a00019"
assert ref_val(get_val(db91, rmap91, 0x40200017, "0x8ec536bc")) == "0x64a0000b"

print("PASS [V91_INVARIANTS]: 8/8 LOCKED_OK + ci=137=16977 + 5x dc=54 free + 0x27800051=9 + 20 shared records byte-identical + Baranor Stage 2 OK!")
for b, msg in statuses.items():
    print(f"  {b:14s}: {msg}")
print(f"  Nodes in 0x21F000DF ({len(nodes)}): {nodes}")
