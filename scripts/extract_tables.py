"""Extract clean structured tables for Witch-king attacks, predicates, AOEs, UI idle, and .anix timings."""
from __future__ import annotations

import json
import re
import struct
import sys
from pathlib import Path

TOOLS_DIR = Path(r"C:\Users\Rafael\.gemini\config\skills\shadow-of-war-modding\references\lordmonstey\sow-weapon-modding-guide\tools")
SCHEMA_PATH = Path(r"C:\Users\Rafael\.gemini\config\skills\shadow-of-war-modding\references\lordmonstey\sow-weapon-modding-guide\schema\field_names.json")
GAME_DIR = Path(r"D:\SteamLibrary\steamapps\common\ShadowOfWar")
OODLE_PATH = GAME_DIR / "x64" / "oo2core_5_win64.dll"
IDX_PATH = Path(r"C:\Users\Rafael\.gemini\antigravity\scratch\balrog-mod\cache\sow_index_v4_7.sqlite")
V47_DB = Path(r"C:\Users\Rafael\.gemini\antigravity\scratch\balrog-mod\build\balrog_mvp_v4_7\database\game\game.gamedb")
NOTES_DIR = Path(r"C:\Users\Rafael\Desktop\Projetos Pendentes\WitchKing_Captain_Mod\notes")

sys.path.insert(0, str(TOOLS_DIR))
import archive_read
sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_witchking import FastReader, extract_from_archive


def extract_refs_from_val(val) -> list[str]:
    refs = []
    if isinstance(val, str) and "[0x" in val:
        refs.append(val)
    elif isinstance(val, dict):
        if "ref" in val:
            refs.append(val["ref"])
        for f in val.get("fields") or []:
            refs.extend(extract_refs_from_val(f["value"]))
    elif isinstance(val, list):
        for x in val:
            refs.extend(extract_refs_from_val(x))
    return refs


