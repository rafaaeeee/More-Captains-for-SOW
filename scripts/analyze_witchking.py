"""Deep analyzer for Witch-king (Rei Bruxo) extracted data + full Combat.Attack / .anix / .bndl inspection."""
from __future__ import annotations

import json
import sqlite3
import struct
import sys
from pathlib import Path

TOOLS_DIR = Path(r"C:\Users\Rafael\.gemini\config\skills\shadow-of-war-modding\references\lordmonstey\sow-weapon-modding-guide\tools")
SCHEMA_PATH = Path(r"C:\Users\Rafael\.gemini\config\skills\shadow-of-war-modding\references\lordmonstey\sow-weapon-modding-guide\schema\field_names.json")
GAME_DIR = Path(r"D:\SteamLibrary\steamapps\common\ShadowOfWar")
OODLE_PATH = GAME_DIR / "x64" / "oo2core_5_win64.dll"
IDX_PATH = Path(r"C:\Users\Rafael\.gemini\antigravity\scratch\balrog-mod\cache\sow_index_v4_7.sqlite")
V47_DB = Path(r"C:\Users\Rafael\.gemini\antigravity\scratch\balrog-mod\build\balrog_mvp_v4_7\database\game\game.gamedb")
V48C_DB = Path(r"C:\Users\Rafael\.gemini\antigravity\scratch\balrog-mod\build\balrog_mvp_v4_8c\database\game\game.gamedb")
NOTES_DIR = Path(r"C:\Users\Rafael\Desktop\Projetos Pendentes\WitchKing_Captain_Mod\notes")

sys.path.insert(0, str(TOOLS_DIR))
import archive_read
sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_witchking import FastReader, extract_from_archive


def inspect_bndl_strings(blob: bytes) -> list[str]:
    """Extract readable ASCII asset paths / animation names from a .bndl header."""
    import re
    hits = re.findall(rb"[A-Za-z0-9_./\\-]{6,}", blob)
    seen = []
    s = set()
    for h in hits:
        txt = h.decode("ascii", errors="ignore")
        if txt not in s:
            s.add(txt)
            seen.append(txt)
    return seen


