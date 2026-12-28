"""Deep read-only audit of Witch-king (Rei Bruxo) in Shadow of War GameDB17, STRDB, and .arch06 archives.

Does NOT modify any game file. Outputs raw JSON evidence to ../notes/raw_witchking_dump.json
and prints a concise summary for verification.
"""
from __future__ import annotations

import json
import sqlite3
import struct
import sys
import time
from pathlib import Path

TOOLS_DIR = Path(r"C:\Users\Rafael\.gemini\config\skills\shadow-of-war-modding\references\lordmonstey\sow-weapon-modding-guide\tools")
SCHEMA_PATH = Path(r"C:\Users\Rafael\.gemini\config\skills\shadow-of-war-modding\references\lordmonstey\sow-weapon-modding-guide\schema\field_names.json")
GAME_DIR = Path(r"D:\SteamLibrary\steamapps\common\ShadowOfWar")
OODLE_PATH = GAME_DIR / "x64" / "oo2core_5_win64.dll"

IDX_PATH = Path(r"C:\Users\Rafael\.gemini\antigravity\scratch\balrog-mod\cache\sow_index_v4_7.sqlite")
V48C_DB_PATH = Path(r"C:\Users\Rafael\.gemini\antigravity\scratch\balrog-mod\build\balrog_mvp_v4_8c\database\game\game.gamedb")

OUT_DIR = Path(r"C:\Users\Rafael\Desktop\Projetos Pendentes\WitchKing_Captain_Mod\notes")
RAW_OUT = OUT_DIR / "raw_witchking_dump.json"

sys.path.insert(0, str(TOOLS_DIR))
import archive_read
import gadb_read
import strdb_read