def main() -> None:
    fr = FastReader(V47_DB.read_bytes(), IDX_PATH, SCHEMA_PATH)
    out = []
    def log(s: str = "") -> None:
        out.append(s)

    # 1. All Combat.Tree:AI_WitchKing fields (check ClampHealth 0x3afdd961, CharacterType, etc.)
    wk_tree = fr.decode("Combat.Tree:AI_WitchKing", max_depth=0)
    log("=== AI_WITCHKING TREE FIELDS (NON-EMPTY) ===")
    for f in wk_tree["fields"]:
        if f["value"] not in ("None", [], False, 0, 76, "") or f["hash"] in ("0x745c1217", "0xacdeb7b3", "0x3afdd961"):
            log(f"  {f['hash']} ({f['name']}) [{f['kind']}] = {f['value']}")

    # 2. All Combat.Node in AI_WitchKing (including Combat.Node:AI_WitchKing_*)
    node_refs = []
    for f in wk_tree["fields"]:
        for r in extract_refs_from_val(f["value"]):
            if r.startswith("Combat.Node:"):
                hx = r.split("[")[-1].rstrip("]")
                if hx not in node_refs:
                    node_refs.append(hx)
    for r, _c, _n in fr.find("WitchKing", cat="Combat.Node", limit=50):
        hx = f"0x{r:08x}"
        if hx not in node_refs:
            node_refs.append(hx)

    log(f"\n=== ALL WITCHKING COMBAT NODES ({len(node_refs)}) ===")
    pool_refs = []
    for nr in node_refs:
        nd = fr.decode(nr, max_depth=1)
        log(f"\nNODE {nd['selector']} [{nd['ref']}]")
        for f in nd["fields"]:
            if f["value"] in ("None", [], False, 0, 76, ""):
                continue
            log(f"  {f['hash']} ({f['name']}) = {f['value']}")
            for rr in extract_refs_from_val(f["value"]):
                if rr.startswith("Combat.AttackPool:"):
                    phx = rr.split("[")[-1].rstrip("]")
                    if phx not in pool_refs:
                        pool_refs.append(phx)

    for r, _c, _n in fr.find("WitchKing", cat="Combat.AttackPool", limit=50):
        phx = f"0x{r:08x}"
        if phx not in pool_refs:
            pool_refs.append(phx)

    # Also inspect Nazgul solo pools
    for name in (
        "Combat.AttackPool:AI_Nazgul_Melee_Attacks_Close",
        "Combat.AttackPool:AI_Nazgul_Melee_Attacks_Far_GetThere",
        "Combat.AttackPool:AI_Nazgul_Melee_Attacks_Far_Auto",
        "Combat.AttackPool:AI_Nazgul_Teleport_Close_CantMelee",
        "Combat.AttackPool:AI_Nazgul_Ranged",
        "Combat.AttackPool:AI_Nazgul_Ranged_CantPathOnly",
    ):
        row = fr.lookup(name)
        if row:
            phx = f"0x{row[0]:08x}"
            if phx not in pool_refs:
                pool_refs.append(phx)

    log(f"\n=== ALL POOLS ({len(pool_refs)}) & ATTACKS ===")
    attack_refs = []
    for pr in pool_refs:
        pd = fr.decode(pr, max_depth=1)
        log(f"\nPOOL {pd['selector']} [{pd['ref']}]")
        for f in pd["fields"]:
            if f["value"] in ("None", [], False, 0, 76, ""):
                continue
            if f["hash"] == "0xf6bb663f":
                log(f"  PoolPredicate: {f['value']}")
            elif f["hash"] == "0xe9b632db":
                vals = f["value"] if isinstance(f["value"], list) else [f["value"]]
                names = [v["ref"] if isinstance(v, dict) else v for v in vals]
                log(f"  Attacks ({len(names)}): {names}")
                for nm in names:
                    ahx = nm.split("[")[-1].rstrip("]")
                    if ahx not in attack_refs:
                        attack_refs.append(ahx)
            else:
                log(f"  {f['hash']} = {f['value']}")

    # 3. Decode every Combat.Attack in detail (without noise)
    log(f"\n=== DETAILED ATTACKS ({len(attack_refs)}) ===")
    anim_field_stats = {}
    for ahx in attack_refs:
        ad = fr.decode(ahx, max_depth=2)
        log(f"\nATTACK {ad['selector']} [{ad['ref']}]")
        for f in ad["fields"]:
            v = f["value"]
            if v in ("None", [], False, 0, 76, ""):
                continue
            h = f["hash"]
            if h == "0xa7fe524e":  # CombatAttackAnimationData
                for sub in (v if isinstance(v, list) else [v]):
                    if isinstance(sub, dict):
                        sfields = {sf["hash"]: sf["value"] for sf in (sub.get("fields") or []) if sf["value"] not in ("None", [], False, 0, 76, "")}
                        for sf in (sub.get("fields") or []):
                            anim_field_stats[sf["hash"]] = (sf["name"], sf["kind"])
                        log(f"  AnimData [{sub['ref']}]: {sfields}")
            elif h == "0x8a2ba672":  # CombatAttackData
                for sub in (v if isinstance(v, list) else [v]):
                    if isinstance(sub, dict):
                        sfields = {sf["hash"]: sf["value"] for sf in (sub.get("fields") or []) if sf["value"] not in ("None", [], False, 0, 76, "")}
                        log(f"  AtkData [{sub['ref']}]: {sfields}")
            elif h == "0xf5f56f2a":  # CombatAttackPostData
                for sub in (v if isinstance(v, list) else [v]):
                    if isinstance(sub, dict):
                        sfields = {sf["hash"]: sf["value"] for sf in (sub.get("fields") or []) if sf["value"] not in ("None", [], False, 0, 76, "")}
                        log(f"  PostData [{sub['ref']}]: {sfields}")
            elif h == "0x96078a9a":  # CombatAIData
                for sub in (v if isinstance(v, list) else [v]):
                    if isinstance(sub, dict):
                        sfields = {sf["hash"]: sf["value"] for sf in (sub.get("fields") or []) if sf["value"] not in ("None", [], False, 0, 76, "")}
                        log(f"  AIData [{sub['ref']}]: {sfields}")
            elif h in ("0xbabc0c3c", "0xf6bb663f"):  # Predicates
                log(f"  Pred({h}): {v}")
            elif h == "0x9e5ecdbe":  # Categories
                log(f"  Cats: {v}")
            else:
                log(f"  {h} ({f['name']}): {v}")

    log("\n=== CombatAttackAnimationData FIELD HASHES ===")
    for h, (nm, k) in sorted(anim_field_stats.items()):
        log(f"  {h} ({nm}) kind={k}")

    # 4. All Combat.CombatCircleParticipant records in DB
    log("\n=== ALL Combat.CombatCircleParticipant RECORDS ===")
    for r, c, n in fr.find("", cat="Combat.CombatCircleParticipant", limit=100):
        d = fr.decode(r, max_depth=0)
        vals = {f["hash"]: f["value"] for f in d["fields"] if f["hash"] in ("0x473ca77c", "0x001901c9", "0x9b70eadc", "0x734a3ec2", "0xb006ee2c", "0xb7b729d0", "0xaba76cea", "0x766b1fb2", "0x8b30f0e4", "0x7a2c4361", "0x62eda95b")}
        log(f"  {n} [0x{r:08x}]: {vals}")

    # 5. HierarchyUIAnimChoiceGroup:Idle cleanly parsed
    log("\n=== HierarchyUIAnimChoiceGroup:Idle ===")
    ui = fr.decode("Faction.HierarchyUIAnimChoiceGroup:Idle", max_depth=1)
    for f in ui["fields"]:
        vals = f["value"] if isinstance(f["value"], list) else [f["value"]]
        for v in vals:
            if isinstance(v, dict):
                log(f"  Group {v['ref']}: {v['fields']}")
            else:
                log(f"  {f['hash']}: {v}")

    # 6. All Faction.HierarchyUIAnimChoice with Nazgul/Witch/Black/Undead/Sauron
    log("\n=== UI ANIM CHOICES (Nazgul/Witch/Sauron/Biped) ===")
    for q in ("Nazgul", "Witch", "Sauron", "Idle"):
        for r, c, n in fr.find(q, cat="Faction.HierarchyUIAnimChoice", limit=40):
            d = fr.decode(r, max_depth=0)
            log(f"  {c}:{n} [0x{r:08x}] -> {[(x['hash'], x['value']) for x in d['fields'] if x['value'] not in ('None', [], False, 0, '')]}")

    # 7. Check all AOE & AOETick Alignments + Damage for WitchKing & Nazgul
    log("\n=== WITCHKING & NAZGUL AOE ALIGNMENTS & DAMAGE ===")
    for q in ("WitchKing", "Nazgul"):
        for r, c, n in fr.find(q, cat="Combat.AOE", limit=60):
            d = fr.decode(r, max_depth=1)
            ticks = []
            align = None
            for f in d["fields"]:
                if f["hash"] == "0x667502e3":
                    align = f["value"]["ref"] if isinstance(f["value"], dict) else f["value"]
                elif f["hash"] == "0x9db2aef5":
                    for t in (f["value"] if isinstance(f["value"], list) else [f["value"]]):
                        if isinstance(t, dict):
                            tf = {x["hash"]: x["value"] for x in (t.get("fields") or []) if x["value"] not in ("None", [], False, 0, '')}
                            ticks.append((t["ref"], tf))
            log(f"  AOE {n} [0x{r:08x}] align={align} ticks={ticks}")

    # 8. Inspect blackcaptain.bvr and naz_combat_witchking.anix if present in archives
    log("\n=== ARCHIVE SEARCH FOR blackcaptain.bvr & naz_combat_witchking.anix ===")
    for pat in ("blackcaptain", "witchking", "naz_combat"):
        rows = fr.conn.execute("SELECT archive, vpath, size FROM archives WHERE vpath LIKE ?", (f"%{pat}%",)).fetchall()
        for a, v, sz in rows[:30]:
            if any(ext in v for ext in (".bvr", ".anix", ".skel", ".embb")):
                log(f"  [{a}] {v} ({sz} bytes)")

    out_path = NOTES_DIR / "witchking_tables.txt"
    out_path.write_text("\n".join(out), encoding="utf-8")
    fr.close()
    print(f"Wrote {out_path} ({out_path.stat().st_size} bytes, {len(out)} lines)")


if __name__ == "__main__":
    main()