def main() -> None:
    db_bytes = V47_DB.read_bytes()
    fr = FastReader(db_bytes, IDX_PATH, SCHEMA_PATH)

    out_lines: list[str] = []
    def log(msg: str = "") -> None:
        out_lines.append(msg)

    # 1. Check all Pillar A key fields cleanly
    log("=== PILLAR A: IDENTITY, MODEL, BUNDLES, WEAPONS ===")
    for sel in [
        "Character.Models:WitchKing",
        "AI.Template:Nazgul_WitchKing",
        "Model.SimpleModel:Nazgul_Witchking",
        "Model:nazgul_anim_base",
        "Model:Nazgul_Fallback",
        "0x98300027",
        "Server.NPCBundle:Witchking",
        "Server.NPCBundle:Nazgul_base",
        "AI.SpawnAmbientAIType:Nazgul_WitchKing",
        "AI.CharacterTypes:WitchKing",
        "Combat.Tree:AI_WitchKing",
        "Combat.InventorySetup:AI_Witchking",
        "Inventory.Item:Nazgul_1HB_WitchKing",
        "Inventory.ItemBuilder:IB_Nazgul_1HB_WitchKing",
        "Inventory.BaseWeaponData:Nazgul_Melee_Mace_WitchKing",
        "Inventory.EquippedItemData:Nazgul_1HB_WitchKing",
        "Inventory.EquippedItemData:Nazgul_Melee_Mace_WitchKing",
        "DynamicResource.BundleDefinition:Nazgul_1HB_WitchKing",
        "Inventory.Item:Nazgul_Ranged_Curse_Generic",
        "Inventory.Item:Nazgul_Ranged_Curse_CantPath",
        "Inventory.EquippedItemData:Nazgul_Ranged_Curse",
        "Inventory.Item:I_Am_Nazgul_WitchKing",
        "Inventory.Item:I_Am_Nazgul_Any",
        "Inventory.Item:BloodNazgul",
        "Inventory.Item:Boss_LookAt_IT",
    ]:
        dec = fr.decode(sel, max_depth=1)
        log(f"\n[{sel}] -> {dec['ref'] if dec else 'MISSING'}")
        if dec:
            for f in dec["fields"]:
                val = f["value"]
                if val in ("None", [], False, 0, 76, "") and f["hash"] not in ("0x745c1217", "0x70ba7779", "0xacdeb7b3"):
                    continue
                log(f"  {f['name'] or 'None'} ({f['hash']}) [{f['kind']}] = {val}")

    # Also check Model:WitchKing / Model.SimpleModel* / ModelSimpleModelEntry
    log("\n--- AdditionalAssets / ModelSimpleModelEntry details ---")
    for ref_hex in ("0x8a300010", "0x98300027"):
        d = fr.decode(ref_hex, max_depth=1)
        log(f"{ref_hex}: {d}")

    # Check other Nazgul models & DLC3/Hammerhand/Isildur/Sauron for reference
    log("\n--- Other Nazgul/WitchKing variants & presets ---")
    for q in ("WitchKing", "Witchking", "Nazgul"):
        for r, c, n in fr.find(q, limit=200):
            if any(k in c for k in ("Character.Models", "Combat.Tree", "AI.Template", "Server.NPCBundle", "AI.SpawnAmbientAIType", "Preset", "Denizen", "Faction.")):
                log(f"  {c}:{n} [0x{r:08x}]")

    # 2. Check World_Common_Load in v4.8c vs vanilla
    log("\n--- World_Common_Load in v4.7/v4.8c ---")
    wcl = fr.decode("Server.NPCBundleList:World_Common_Load", max_depth=0)
    log(str(wcl))

    # 3. Pillar B: Nodes, Pools, Attacks, Predicates, Cooldowns, Distances
    log("\n=== PILLAR B: COMBAT TREE, NODES, POOLS, ATTACKS ===")
    wk_tree = fr.decode("Combat.Tree:AI_WitchKing", max_depth=0)
    node_refs = []
    for f in wk_tree["fields"]:
        if isinstance(f["value"], list):
            for x in f["value"]:
                if isinstance(x, str) and x.startswith("Combat.Node:"):
                    node_refs.append(x.split("[")[-1].rstrip("]"))

    pool_refs = set()
    log(f"Nodes in AI_WitchKing ({len(node_refs)}):")
    for nr in node_refs:
        nd = fr.decode(nr, max_depth=1)
        log(f"  Node {nd['selector']} [{nd['ref']}]:")
        for f in nd["fields"]:
            if f["value"] not in ("None", [], False, 0, 76, ""):
                log(f"    {f['hash']} ({f['name']}) = {f['value']}")
            vals = f["value"] if isinstance(f["value"], list) else [f["value"]]
            for v in vals:
                if isinstance(v, str) and v.startswith("Combat.AttackPool:"):
                    pool_refs.add(v.split("[")[-1].rstrip("]"))
                elif isinstance(v, dict) and v.get("fields"):
                    for sf in v["fields"]:
                        svals = sf["value"] if isinstance(sf["value"], list) else [sf["value"]]
                        for sv in svals:
                            if isinstance(sv, str) and sv.startswith("Combat.AttackPool:"):
                                pool_refs.add(sv.split("[")[-1].rstrip("]"))

    for r, _c, _n in fr.find("WitchKing", cat="Combat.AttackPool", limit=50):
        pool_refs.add(f"0x{r:08x}")

    attack_refs = []
    log(f"\nAttackPools ({len(pool_refs)}):")
    for pr in sorted(pool_refs):
        pd = fr.decode(pr, max_depth=1)
        log(f"\n  POOL {pd['selector']} [{pd['ref']}]:")
        for f in pd["fields"]:
            if f["hash"] == "0xf6bb663f":
                log(f"    Predicate: {f['value']}")
            elif f["hash"] == "0xe9b632db":
                vals = f["value"] if isinstance(f["value"], list) else [f["value"]]
                log(f"    Attacks ({len(vals)}): {vals}")
                for v in vals:
                    if isinstance(v, str) and v.startswith("Combat.Attack:"):
                        attack_refs.append(v.split("[")[-1].rstrip("]"))
            elif f["value"] not in ("None", [], False, 0, 76, ""):
                log(f"    {f['hash']} ({f['name']}) = {f['value']}")

    # Deduplicate attacks preserving order
    seen_atk = set()
    uniq_attacks = []
    for a in attack_refs:
        if a not in seen_atk:
            seen_atk.add(a)
            uniq_attacks.append(a)

    log(f"\nDecoded Attacks ({len(uniq_attacks)}):")
    cooldowns = set()
    distances = set()
    aoe_refs = set()
    for ar in uniq_attacks:
        ad = fr.decode(ar, max_depth=2)
        log(f"\n  ATTACK {ad['selector']} [{ad['ref']}]:")
        for f in ad["fields"]:
            v = f["value"]
            if v in ("None", [], False, 0, 76, ""):
                continue
            log(f"    {f['hash']} ({f['name']}) [{f['kind']}] = {v}")
            # Collect cooldowns, distances, AOEs
            txt = json.dumps(v)
            for m_prefix, bucket in [
                ("Combat.Cooldown:", cooldowns),
                ("Combat.Distance:", distances),
                ("Combat.AOE:", aoe_refs),
            ]:
                idx = 0
                while True:
                    pos = txt.find(m_prefix, idx)
                    if pos < 0:
                        break
                    br = txt.find("[0x", pos)
                    if br >= 0:
                        ebr = txt.find("]", br)
                        if ebr > br:
                            bucket.add(txt[br + 1 : ebr])
                    idx = pos + len(m_prefix)

    # Also check all WitchKing/Nazgul Cooldowns & Distances
    for q in ("WitchKing", "Nazgul"):
        for r, _c, _n in fr.find(q, cat="Combat.Cooldown", limit=50):
            cooldowns.add(f"0x{r:08x}")
        for r, _c, _n in fr.find(q, cat="Combat.Distance", limit=50):
            distances.add(f"0x{r:08x}")
        for r, _c, _n in fr.find(q, cat="Combat.AOE", limit=50):
            aoe_refs.add(f"0x{r:08x}")

    log(f"\n=== COOLDOWNS ({len(cooldowns)}) ===")
    for cr in sorted(cooldowns):
        log("  " + json.dumps(fr.decode(cr, max_depth=1), ensure_ascii=False))

    log(f"\n=== DISTANCES ({len(distances)}) ===")
    for dr in sorted(distances):
        log("  " + json.dumps(fr.decode(dr, max_depth=0), ensure_ascii=False))

    # CircleParticipants comparison
    log("\n=== COMBAT CIRCLE PARTICIPANTS & POLICY ===")
    for sel in [
        "Combat.CombatCircleParticipant:Nazgul_WitchKing",
        "Combat.CombatCircleParticipant:Nazgul",
        "Combat.CombatCircleParticipant:Nazgul_Hammerhand",
        "Combat.CombatCircleParticipant:Balrog",
        "Combat.CombatCircleParticipant:Orc_Warrior",
        "Combat.CombatCircleParticipant:Orc_Captain",
        "Combat.CombatCircleParticipant:Orc_Berserker",
        "Combat.CombatCircleParticipant:Orc_Slayer",
        "Combat.CombatCirclePolicy:AI_Nazgul_CirclePolicy",
        "Combat.CombatCirclePolicy:Orc_Generic",
        "AI.CombatThreatPicker:Nazgul",
        "AI.CombatThreat:Nazgul",
    ]:
        d = fr.decode(sel, max_depth=1)
        if d:
            log(f"\n[{sel}] ({d['ref']}):")
            for f in d["fields"]:
                log(f"  {f['hash']} ({f['name']}) = {f['value']}")

    # Playbook / SensorSets / Threat xrefs
    log("\n=== PLAYBOOK / THREAT / SENSOR XREFS ===")
    log("Xrefs to AI.CharacterTypes:WitchKing [0x40200025]:")
    for r, c, n in fr.xrefs("AI.CharacterTypes:WitchKing"):
        log(f"  <- {c}:{n} [0x{r:08x}]")
    log("Xrefs to Combat.CharacterType:AI_Nazgul [0x5bf0004e] (filtered for Playbook/AI):")
    for r, c, n in fr.xrefs("Combat.CharacterType:AI_Nazgul"):
        log(f"  <- {c}:{n} [0x{r:08x}]")

    # Check Playbook_All_Melee or similar to compare Balrog vs Nazgul
    for r, c, n in fr.find("Playbook", limit=40):
        d = fr.decode(r, max_depth=0)
        txt = json.dumps(d)
        if "Balrog" in txt or "Nazgul" in txt or "Troll" in txt:
            log(f"  Playbook {c}:{n} [0x{r:08x}] -> {d['fields']}")

    # 4. Pillar C: AOEs, Damage, Alignments
    log(f"\n=== PILLAR C: AOEs ({len(aoe_refs)}) & DAMAGE ===")
    for ar in sorted(aoe_refs):
        d = fr.decode(ar, max_depth=2)
        if d and ("Witch" in d["selector"] or "Nazgul" in d["selector"]):
            log(f"\n  AOE {d['selector']} [{d['ref']}]:")
            for f in d["fields"]:
                if f["value"] not in ("None", [], False, 0, 76, ""):
                    log(f"    {f['hash']} ({f['name']}) = {f['value']}")

    for vs in [
        "Combat.VariableFloatIndex:BaseHealth_AI_WitchKing",
        "Combat.VariableFloatIndex:BaseHealth_AI_Balrog",
        "Combat.VariableFloatIndex:BaseHealth_Orc_Captain",
        "Combat.VariableFloatIndex:BaseDmg_AI_Boss_M",
        "Combat.VariableFloatIndex:BaseDmg_AI_Boss_R",
        "Combat.VariableFloatIndex:BaseDmg_Orc_M",
        "Combat.Damage:DmgForm_WitchKing",
        "Combat.Damage:DmgForm_Nazgul",
        "Combat.Damage:DmgForm_Boss",
    ]:
        d = fr.decode(vs, max_depth=1)
        if d:
            log(f"  VAR/DMG {d['selector']} -> {d['fields']}")

    for r, c, n in fr.find("Boss", cat="Combat.VariableFloatIndex", limit=20):
        log(f"  {c}:{n} [0x{r:08x}] -> {fr.decode(r, max_depth=0)['fields']}")
    for r, c, n in fr.find("DmgForm", cat="Combat.Damage", limit=30):
        log(f"  {c}:{n} [0x{r:08x}] -> {fr.decode(r, max_depth=0)['fields']}")

    # 5. Pillar D: UI Idle & Audio & Bundles
    log("\n=== PILLAR D: UI IDLE & AUDIO & BUNDLES ===")
    ui = fr.decode("Faction.HierarchyUIAnimChoiceGroup:Idle", max_depth=2)
    log(f"HierarchyUIAnimChoiceGroup:Idle fields: {json.dumps(ui, ensure_ascii=False)}")

    # Inspect witchking.bndl & nazgul_base.bndl & nazgul_1hb_witchking.bndl
    oodle = archive_read.Monstey_Oodle(OODLE_PATH)
    for aname, vpath in [
        ("UI_Assets.Arch06", "bundles/modelcharacters/nazgul/witchking.bndl"),
        ("UI_Assets.Arch06", "bundles/modelcharacters/nazgul/nazgul_base.bndl"),
        ("UI_Assets.Arch06", "bundles/modelweapons/nazgul/1h_blunt/nazgul_1hb_witchking.bndl"),
    ]:
        try:
            blob = extract_from_archive(GAME_DIR / aname, vpath, oodle)
            strs = inspect_bndl_strings(blob)
            anix_or_mesh = [x for x in strs if any(ext in x.lower() for ext in (".anix", ".mesh", ".skel", ".bvr", "witch", "nazgul", "idle", "mace"))]
            log(f"\nBNDL [{aname}] {vpath} ({len(blob)} bytes, {len(anix_or_mesh)} relevant strings):")
            for s in anix_or_mesh[:120]:
                log(f"  {s}")
        except Exception as e:
            log(f"BNDL ERROR {vpath}: {e}")

    # Check if Patch_DLC3 / soundbundles has witchking sound bundles
    snd_rows = fr.conn.execute(
        "SELECT archive, vpath, size FROM archives WHERE vpath LIKE '%witchking%' AND vpath LIKE '%.bndl'"
    ).fetchall()
    log(f"\nWitchKing .bndl files across all mounted archives ({len(snd_rows)}):")
    for a, v, sz in snd_rows:
        log(f"  [{a}] {v} ({sz} bytes)")

    # Check speed/rate fields in CombatAttackAnimationData across all attacks
    log("\n=== CHECKING ANIMATION RATE / PLAYBACK SPEED FIELDS IN CombatAttackAnimationData ===")
    anim_field_hashes = {}
    for ar in uniq_attacks:
        ad = fr.decode(ar, max_depth=1)
        for f in ad["fields"]:
            if f["hash"] == "0xa7fe524e" and isinstance(f["value"], list):
                for sub in f["value"]:
                    if isinstance(sub, dict) and sub.get("fields"):
                        for sf in sub["fields"]:
                            anim_field_hashes[sf["hash"]] = (sf["name"], sf["kind"], sf["value"])
    for h, info in sorted(anim_field_hashes.items()):
        log(f"  {h}: {info}")

    out_path = NOTES_DIR / "witchking_analysis.txt"
    out_path.write_text("\n".join(out_lines), encoding="utf-8")
    fr.close()
    print(f"Wrote {out_path} ({out_path.stat().st_size} bytes, {len(out_lines)} lines)")


if __name__ == "__main__":
    main()