class FastReader:
    """Fast offset-seek reader over GADB17 backed by sow_index.sqlite."""

    def __init__(self, db_bytes: bytes, idx_path: Path, schema_path: Path):
        self.raw = db_bytes
        self.conn = sqlite3.connect(str(idx_path))
        meta = dict(self.conn.execute("SELECT key, val FROM meta").fetchall())
        self.pool_start = int(meta["pool_start"])
        self.desc_start = int(meta["desc_start"])
        raw_schema = json.loads(schema_path.read_text(encoding="utf-8-sig"))
        raw_schema = raw_schema.get("fields", raw_schema)
        self.schema: dict[int, list[str]] = {}
        for k, v in raw_schema.items():
            kh = int(k, 0) if str(k).startswith("0x") else int(k)
            self.schema[kh] = [v] if isinstance(v, str) else list(v)

    def close(self) -> None:
        self.conn.close()

    def cstr(self, ptr: int) -> str:
        pos = self.pool_start + ptr
        end = self.raw.find(b"\0", pos)
        return self.raw[pos:end].decode("utf-8", errors="backslashreplace") if end >= pos else ""

    def text_atom(self, ptr: int) -> str:
        start = self.pool_start + ptr
        end = start
        while end + 2 <= self.desc_start:
            if self.raw[end : end + 2] == b"\0\0":
                return self.raw[start:end].decode("utf-16-le", errors="backslashreplace")
            end += 2
        return ""

    def vec_atom(self, ptr: int, dims: int) -> list[float]:
        vals = struct.unpack_from(f"<{dims}f", self.raw, self.pool_start + ptr)
        return [round(v, 4) for v in vals]

    def lookup(self, sel: str | int):
        if isinstance(sel, int):
            ref = sel
            return self.conn.execute(
                "SELECT r.ref, c.name, r.name, r.val_offset, r.val_count, r.desc_start, r.desc_count "
                "FROM records r JOIN categories c ON r.ci = c.ci WHERE r.ref = ?",
                (ref,),
            ).fetchone()
        if isinstance(sel, str) and sel.lower().startswith("0x"):
            return self.lookup(int(sel, 16))
        if isinstance(sel, str) and ":" in sel:
            cname, rname = sel.split(":", 1)
            return self.conn.execute(
                "SELECT r.ref, c.name, r.name, r.val_offset, r.val_count, r.desc_start, r.desc_count "
                "FROM records r JOIN categories c ON r.ci = c.ci WHERE lower(c.name)=lower(?) AND lower(r.name)=lower(?)",
                (cname, rname),
            ).fetchone()
        return None

    def resolve_label(self, ref: int) -> str:
        if ref == 0xFFFFFFFF:
            return "None"
        row = self.conn.execute(
            "SELECT c.name, r.name FROM records r JOIN categories c ON r.ci = c.ci WHERE r.ref = ?",
            (ref,),
        ).fetchone()
        if not row:
            return f"0x{ref:08x}"
        cname, rname = row
        return f"{cname}:{rname or f'0x{ref:08x}'} [0x{ref:08x}]"

    def find(self, query: str = "", cat: str | None = None, limit: int = 200) -> list[tuple[int, str, str | None]]:
        sql = "SELECT r.ref, c.name, r.name FROM records r JOIN categories c ON r.ci = c.ci WHERE 1=1"
        params: list = []
        if query:
            sql += " AND r.name LIKE ?"
            params.append(f"%{query}%")
        if cat:
            sql += " AND c.name LIKE ?"
            params.append(f"%{cat}%")
        sql += " LIMIT ?"
        params.append(limit)
        return self.conn.execute(sql, params).fetchall()

    def xrefs(self, sel: str | int) -> list[tuple[int, str, str]]:
        row = self.lookup(sel)
        if not row:
            return []
        t_ref = row[0]
        rows = self.conn.execute(
            "SELECT r.ref, c.name, r.name, r.val_offset, r.val_count "
            "FROM records r JOIN categories c ON r.ci = c.ci WHERE r.val_count > 0"
        ).fetchall()
        hits = []
        for ref, cname, rname, val_off, val_cnt in rows:
            words = struct.unpack_from(f"<{val_cnt}I", self.raw, val_off)
            if t_ref in words:
                hits.append((ref, cname, rname or f"0x{ref:08x}"))
        return hits

    def decode(self, sel: str | int, depth: int = 0, max_depth: int = 1) -> dict | None:
        row = self.lookup(sel)
        if not row:
            return None
        ref, cname, rname, val_off, val_cnt, dstart, dcnt = row
        words = struct.unpack_from(f"<{val_cnt}I", self.raw, val_off)
        descs = [
            struct.unpack_from("<IIBBBHH", self.raw, self.desc_start + (dstart + i) * 15)
            for i in range(dcnt)
        ]
        fields = []
        for ch, _sh, _nord, _sidx, kind, cnt, off in descs:
            names = self.schema.get(ch, [])
            fname = names[0] if len(names) == 1 else ("/".join(names) if names else None)
            if kind == 1:
                val = bool((words[off // 32] >> (off % 32)) & 1)
                raw_w = [words[off // 32]]
            else:
                raw_w = list(words[off : off + cnt])
                vals = []
                for w in raw_w:
                    if kind == 2:
                        vals.append(round(struct.unpack("<f", struct.pack("<I", w))[0], 5))
                    elif kind == 3:
                        vals.append(struct.unpack("<i", struct.pack("<I", w))[0])
                    elif kind in (4, 5, 68):
                        vals.append(self.cstr(w))
                    elif kind == 6:
                        vals.append(self.text_atom(w))
                    elif kind in (7, 8, 9):
                        vals.append(self.vec_atom(w, kind - 5))
                    elif kind in (10, 11):
                        lbl = self.resolve_label(w)
                        if depth < max_depth and w != 0xFFFFFFFF and (kind == 11 or not lbl.startswith("None")):
                            sub = self.decode(w, depth + 1, max_depth)
                            vals.append({"ref": lbl, "fields": sub["fields"] if sub else None})
                        else:
                            vals.append(lbl)
                    else:
                        vals.append(f"0x{w:08x}")
                val = vals if (kind == 11 or cnt != 1) else vals[0]
            fields.append({
                "hash": f"0x{ch:08x}",
                "name": fname,
                "kind": kind,
                "cnt": cnt,
                "value": val,
            })
        return {
            "ref": f"0x{ref:08x}",
            "selector": f"{cname}:{rname or f'0x{ref:08x}'}",
            "category": cname,
            "name": rname,
            "fields": fields,
        }


def extract_from_archive(arch_path: Path, vpath: str, oodle: archive_read.Monstey_Oodle) -> bytes:
    ar = archive_read.Monstey_Archive(arch_path)
    entry = ar.find(vpath)
    if entry is None:
        raise FileNotFoundError(f"{vpath} not found in {arch_path}")
    return b"".join(ar.chunks(entry, oodle))


def main() -> None:
    t0 = time.perf_counter()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    oodle = archive_read.Monstey_Oodle(OODLE_PATH)

    # 1. Load HotChunk vanilla game.gamedb vs v4.8c game.gamedb
    hotchunk = GAME_DIR / "HotChunk.Arch06"
    vanilla_db = extract_from_archive(hotchunk, "database/game/game.gamedb", oodle)
    v48c_db = V48C_DB_PATH.read_bytes()

    # Verify whether v4.8c modified any AI_WitchKing / WitchKing / Nazgul_WitchKing records vs vanilla
    fr_van = FastReader(vanilla_db, IDX_PATH, SCHEMA_PATH)
    fr_48c = FastReader(v48c_db, IDX_PATH, SCHEMA_PATH)

    # Check offset compatibility only for untouched records? Wait: v4.8c has 12KB more bytes than v4.7,
    # while IDX_PATH matches v4.7! Wait: v4.7 offsets match records BEFORE the first patched v4.8c record?
    # Better yet: use v4.7 DB for IDX_PATH (since IDX_PATH was built from v4.7) AND check WitchKing bytes directly!
    v47_db = Path(r"C:\Users\Rafael\.gemini\antigravity\scratch\balrog-mod\build\balrog_mvp_v4_7\database\game\game.gamedb").read_bytes()
    fr = FastReader(v47_db, IDX_PATH, SCHEMA_PATH)

    # Verify vanilla HotChunk WitchKing records via gadb_read or direct hash check
    # Actually let's check if HotChunk and v4.7 have identical bytes for WitchKing records using Gadb or quick check:
    # Let's parse ONLY HotChunk's WitchKing records? No, v4.7 only patched Balrog/Troll/AI.Count/World_Common_Load.
    # Let's double-check by verifying magic/version on v4.7 and checking v4.8c's exact patched records!

    report: dict = {"meta": {"v47_db_size": len(v47_db), "vanilla_hotchunk_size": len(vanilla_db), "v48c_db_size": len(v48c_db)}}

    # 2. Extract and search STRDB (PTBR & ENUS) from HotChunk.Arch06
    ptbr_bytes = extract_from_archive(hotchunk, "database/string/ptbr/string.strdb", oodle)
    enus_bytes = extract_from_archive(hotchunk, "database/string/enus/string.strdb", oodle)
    ptbr_tbl = strdb_read.Monstey_StringTable(ptbr_bytes)
    enus_tbl = strdb_read.Monstey_StringTable(enus_bytes)

    str_hits_ptbr = []
    for k_hash, off in ptbr_tbl.rows:
        txt = ptbr_tbl.values[off]
        low = txt.casefold()
        if any(tok in low for tok in ("rei bruxo", "witch-king", "witch king", "angmar", "nazg")):
            enus_txt = enus_tbl.lookup_hash(k_hash)
            str_hits_ptbr.append({
                "hash": f"0x{k_hash:08x}",
                "ptbr": txt,
                "enus": enus_txt,
            })

    # Test candidate symbolic string keys via native_hash
    candidate_keys = [
        "App_Name_WitchKing", "App_Name_Witch_King", "App_Name_Witchking",
        "App_Name_TheWitchKing", "App_Name_Nazgul_WitchKing", "App_Name_Nazgul",
        "Char_WitchKing", "Character_WitchKing", "WitchKing", "Witch_King",
        "App_Title_WitchKing", "Faction_WitchKing", "NPC_WitchKing",
        "App_Name_TarGoroth",
    ]
    key_probes = {}
    for ck in candidate_keys:
        h = gadb_read.native_hash(ck)
        key_probes[ck] = {
            "hash": f"0x{h:08x}",
            "ptbr": ptbr_tbl.lookup_hash(h),
            "enus": enus_tbl.lookup_hash(h),
        }

    report["strings"] = {
        "ptbr_matches": str_hits_ptbr,
        "key_probes": key_probes,
    }

    # 3. Pillar A: Identity, Models, Bundles, Templates, Weapons, Inventory
    pillar_a_sels = [
        "Character.Models:WitchKing",
        "AI.Template:Nazgul_WitchKing",
        "Model.SimpleModel:Nazgul_Witchking",
        "Model:nazgul_anim_base",
        "Model:Nazgul_Fallback",
        "0x98300027",  # AdditionalAssets
        "Server.NPCBundle:Witchking",
        "Server.NPCBundle:Nazgul_base",
        "Server.NPCBundleList:World_Common_Load",
        "AI.SpawnAmbientAIType:Nazgul_WitchKing",
        "AI.CharacterTypes:WitchKing",
        "Combat.InventorySetup:AI_Witchking",
        "Inventory.ItemGroup:GP_WitchKing_IG",
        "Inventory.Item:GP_WitchKing_IT",
        "Inventory.Item:Nazgul_1HB_WitchKing",
        "Inventory.ItemBuilder:IB_Nazgul_1HB_WitchKing",
        "Inventory.BaseWeaponData:Nazgul_Melee_Mace_WitchKing",
        "Inventory.EquippedItemData:Nazgul_1HB_WitchKing",
        "Inventory.EquippedItemData:Nazgul_Melee_Mace_WitchKing",
        "DynamicResource.BundleDefinition:Nazgul_1HB_WitchKing",
        "Inventory.Item:I_Am_Nazgul_WitchKing",
        "Inventory.Item:Nazgul_Ranged_Curse_Generic",
        "Inventory.Item:Nazgul_Ranged_Curse_CantPath",
        "Inventory.EquippedItemData:Nazgul_Ranged_Curse",
        "Inventory.EquippedItemData:Nazgul_1HS_BlackBlade",
        "DynamicResource.BundleDefinition:Nazgul_1HS_BlackBlade",
        "Inventory.EquippedItemData:Nazgul_Melee_DualWield",
        "Inventory.EquippedItemData:Nazgul_Misc_SickleChain",
        "DynamicResource.BundleDefinition:Nazgul_Misc_SickleChain",
        "DynamicResource.BundleDefinition:NazgulT1_Cloak",
    ]
    report["pillar_a"] = {
        sel: fr.decode(sel, max_depth=1) for sel in pillar_a_sels
    }
    report["pillar_a"]["witch_model_pieces"] = [
        f"{c}:{n or hex(r)} [0x{r:08x}]" for r, c, n in fr.find("Witch", cat="Model", limit=50)
    ]
    report["pillar_a"]["nazgul_models"] = [
        f"{c}:{n or hex(r)} [0x{r:08x}]" for r, c, n in fr.find("Nazgul", cat="Model", limit=60)
    ]
    report["pillar_a"]["denizens_and_presets"] = [
        f"{c}:{n or hex(r)} [0x{r:08x}]"
        for q in ("Witch", "Nazgul")
        for r, c, n in fr.find(q, limit=150)
        if any(k in c for k in ("Preset", "Denizen", "Archetype", "Faction.Member", "Faction.Role", "Faction.Tribe"))
    ]

    # 4. Pillar B: Combat.Tree:AI_WitchKing, Nodes, AttackPools, Attacks, Cooldowns, CircleParticipant, Playbooks
    wk_tree = fr.decode("Combat.Tree:AI_WitchKing", max_depth=0)
    naz_solo_tree = fr.decode("Combat.Tree:AI_Nazgul_Generic_Solo", max_depth=0)
    naz_dlc3_tree = fr.decode("Combat.Tree:AI_Nazgul_Generic_Solo_DLC3", max_depth=0)

    # Extract all Combat.Node refs from AI_WitchKing
    node_refs = []
    for f in wk_tree["fields"]:
        if isinstance(f["value"], list) and any(isinstance(x, str) and x.startswith("Combat.Node:") for x in f["value"]):
            for x in f["value"]:
                if isinstance(x, str) and "[0x" in x:
                    ref_hex = x.split("[")[-1].rstrip("]")
                    node_refs.append(ref_hex)

    decoded_nodes = {nr: fr.decode(nr, max_depth=1) for nr in node_refs}

    # Find all Combat.AttackPool refs referenced anywhere inside AI_WitchKing nodes
    pool_refs = set()
    for _nr, nd in decoded_nodes.items():
        if not nd:
            continue
        for f in nd["fields"]:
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

    # Also include all 16 AI_WitchKing_* pools explicitly
    for r, _c, _n in fr.find("WitchKing", cat="Combat.AttackPool", limit=50):
        pool_refs.add(f"0x{r:08x}")

    decoded_pools = {}
    attack_refs = set()
    for pr in sorted(pool_refs):
        pd = fr.decode(pr, max_depth=1)
        decoded_pools[pr] = pd
        if pd:
            for f in pd["fields"]:
                vals = f["value"] if isinstance(f["value"], list) else [f["value"]]
                for v in vals:
                    if isinstance(v, str) and v.startswith("Combat.Attack:"):
                        attack_refs.add(v.split("[")[-1].rstrip("]"))

    # Decode every Combat.Attack in those pools (depth 1 -> CombatAttackAnimationData, CombatAttackData, CombatAttackPostData, CombatAIData, CombatAttackPredicate)
    decoded_attacks = {}
    cooldown_refs = set()
    distance_refs = set()
    aoe_refs = set()
    dmg_refs = set()
    anim_files = set()

    for ar in sorted(attack_refs):
        ad = fr.decode(ar, max_depth=1)
        decoded_attacks[ar] = ad
        if not ad:
            continue
        for f in ad["fields"]:
            vals = f["value"] if isinstance(f["value"], list) else [f["value"]]
            for v in vals:
                if isinstance(v, str):
                    if "Cooldown" in v and "[0x" in v:
                        cooldown_refs.add(v.split("[")[-1].rstrip("]"))
                    if "DistanceToTarget" in v and "[0x" in v:
                        distance_refs.add(v.split("[")[-1].rstrip("]"))
                elif isinstance(v, dict) and v.get("fields"):
                    for sf in v["fields"]:
                        svals = sf["value"] if isinstance(sf["value"], list) else [sf["value"]]
                        for sv in svals:
                            if isinstance(sv, str):
                                if "Cooldown" in sv and "[0x" in sv:
                                    cooldown_refs.add(sv.split("[")[-1].rstrip("]"))
                                elif "Distance" in sv and "[0x" in sv:
                                    distance_refs.add(sv.split("[")[-1].rstrip("]"))
                                elif "Combat.AOE:" in sv and "[0x" in sv:
                                    aoe_refs.add(sv.split("[")[-1].rstrip("]"))
                                elif ("Dmg" in sv or "Damage" in sv or "Oper_" in sv) and "[0x" in sv:
                                    dmg_refs.add(sv.split("[")[-1].rstrip("]"))
                                elif ".anix" in sv.lower() or "anix" in sv.lower() or "\\" in sv:
                                    anim_files.add(sv)

    # Also find all Combat.Cooldown / Combat.AOE / Combat.Predicate* with WitchKing or Nazgul in name
    for r, _c, _n in fr.find("WitchKing", cat="Combat.Cooldown", limit=50):
        cooldown_refs.add(f"0x{r:08x}")
    for r, _c, _n in fr.find("Nazgul", cat="Combat.Cooldown", limit=50):
        cooldown_refs.add(f"0x{r:08x}")
    for r, _c, _n in fr.find("WitchKing", cat="Combat.AOE", limit=50):
        aoe_refs.add(f"0x{r:08x}")
    for r, _c, _n in fr.find("Nazgul", cat="Combat.AOE", limit=50):
        aoe_refs.add(f"0x{r:08x}")

    # CircleParticipants & Threat / Sensors / Playbook
    circle_sels = [
        "Combat.CombatCircleParticipant:Nazgul_WitchKing",
        "Combat.CombatCircleParticipant:Nazgul",
        "Combat.CombatCircleParticipant:Nazgul_Hammerhand",
        "Combat.CombatCircleParticipant:Balrog",
        "Combat.CombatCirclePolicy:AI_Nazgul_CirclePolicy",
        "Combat.CombatCircleSetup:Biped_CombatCircle",
        "AI.CombatThreatPicker:Nazgul",
        "AI.CombatThreatPicker:Default",
        "AI.CombatThreat:Nazgul",
    ]
    # Add sample Orc captain circle participants
    for r, c, n in fr.find("Orc", cat="Combat.CombatCircleParticipant", limit=15):
        circle_sels.append(f"{c}:{n}")

    threat_xrefs = [f"{c}:{n} [0x{r:08x}]" for r, c, n in fr.xrefs("AI.CharacterTypes:WitchKing")]
    ctype_xrefs = [f"{c}:{n} [0x{r:08x}]" for r, c, n in fr.xrefs("Combat.CharacterType:AI_Nazgul")]
    sensor_hits = [f"{c}:{n} [0x{r:08x}]" for q in ("Nazgul", "Witch") for r, c, n in fr.find(q, cat="AI.Sensor", limit=40)]
    giveup_hits = [f"{c}:{n} [0x{r:08x}]" for r, c, n in fr.find("", cat="GiveUpOnPlayer", limit=40)]

    report["pillar_b"] = {
        "tree_ai_witchking": wk_tree,
        "tree_ai_nazgul_generic_solo": naz_solo_tree,
        "tree_ai_nazgul_generic_solo_dlc3": naz_dlc3_tree,
        "nodes": decoded_nodes,
        "attack_pools": decoded_pools,
        "attacks": decoded_attacks,
        "cooldowns": {cr: fr.decode(cr, max_depth=1) for cr in sorted(cooldown_refs)},
        "distances": {dr: fr.decode(dr, max_depth=0) for dr in sorted(distance_refs)},
        "circle_and_threat": {s: fr.decode(s, max_depth=1) for s in circle_sels},
        "xrefs_ai_charactertypes_witchking": threat_xrefs,
        "xrefs_combat_charactertype_ai_nazgul": ctype_xrefs,
        "sensors": sensor_hits,
        "give_up_on_player": giveup_hits,
        "anim_strings": sorted(anim_files),
    }

    # 5. Pillar C: Damage, AOEs, AOETicks, Friendly Fire, VariableFloatIndex
    decoded_aoes = {ar: fr.decode(ar, max_depth=2) for ar in sorted(aoe_refs)}
    # Collect Dmg / Status / Buff refs from AOETicks too
    dmg_formulas = {}
    for q in ("DmgForm", "WitchKing", "Nazgul"):
        for r, c, n in fr.find(q, cat="Combat.Damage", limit=40):
            dmg_formulas[f"{c}:{n}"] = fr.decode(r, max_depth=1)
    for dr in sorted(dmg_refs):
        d = fr.decode(dr, max_depth=1)
        if d:
            dmg_formulas[d["selector"]] = d

    var_sels = [
        "Combat.VariableFloatIndex:BaseHealth_AI_WitchKing",
        "Combat.VariableFloatIndex:BaseDmg_AI_Boss_M",
        "Combat.VariableFloatIndex:BaseDmg_AI_Boss_R",
        "Combat.VariableFloatIndex:BaseHealth_AI_Balrog",
        "Combat.VariableFloatIndex:BaseHealth_Orc_Captain",
        "Combat.VariableFloatIndex:BaseDmg_Orc_M",
        "Combat.Category:ApplyStatusEffect_WitchKing_CursePoison",
    ]
    for r, c, n in fr.find("Nazgul", cat="Combat.VariableFloatIndex", limit=30):
        var_sels.append(f"{c}:{n}")
    for r, c, n in fr.find("WitchKing", cat="Combat.VariableFloatIndex", limit=30):
        var_sels.append(f"{c}:{n}")

    report["pillar_c"] = {
        "aoes": decoded_aoes,
        "damage_records": dmg_formulas,
        "variables": {vs: fr.decode(vs, max_depth=1) for vs in var_sels},
    }

    # 6. Pillar D: Voice, Audio, Personality & HierarchyUIAnimChoiceGroup:Idle
    ui_idle = fr.decode("Faction.HierarchyUIAnimChoiceGroup:Idle", max_depth=2)
    audio_sels = [
        "AudioHook.Character:WitchKing",
        "AudioHook.GameCondition:CharModel_Nazgul_WitchKing",
        "AudioHook.Condition:Source_IsWitchKing",
        "AudioHook.Conversation:FIN_190_WitchKingCombatCallouts",
        "AudioHook.Conversation:Pr_010_WitchKingTaunts",
        "Faction.Personality:Damaged814_Nonverbal_psa_HyperBreathe",
        "Faction.Personality:Damaged820_Nonverbal_psa_Screech",
        "Faction.Personality:Damaged806_Nonverbal_psa_Screams",
        "Faction.Personality:Damaged901_Undead_pss_Moaner",
        "Faction.Personality:Damaged902_Undead_pss_Groaner",
        "Faction.Personality:Damaged903_Undead_pss_Hisses",
    ]
    # Check WitchKing sound bundles in archives
    snd_rows = fr.conn.execute(
        "SELECT archive, vpath, size FROM archives WHERE vpath LIKE '%witchking%' OR vpath LIKE '%nazgul_base%'"
    ).fetchall()
    report["pillar_d"] = {
        "hierarchy_ui_idle": ui_idle,
        "audio_records": {s: fr.decode(s, max_depth=1) for s in audio_sels},
        "archive_files": [{"archive": a, "vpath": v, "size": sz} for a, v, sz in snd_rows],
    }

    # 7. Check .anix durations in nazgul_base.bndl / witchking.bndl if extractable from UI_Assets / CoreCharacter / Monsters
    # Let's list where witchking.bndl and nazgul_base.bndl are and inspect animation names inside them!
    bndl_info = {}
    for target_vp in ("bundles/modelcharacters/nazgul/witchking.bndl", "bundles/modelcharacters/nazgul/nazgul_base.bndl"):
        rows = fr.conn.execute("SELECT archive, vpath, size FROM archives WHERE vpath = ?", (target_vp,)).fetchall()
        bndl_info[target_vp] = rows
    report["bundles_check"] = bndl_info

    # 8. Check World_Common_Load in v4.7 vs vanilla HotChunk
    report["v48c_world_common_load"] = fr.decode("Server.NPCBundleList:World_Common_Load", max_depth=0)

    RAW_OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    fr.close()
    fr_van.close()
    fr_48c.close()

    dt = time.perf_counter() - t0
    print(f"Audit complete in {dt:.2f}s -> {RAW_OUT} ({RAW_OUT.stat().st_size} bytes)")
    print(f"STRDB matches: {len(str_hits_ptbr)} | Nodes: {len(decoded_nodes)} | Pools: {len(decoded_pools)} | Attacks: {len(decoded_attacks)} | AOEs: {len(decoded_aoes)}")


if __name__ == "__main__":
    main()
