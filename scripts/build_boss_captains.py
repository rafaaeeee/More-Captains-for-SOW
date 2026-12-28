"""Modular Boss Captains Archive Builder (BossCaptains_Unified.arch06 & standalone --only builds).

Uses FastGadb (SQLite-indexed GADB17 patcher) with a single-flush MutableGadb cache so multiple
passes over the same record accumulate cleanly without overwriting prior edits.
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import sqlite3
import struct
import sys
import time
from pathlib import Path

sys.path.insert(0, r"C:\Users\Rafael\.gemini\config\skills\sow-fast-workbench\scripts")
from fast_gadb import FastGadb, pack_uncompressed_gamedb_arch06, verify_gadb_fast

from blindagem_guard import (
    ALL_BOSSES,
    claim_orphan,
    reset_orphan_claims,
    update_lock_file,
    verify_frozen_bosses,
)

PROJECT_ROOT = Path(r"C:\Users\Rafael\Desktop\Projetos Pendentes\WitchKing_Captain_Mod")
BUILD_ROOT = PROJECT_ROOT / "build_v76_final"
LOCK_JSON = Path(__file__).with_name("frozen_bosses_hashes.json")

V48C_DB = Path(r"C:\Users\Rafael\.gemini\antigravity\scratch\balrog-mod\build\balrog_mvp_v4_8c\database\game\game.gamedb")
V48C_ARCH = Path(r"C:\Users\Rafael\.gemini\antigravity\scratch\balrog-mod\build\balrog_mvp_v4_8c.arch06")
V47_IDX = Path(r"C:\Users\Rafael\.gemini\antigravity\scratch\balrog-mod\cache\sow_index_v4_7.sqlite")

VANILLA_DB = PROJECT_ROOT / "cache" / "vanilla_game.gamedb"
VANILLA_IDX = PROJECT_ROOT / "cache" / "sow_index_vanilla.sqlite"


def f32_word(val: float) -> int:
    return struct.unpack("<I", struct.pack("<f", val))[0]


def u32_int(val: int) -> int:
    return val & 0xFFFFFFFF


class MutableGadb:
    """Single-flush record/descriptor cache on top of FastGadb.

    Guarantees each modified record ref is cloned once (if resized) and flushed
    once at the end so multi-step edits to a single record never clobber one another.
    """

    def __init__(self, fg: FastGadb):
        self.fg = fg
        self._recs: dict[int, tuple] = {}
        self._words: dict[int, list[int]] = {}
        self._dstarts: dict[int, int] = {}
        self._cloned: set[int] = set()

    def load(self, selector: str | int) -> tuple[int, tuple, list[int], int]:
        rec = self.fg.select(selector)
        ref = rec[0]
        if ref not in self._words:
            self._recs[ref] = rec
            self._words[ref] = self.fg.get_words(rec)
            self._dstarts[ref] = rec[5]
        return ref, self._recs[ref], self._words[ref], self._dstarts[ref]

    def ensure_cloned(self, ref: int) -> int:
        if ref not in self._cloned:
            self._dstarts[ref] = self.fg.clone_descs(self._recs[ref])
            self._cloned.add(ref)
        return self._dstarts[ref]

    def has_field(self, selector: str | int, chash: int) -> bool:
        ref, rec, _w, ds = self.load(selector)
        for i in range(rec[6]):
            ch, *_ = struct.unpack("<IIBBBHH", self.fg.descriptors[ds + i])
            if ch == chash:
                return True
        return False

    def get_scalar(self, selector: str | int, chash: int) -> int:
        ref, rec, words, ds = self.load(selector)
        for i in range(rec[6]):
            ch, _sh, _nord, _sidx, kind, _cnt, off = struct.unpack("<IIBBBHH", self.fg.descriptors[ds + i])
            if ch == chash:
                if kind == 1:
                    widx = off // 32
                    mask = 1 << (off % 32)
                    return 1 if (words[widx] & mask) else 0
                return words[off]
        raise KeyError(f"Missing scalar field 0x{chash:08x} on {selector}")

    def set_scalar(self, selector: str | int, chash: int, value: int) -> bool:
        ref, rec, words, ds = self.load(selector)
        return self.fg.set_field(rec, words, chash, value, ds)

    def get_array(self, selector: str | int, chash: int) -> list[int]:
        ref, rec, words, ds = self.load(selector)
        for i in range(rec[6]):
            ch, _sh, _nord, _sidx, _kind, cnt, off = struct.unpack("<IIBBBHH", self.fg.descriptors[ds + i])
            if ch == chash:
                return list(words[off : off + cnt])
        raise KeyError(f"Missing array field 0x{chash:08x} on {selector}")

    def set_array(self, selector: str | int, chash: int, new_vals: list[int]) -> bool:
        ref, rec, words, ds = self.load(selector)
        ds = self.ensure_cloned(ref)
        for i in range(rec[6]):
            ch, sh, nord, sidx, kind, cnt, off = struct.unpack("<IIBBBHH", self.fg.descriptors[ds + i])
            if ch == chash:
                if len(new_vals) <= cnt:
                    words[off : off + len(new_vals)] = new_vals
                    new_off = off
                else:
                    new_off = len(words)
                    words.extend(new_vals)
                self.fg.descriptors[ds + i] = bytearray(
                    struct.pack("<IIBBBHH", ch, sh, nord, sidx, kind, len(new_vals), new_off)
                )
                return True
        return False

    def append_vec2_atom(self, x: float, y: float) -> int:
        cur = self.fg.pool_size + len(self.fg.extra_pool)
        pad = (-cur) % 4
        if pad:
            self.fg.extra_pool.extend(b"\x00" * pad)
        off = self.fg.pool_size + len(self.fg.extra_pool)
        assert off % 4 == 0, f"Unaligned pool offset: {off}"
        self.fg.extra_pool.extend(struct.pack("<2f", x, y))
        return off

    def append_string_atom(self, text: str) -> int:
        return self.fg.append_pool_string(text)

    def clone_record_from(self, dst_selector: str | int, src_selector: str | int) -> int:
        src_ref, src_rec, src_words, src_ds = self.load(src_selector)
        dst_ref, dst_rec, _dst_words, _dst_ds = self.load(dst_selector)
        assert src_rec[6] == dst_rec[6], (
            f"Descriptor schema mismatch cloning {src_selector} (dc={src_rec[6]}) -> {dst_selector} (dc={dst_rec[6]})"
        )
        new_ds = len(self.fg.descriptors)
        for i in range(src_rec[6]):
            self.fg.descriptors.append(bytearray(self.fg.descriptors[src_ds + i]))
        self._dstarts[dst_ref] = new_ds
        self._cloned.add(dst_ref)
        self._words[dst_ref] = list(src_words)
        return dst_ref

    def find_records(self, query: str, category: str) -> list[tuple[int, str]]:
        return self.fg.conn.execute(
            "SELECT r.ref, r.name FROM records r JOIN categories c ON r.ci=c.ci "
            "WHERE c.name=? AND r.name LIKE ? ORDER BY r.ref",
            (category, f"%{query}%"),
        ).fetchall()

    def scan_word_xrefs(self, target_ref: int) -> list[tuple[int, str, str]]:
        pb = struct.pack("<I", target_ref)
        pos = 0
        out: list[tuple[int, str, str]] = []
        raw = self.fg.raw
        while True:
            idx = raw.find(pb, pos)
            if idx < 0:
                break
            pos = idx + 4
            row = self.fg.conn.execute(
                "SELECT r.ref, c.name, COALESCE(r.name, '') FROM records r JOIN categories c ON r.ci=c.ci "
                "WHERE r.val_offset <= ? AND (r.val_offset + r.val_count*4) > ?",
                (idx, idx),
            ).fetchone()
            if row:
                out.append(row)
        return out

    def flush(self) -> int:
        for ref, rec in self._recs.items():
            self.fg.patch_record(rec, self._words[ref], self._dstarts[ref])
        return len(self._recs)


def patch_ai_count_limits(mg: MutableGadb) -> None:
    """Apply verified CheckAICountLimits (<= 230) battle caps for standalone builds."""
    ai_count_targets = [
        ("AI.Count.Configuration:Default",         215, 50, 60, 70, 15, 1, 200),
        ("AI.Count.Configuration:Assault",         215, 50, 60, 70, 15, 1, 200),
        ("AI.Count.Configuration:Firebird",        215, 50, 60, 70, 15, 1, 200),
        ("AI.Count.Configuration:FinalePart1",     210, 50, 60, 70, 20, 1, 200),
        ("AI.Count.Configuration:DLC3_MoreBodies", 180, 50, 60, 70, 50, 1, 200),
    ]
    for sel, amb, hi, med, low, dead, run_sim, sim_anims in ai_count_targets:
        assert amb + dead <= 230
        assert hi + med + low + dead <= 256
        assert amb >= hi + med + low
        assert mg.set_scalar(sel, 0x44F3821C, u32_int(amb))
        assert mg.set_scalar(sel, 0xA6B24382, u32_int(hi))
        assert mg.set_scalar(sel, 0xB3575CA4, u32_int(med))
        assert mg.set_scalar(sel, 0xFA53278C, u32_int(low))
        assert mg.set_scalar(sel, 0x7F160030, u32_int(dead))
        assert mg.set_scalar(sel, 0x96FD7DD2, run_sim)
        assert mg.set_scalar(sel, 0x0807A903, u32_int(sim_anims))

    token_updates = [
        (0x6CF00001, 18,  8, 12, 30),
        (0x6CF00002,  8,  8,  8,  0),
        (0x6CF00004, -1, -1, 18,  0),
        (0x6CF00005, -1, 18, 18, 30),
        (0x6CF00003, -1, -1, 30, 15),
    ]
    for sref, hi, med, low, sim in token_updates:
        assert mg.set_scalar(sref, 0x7E8658A0, u32_int(hi))
        assert mg.set_scalar(sref, 0x3C431EEB, u32_int(med))
        assert mg.set_scalar(sref, 0x9BB84D02, u32_int(low))
        assert mg.set_scalar(sref, 0xCB838096, u32_int(sim))


def patch_witchking(mg: MutableGadb) -> dict[str, int]:
    """Apply all Phase 2 Witch-king of Angmar Boss Captain & combat upgrades."""
    NONE = 0xFFFFFFFF

    # --- A. Core Identity, Preload, Siege & Follower Readiness ---
    wk_tree = "Combat.Tree:AI_WitchKing"
    assert mg.set_scalar(wk_tree, 0xACDEB7B3, 0x64800091)  # AI.Template:Nazgul_WitchKing
    assert mg.set_scalar(wk_tree, 0x745C1217, 1)           # CanBecomeFactionMember = True
    assert mg.set_scalar(wk_tree, 0xB515B665, 0x2F500000)  # Combat.XPSetup:Orc
    assert mg.set_scalar(wk_tree, 0xC65536F9, 0x35200114)  # Assault_Capture_Off_Rate
    assert mg.set_scalar(wk_tree, 0xCA514967, 0x35200234)  # Assault_Capture_Def_Rate

    atk_nodes = [0x142001D3, 0x142000B1, 0x1420003C, 0x1420021D, 0x1420004D]
    assert mg.set_array(wk_tree, 0xC016C081, atk_nodes)

    # Repurpose unused AI_Spider_CirclePolicy (0x70E00004) for all-target Boss NPC combat (Orcs, Ologs & Beasts)
    assert mg.set_scalar(0x68100020, 0x0DBD2D23, 0x7F200013)  # GenericVsFellBeast
    assert mg.set_scalar(0x68100020, 0xE79046C9, 0x57100021)  # FellBeast
    assert mg.set_scalar(0x68100021, 0x0DBD2D23, 0x7F20002D)  # Nazgul_WitchKing
    assert mg.set_scalar(0x68100021, 0xE79046C9, 0x57100074)  # Characters_All
    assert mg.set_scalar(0x68100022, 0x0DBD2D23, NONE)
    assert mg.set_scalar(0x68100022, 0xE79046C9, NONE)
    assert mg.set_scalar(0x68100023, 0x0DBD2D23, NONE)
    assert mg.set_scalar(0x68100023, 0xE79046C9, NONE)
    assert mg.set_scalar(wk_tree, 0x30C0534A, 0x70E00004)      # Dedicated Boss CirclePolicy
    assert mg.set_scalar(wk_tree, 0x8A12B740, NONE)            # Combat.VisionModeFXSetup -> None

    # Enable free AI selection (0x9863B9D7 = 1) & bypass CirclePlay token lock (0x190951BF = 0)
    for node_ref in (0x142000B1, 0x1420003C, 0x1420021D, 0x14200009, 0x142004D0, 0x142004D1, 0x142000FB):
        assert mg.set_scalar(node_ref, 0x9863B9D7, 1)
        assert mg.set_scalar(node_ref, 0x190951BF, 0)

    rec_nodes = [n for n in mg.get_array(wk_tree, 0x8BE6057F) if n != 0x142004C9]  # remove Summon_Phase_Recoils
    assert mg.set_array(wk_tree, 0x8BE6057F, rec_nodes)

    assert mg.set_scalar("AI.SpawnAmbientAIType:Nazgul_WitchKing", 0x70BA7779, 1)  # GruntPlayerFollowerStatus = 1
    if mg.has_field("AI.CharacterTypes:WitchKing", 0x40B5D178):
        assert mg.set_scalar("AI.CharacterTypes:WitchKing", 0x40B5D178, 1)

    # Fix AI perception/target selection vs Orcs, allied alignment, solid armor & clean NavMarker
    # v14: Instant 360-deg 60m Nazgul_Generic_Solo sight + proactive Biped SensorSet/TargetSelectSet (no dead-body sensors)
    assert mg.set_scalar(0x40200025, 0x7F3C2CF5, 0x62D00001)  # AI.Perception:Nazgul_Generic_Solo
    vert_20m = mg.append_vec2_atom(-2000.0, 2000.0)
    for ptype_ref in (0x01200043, 0x01200069, 0x0120002A, 0x01200055, 0x0120002C):
        assert mg.set_scalar(ptype_ref, 0x8FF16AC1, f32_word(360.0))    # 360-deg horizontal FOV
        assert mg.set_scalar(ptype_ref, 0x3A2A2E6B, f32_word(360.0))    # 360-deg vertical FOV
        assert mg.set_scalar(ptype_ref, 0x54D841AF, vert_20m)           # v16: +/-20m vertical perception window (was +/-4m..15m)
        assert mg.set_scalar(ptype_ref, 0x8D370628, f32_word(10000.0))  # v16: 100m alert vision
        assert mg.set_scalar(ptype_ref, 0x62E24EBB, f32_word(10000.0))  # v16: 100m max perception range
        assert mg.set_scalar(ptype_ref, 0xF5D96955, f32_word(0.0))      # 0.0s instant sight detection
        assert mg.set_scalar(ptype_ref, 0xAFE23BBA, f32_word(0.0))      # 0.0s instant peripheral detection

    # Repurpose unused AI.SensorSets:WarlordLookout (0x31700004) = _BipedObservers + Default interpreters minus DeadBody
    wk_clean_interps = [
        i for i in mg.get_array(0x3170000C, 0xBE436C61)
        if i not in (0x5E50000D, 0x5E500009)  # exclude KnownDeadBody & DisturbanceDeadBody
    ]
    assert len(wk_clean_interps) == 15
    assert mg.set_scalar(0x31700004, 0x3A4D02B8, 0x31700002)          # parent = AI.SensorSets:_BipedObservers
    assert mg.set_array(0x31700004, 0xBE436C61, wk_clean_interps)
    assert mg.set_scalar(0x40200025, 0x7E402290, 0x31700004)          # AI.SensorSets:WarlordLookout (proactive biped sight, no corpses)
    assert mg.set_scalar(0x40200025, 0xFF4D88B6, 0x0480000E)          # AI.Alertness.Profile:Default (adds TargetDead/LostPlayer/BaseHighAlarm like Orc Captains)
    assert mg.set_scalar(0x27C00002, 0x3811428A, f32_word(0.5))     # AI.Perception.Duration:Nazgul_Generic_Solo RecognizeDuration (7.0s -> 0.5s)
    assert mg.set_scalar(0x27C00002, 0xC2FA8A55, f32_word(0.5))     # SurpriseDuration (3.0s -> 0.5s)
    assert mg.set_scalar(0x40200025, 0xC5614F4E, 0xA0A00010)          # AI.Perception.TargetTypes:Bipeds
    assert mg.set_scalar(0x40200025, 0x0E2A6ADD, 0x1C200003)          # AI.TargetSelectSets:Family_Weaponless (full Default orc aggro minus KnownDeadBody)
    assert mg.set_scalar(0x40200025, 0x666EC69C, 0x5A40000D)  # AI.CombatThreatPicker:Infantry_Orc
    assert mg.set_scalar(0x40200025, 0x8EC536BC, 0x64A0000B)  # Character.Alignments:PlayerFollower
    assert mg.set_scalar(0x40200025, 0xCC2E3F45, 0x64A00024)  # Character.Alignments:WraithInfight
    assert mg.set_scalar(0x40200025, 0xC2F8DFB5, 0x64A00025)  # Character.Alignments:Branded
    assert mg.set_scalar(0x8510007C, 0x588838FB, NONE)        # Character.Models:WitchKing NavMarker override -> None
    assert mg.set_scalar(0x8510007C, 0x01E953C1, 0x04E00004)  # StateEffects:LegendaryTrollFX (stops ghost shader & Broken injection)
    assert mg.set_scalar(0x8510007C, 0x2017AF01, 0x881001A6)  # NavMarkerType:BalrogNav (removes VULNERAVEL banner)
    assert mg.set_scalar(0x8510007C, 0x8731DD42, 0x47700000)  # PossibleActionSettings:Monsters

    # v15: Native Bodyguard/Follower catch-up & FollowPlayer pacing (18m/25m band, on-screen OK, low delay)
    assert mg.set_scalar(0x32500005, 0x29F3ADD2, f32_word(1.5))     # AI.BuddySetup:Bodyguard ReturnToActiveDelay (5.0s -> 1.5s)
    assert mg.set_scalar(0x09900005, 0x1F11CA03, f32_word(1800.0))  # Bodyguard NoPath catch-up: 18 m
    assert mg.set_scalar(0x09900005, 0xAAF40E43, 0)                 # OnScreen=0 (DontCare: allow blink even on camera)
    assert mg.set_scalar(0x09900005, 0x33E6EF23, mg.append_vec2_atom(1.0, 1.5))
    assert mg.set_scalar(0x09900006, 0x1F11CA03, f32_word(2500.0))  # Bodyguard unconditional catch-up: 25 m
    assert mg.set_scalar(0x09900006, 0xAAF40E43, 0)                 # OnScreen=0 (DontCare)
    assert mg.set_scalar(0x09900006, 0x33E6EF23, mg.append_vec2_atom(1.5, 2.0))
    assert mg.set_scalar(0x09900002, 0xAAF40E43, 0)                 # Bodyguard [F] TeleportToTarget: OnScreen=0 (DontCare)
    assert mg.set_scalar(0x09900002, 0x33E6EF23, mg.append_vec2_atom(1.0, 1.5))
    # v16: Match initial Bodyguard summon (0x54D00032) so ambush/confinement siege volumes do not block catch-up teleport
    assert mg.set_scalar(0x54D00069, 0x32E38C42, 0)                 # CombatSummonNPCTeleport(TeleportToCatchUp:Bodyguard) AffectedByAmbushVolumes=False
    # AI.BandMovementData:FollowPlayer (0x1E300001) Run & PlayerMatchSpeed catch-up pacing
    assert mg.set_scalar(0x1C900019, 0xCF0A1095, f32_word(600.0))   # MinimumCatchupDistance 15m -> 6m
    assert mg.set_scalar(0x1C900019, 0x0D6DE82A, mg.append_vec2_atom(1.0, 1.6))
    assert mg.set_scalar(0x1C90001A, 0xCF0A1095, f32_word(1500.0))  # PlayerMatchSpeed MinimumCatchupDistance 50m -> 15m
    assert mg.set_scalar(0x1C90001A, 0x0D6DE82A, mg.append_vec2_atom(1.2, 1.8))

    wk_npc_bundle = 0x1170003D  # Server.NPCBundle:Witchking
    wk_bundle_lists = (
        0x84200065,  # Server.NPCBundleList:World_Common_Load
        0x84200084,  # Server.NPCBundleList:Default_Day
        0x8420007E,  # Server.NPCBundleList:World_SnowMtn_Day
        0x8420004E,  # Server.NPCBundleList:World_MinasIthil_Day
        0x84200053,  # Server.NPCBundleList:World_MinasIthil_Act2
        0x84200075,  # Server.NPCBundleList:World_MtnPass_Act1
        0x84200078,  # Server.NPCBundleList:World_MtnPass_Day
        0x84200002,  # Server.NPCBundleList:World_Island_Day
        0x8420006A,  # Server.NPCBundleList:World_Volcano_Day
        0x84200070,  # Server.NPCBundleList:World_Desert_Day
        0x84200017,  # Server.NPCBundleList:World_BG_Day_Load
        0x84200048,  # Server.NPCBundleList:Eltariel_World_SnowMtn_Day
        0x84200047,  # Server.NPCBundleList:Eltariel_World_MinasIthil_Day
        0x84200046,  # Server.NPCBundleList:Eltariel_World_MtnPass_Day
        0x8420005B,  # Server.NPCBundleList:Eltariel_World_Island_Day
        0x84200039,  # Server.NPCBundleList:Eltariel_World_Volcano_Day
        0x84200006,  # Server.NPCBundleList:Baranor_World_Desert_Day
        0x84200010,  # Server.NPCBundleList:FortAssaultCharBundle
        0x84200072,  # Server.NPCBundleList:FortDefenseCharBundle
        0x84200056,  # Server.NPCBundleList:DLC3_FortSnowMtn
        0x84200069,  # Server.NPCBundleList:DLC3_FortIsland
        0x84200037,  # Server.NPCBundleList:DLC3_FortMtnPass
        0x84200083,  # Server.NPCBundleList:DLC3_FortVolcano
        0x84200003,  # Server.NPCBundleList:PS_Invasion
        0x8420005F,  # Server.NPCBundleList:FactionBase
        0x84200063,  # Server.NPCBundleList:FactionBase_Eltariel
        0x84200041,  # Server.NPCBundleList:FactionBase_Baranor
    )
    for bl_ref in wk_bundle_lists:
        bl_bundles = mg.get_array(bl_ref, 0x7AB8B862)
        if wk_npc_bundle not in bl_bundles:
            bl_bundles.append(wk_npc_bundle)
            assert mg.set_array(bl_ref, 0x7AB8B862, bl_bundles)

    # Expand Bundle.Policy:Character_Story (0x57300009) budgets (900/90/90 -> 2400/240/240)
    # so Nazgul_Base (400/40/40) + Witchking (50/5/5) + Balrog (125/25/25) + story NPCs never stall
    assert mg.set_scalar(0x57300009, 0xC9639CD0, u32_int(2400))
    assert mg.set_scalar(0x57300009, 0xB42F0F39, u32_int(240))
    assert mg.set_scalar(0x57300009, 0xCA06A77C, u32_int(240))

    pb_melee = "Combat.CharacterTypeList:Playbook_All_Melee"
    pb_types = mg.get_array(pb_melee, 0x014BA459)
    if 0x5BF0004E not in pb_types:  # Combat.CharacterType:AI_Nazgul
        pb_types.append(0x5BF0004E)
    assert mg.set_array(pb_melee, 0x014BA459, pb_types)

    # --- B. Raid-Boss Health (50,000), Native Special Items & Clean Nemesis Mortality ---
    inv_setup = "Combat.InventorySetup:AI_Witchking"
    # Remove I_Am_Nazgul_WitchKing (deadlocks VS_Biped_Default vs Orcs) and PullPlayer_Curse
    inv_items = [it for it in mg.get_array(inv_setup, 0x4877A6C8) if it not in (0x6E401043, 0x6E401512)]
    for extra_item in (
        0x6E4013FD,  # Inventory.Item:Nazgul_WitchKing_Rage_Ranged_AOE (wk_rageaoe_stage1.fxp)
        0x6E40021D,  # Inventory.Item:Nazgul_Ranged_Curse_Generic
        0x6E400E10,  # Inventory.Item:Nazgul_Ranged_Curse_CantPath
        0x6E400AB9,  # Inventory.Item:Unbreakable (prevents trainer Broken/Domination loop on boss)
        0x6E40097F,  # Inventory.Item:EventItem_I_Am_Enraged (Witch-king always Enraged)
        0x6E400AD5,  # Inventory.Item:Item_Quirk_RunsFast (faster run locomotion in blackcaptain.bvr)
        0x6E4003D7,  # Inventory.Item:Buddy_Command_SetRunSpeed (DesireSprint + BuddyCommand_AttackRun)
    ):
        if extra_item not in inv_items:
            inv_items.append(extra_item)
    assert mg.set_array(inv_setup, 0x4877A6C8, inv_items)

    assert mg.set_scalar(0x326001CB, 0xBDD44FBB, f32_word(50000.0))  # BaseHealth_AI_WitchKing (WK-exclusive) -> 50,000 HP
    vf_arr = mg.get_array(inv_setup, 0x88679579)
    assert 0x326001CB in vf_arr
    assert mg.set_array(inv_setup, 0x88679579, vf_arr)
    if mg.has_field(inv_setup, 0x84385676):
        hidden_items = [x for x in mg.get_array(inv_setup, 0x84385676) if x != 0x6E4008B0]
        assert mg.set_array(inv_setup, 0x84385676, hidden_items)
    assert mg.set_array(inv_setup, 0x1BD8EBAB, [0x6E4009AF])        # v15: Grunt_PlayerFollowerItems -> Inventory.Item:FactionPlayerFollower
    assert mg.set_array(inv_setup, 0x9223DAD4, [0x6E4009AF])        # v15: Named_PlayerFollowerItems -> Inventory.Item:FactionPlayerFollower

    stats_rec = "Combat.Stats:Nazgul_WitchKing"
    stat_structs = [x for x in mg.get_array(stats_rec, 0x446E1134) if x not in (0x3F9002D9, 0x3F9002DA)]
    assert stat_structs == [0x3F9002DB, 0x3F9002DC], f"Unexpected WK stats: {[hex(x) for x in stat_structs]}"
    assert mg.set_array(stats_rec, 0x446E1134, stat_structs)

    # --- C. Combat Circle Zero Idle Pauses ---
    ccp = "Combat.CombatCircleParticipant:Nazgul_WitchKing"
    assert mg.set_scalar(ccp, 0x8B30F0E4, f32_word(0.0))    # AttackerCancelDelay
    assert mg.set_scalar(ccp, 0xB7B729D0, f32_word(0.0))
    assert mg.set_scalar(ccp, 0x766B1FB2, f32_word(0.0))
    # v31: Surgical Aggro & Hold-Capture-Point pass on Witch-king (CCP pauses only; keep 100m radius for 9-100m Teleport_Far!)
    assert mg.set_scalar(ccp, 0xB006EE2C, f32_word(0.02))
    assert mg.set_scalar(ccp, 0x734A3EC2, f32_word(0.05))
    assert mg.set_scalar(ccp, 0x7A2C4361, f32_word(100.0))
    assert mg.set_scalar(ccp, 0x62EDA95B, f32_word(10000.0))        # v16: 100m CombatCircle engagement radius
    assert mg.set_scalar(0x4C100086, 0x412C9260, 0x42F00004)        # v16: WK-exclusive outer ring -> CircleRing:2050to10000 ([2050, 10000])
    assert mg.set_scalar(0x3F70001A, 0x5CFA4351, f32_word(0.0))
    assert mg.set_scalar(ccp, 0x31E9983E, 0)                        # v15: RequireLOSToAttack=False (unlock long-range siege/obstacle blink)
    assert mg.set_scalar(0x22900036, 0x89E7AB9D, 0)                 # v15: CircleRingSettings:Nazgul_Far RequireClearPath=False
    assert mg.set_scalar(0x22900015, 0x89E7AB9D, 0)                 # v15: CircleRingSettings:WitchKing_Nazgul_Mid RequireClearPath=False
    assert mg.set_scalar(0x0F500007, 0x19CDA181, 0)                 # v15: Combat.TeleportOffset:AI_Nazgul_Teleport_Close PerformLOSTest=False

    # --- D. Unlock Rage Combo -> Teleport -> Spectral AOE Chain & Pulls + Ranged ---
    for pred_ref in (0x9890044B, 0x98900357, 0x98900035, 0x989001A1, 0x98900364, 0x989005C2):
        if mg.has_field(pred_ref, 0xA582699F):
            assert mg.set_scalar(pred_ref, 0xA582699F, NONE)  # IncludedItem -> None
        if mg.has_field(pred_ref, 0x9AC05FAD):
            assert mg.set_scalar(pred_ref, 0x9AC05FAD, NONE)  # ExcludedItem -> None
        if mg.has_field(pred_ref, 0x85564F4E):
            assert mg.set_scalar(pred_ref, 0x85564F4E, NONE)  # Required Buff -> None

    for auto_node in (
        0x142000D2,  # AI_WitchKing_RageAttacks_Auto
        0x1420007F,  # AI_WitchKing_RageAttacks_Auto2
        0x142004FC,  # AI_WitchKing_Rage_TeleportAway_Phase2_Auto
        0x14200009,  # AI_WitchKing_RageAttacksAOE_Auto
        0x142004D0,  # AI_WitchKing_RageAttacksAOE_Auto2
        0x142004D1,  # AI_WitchKing_RageAttacksAOE_Auto3
        0x1420017A,  # AI_WitchKing_Rage_Taunt_Phase2_Auto
        0x14200030,  # AI_WitchKing_Rage_IdleBefore_Bprompt
        0x1420036C,  # AI_WitchKing_Rage_Bprompt_Phase2_Auto
        0x14200257,  # AI_WitchKing_Rage_Bprompt_Phase1_Auto
        0x1420021F,  # AI_WitchKing_RageAttacks_FromPull_Auto
    ):
        assert mg.set_scalar(auto_node, 0xA582699F, NONE)
        if mg.has_field(auto_node, 0x9AC05FAD):
            assert mg.set_scalar(auto_node, 0x9AC05FAD, NONE)

    # Clear blind 7-step story-boss auto-chain on AI_WitchKing_RageAttacks so combos stop immediately on target death
    assert mg.set_array(0x1420003C, 0x85069A49, [])

    # Chain Auto2 -> TeleportAway_Phase2_Auto directly (skip IdleBefore_Bprompt)
    next_auto2 = [n for n in mg.get_array(0x1420007F, 0x85069A49) if n != 0x14200030]
    assert next_auto2 == [0x142004FC]
    assert mg.set_array(0x1420007F, 0x85069A49, next_auto2)

    # Chain AOE_Auto3 -> Rage_Bprompt_Phase2_Auto directly (skip Taunt_Phase2_Auto)
    assert mg.set_scalar(0x142004D1, 0x85069A49, 0x1420036C)

    # Replace AI_WitchKing_Melee_Attacks weak swings with directional strong/special attacks only (0-1000 cm; exclude *Auto* dist=[] so 9-60m Teleport_Far triggers!)
    bp_special_refs = [
        ref for ref, nm in sorted(mg.find_records("AI_WitchK_Melee_Heavy_Bp_", "Combat.Attack"), key=lambda x: x[1])
        if "Auto" not in nm
    ]
    rage_special_refs = [
        ref for ref, nm in sorted(mg.find_records("AI_WitchKing_Melee_Rage_Attack_", "Combat.Attack"), key=lambda x: x[1])
        if "Auto" not in nm
    ]
    assert len(bp_special_refs) == 16 and len(rage_special_refs) == 16

    auto_melee_exclude = {0x58F0069C, 0x58F0069D, 0x58F0069E, 0x58F0069F, 0x58F04177, 0x58F04178}
    rage_pool = 0x52C00035  # Combat.AttackPool:AI_WitchKing_RageAttacks
    rage_atks = [
        a for a in mg.get_array(rage_pool, 0xE9B632DB)
        if a not in (0x58F03682, 0x58F00CAA, 0x58F01F2B, 0x58F041A8) and a not in auto_melee_exclude
    ]
    for a in [0x58F039AC, 0x58F03531] + bp_special_refs:
        if a not in rage_atks:
            rage_atks.append(a)
    assert mg.set_array(rage_pool, 0xE9B632DB, rage_atks)

    melee_pool = 0x52C00229  # Combat.AttackPool:AI_WitchKing_Melee_Attacks
    strong_melee_atks = [0x58F039AC, 0x58F03531] + bp_special_refs + rage_special_refs
    assert mg.set_array(melee_pool, 0xE9B632DB, strong_melee_atks)

    # Use signature green cursed AOE blast only in CMD_Attacks (with 5s cooldown applied below)
    cmd_pool = "Combat.AttackPool:AI_WitchKing_CMD_Attacks"
    assert mg.set_array(cmd_pool, 0xE9B632DB, [0x58F03531])

    # Keep only strong special counters in AI_WitchKing_Recoil_Attacks (remove weak ShoulderRam/StunPunch)
    assert mg.set_array(0x52C000F1, 0xE9B632DB, [0x58F032E0, 0x58F017F0, 0x58F022E7])

    # --- E & F. Damage Formula Setup, Alignment Cleanup, Predicates, Cooldowns, Speed, Knockback ---
    dmg_atom_boss = mg.append_vec2_atom(15000.0, 17000.0)
    assert mg.set_scalar(0x6AC00117, 0xE53CF640, dmg_atom_boss)  # TEMP_DMG_FORM_149Dmg_FLAT_ (WK-exclusive) -> [15000, 17000]
    tele_dist_100m = mg.append_vec2_atom(900.0, 10000.0)
    assert mg.set_scalar(0xA6600142, 0xC90B117D, tele_dist_100m)  # v16: AI_Nazgul_WitchKing_Melee_Teleport_Intro -> [9m, 100m]

    anim_speed_135 = mg.append_vec2_atom(1.35, 1.35)
    cd_bp = mg.append_vec2_atom(0.1, 0.2)
    cd_bp_rec = mg.append_vec2_atom(0.1, 0.2)
    assert mg.set_scalar(0x9960015C, 0x31B676AF, cd_bp)      # AI_WitchKing_Bprompt_Attacks
    assert mg.set_scalar(0x99600068, 0x31B676AF, cd_bp_rec)  # AI_WitchKing_Bprompt_Attacks_PostRecover

    # Clear StunThePlayer from AI_WitchKing_Bprompt_Heavy_Attack so Talion is never stunned near slams
    if mg.has_field(0x0C9004F9, 0xA5DE0024):
        assert mg.set_scalar(0x0C9004F9, 0xA5DE0024, NONE)

    # Clear AlignmentOverride on Witch-king AOE containers
    for aoe_ref in (0x133000AB, 0x13300020, 0x13300156, 0x13300200, 0x13300155):
        if mg.has_field(aoe_ref, 0x667502E3):
            assert mg.set_scalar(aoe_ref, 0x667502E3, NONE)

    # v8: Build dedicated open-world enemy CharacterTypeList (0x57100015 SpiritStone_ChallengeMode, unused)
    # from Characters_All_Except_Player (0x57100127) excluding AI_Balrog, AI_Nazgul, and friendly story/Carnan types
    # so Witch-king AOETicks never damage Tar-Goroth (Balrog), cloned Nazgul, or friendly NPCs.
    wk_aoe_exclude_types = {
        0x5BF00063,  # Combat.CharacterType:AI_Balrog
        0x5BF0004E,  # Combat.CharacterType:AI_Nazgul
        0x5BF00057,  # Combat.CharacterType:AI_Carnun_Warg_Friendly
        0x5BF00028,  # Combat.CharacterType:AI_Carnun_Troll_Lgndry_Friendly
        0x5BF00071,  # Combat.CharacterType:AI_Carnun_Troll_Friendly
        0x5BF0005B,  # Combat.CharacterType:AI_Carnun_FellBeast_Friendly
        0x5BF000A4,  # Combat.CharacterType:BladeOfGaladriel
        0x5BF00016,  # Combat.CharacterType:Resistance
        0x5BF00011,  # Combat.CharacterType:GP_Hirgon
        0x5BF0004F,  # Combat.CharacterType:GP_Lithariel
        0x5BF000AE,  # Combat.CharacterType:GP_Torvin
        0x5BF0001F,  # Combat.CharacterType:Family_Weaponless
        0x5BF000B6,  # Combat.CharacterType:Family_Dirhael
    }
    wk_aoe_targets = [
        ct for ct in mg.get_array(0x57100127, 0x014BA459)
        if ct not in wk_aoe_exclude_types
    ]
    assert 0x5BF00063 not in wk_aoe_targets and 0x5BF0004E not in wk_aoe_targets
    assert 0x5BF00048 in wk_aoe_targets and 0x5BF00035 in wk_aoe_targets
    claim_orphan(0x57100015, "witchking")
    assert mg.set_array(0x57100015, 0x014BA459, wk_aoe_targets)

    # Unlock AOETicks to hit hostile NPCs only (never Talion, Balrog, Nazgul, or player followers)
    for tick_ref in (0x7070025F, 0x7070013F, 0x70700137):
        assert mg.set_scalar(tick_ref, 0xDD4EA5F7, 0x57100015)
    # Unlock Stage 1 green sky-beam FX (wk_rageaoe_stage1.fxp) on AI_WitchKing_Rage_AOE_Start_Tick for hostile NPCs
    assert mg.set_array(0x70700129, 0xF15EA6B9, [0x57100015])

    # Collect strictly AI WitchKing / WitchK Combat.Attack records (exclude PC_* / Dominate_Idle)
    wk_attack_rows = mg.find_records("WitchKing", "Combat.Attack") + mg.find_records("WitchK", "Combat.Attack")
    wk_attacks: dict[int, str] = {
        ref: name for ref, name in wk_attack_rows if name.startswith(("AI_WitchK", "AI_WK"))
    }

    heavy_dmg_formula = 0x6AC00117  # [7500, 8500]
    toa_heavy_d2u = 0x9DF0046D      # Heavy_DownToUp

    cat_curse = 0x0C900782
    cat_knockdown = 0x0C9005E2
    cat_impact_force = 0x0C90080E

    pred_player = 0x98C0002A         # P0045_PlayerCharacter
    pred_chars_all = 0x98C0004C      # P0082_CharactersAll
    pred_chars_no_player = 0x98C00058  # P0046_CharactersAllExceptPlayer
    pred_excl_player = 0x0430001C    # CharacterTypeTargetExcluded:P0000_PlayerCharacter
    pred_excl_balrog = 0x0430000D    # CharacterTypeTargetExcluded:P0001_Balrog
    pred_excl_nazgul_atk = 0x0430002B  # CharacterTypeTargetExcluded:P0004_Nazgul
    pred_not_follower_atk = 0x90E0000F  # P0017_IsNotPlayerFollower (protects followers/allies without blocking enemy Caragor/Graug riders)
    pred_target_alive = 0x03F00001   # Combat.Predicate.HealthRangeTarget:IsAlive
    pred_target_normal_stun = 0x38000019  # CombatStateTargetIncluded:NormalOrStunned
    pred_predeath = 0xA6D00089       # P0002_PCInPredeathState
    pred_bh_predeath = 0xA6D00080    # P0003_PCInBHRecoilCounter_PCInPredeathState
    pred_dont_atk = 0xA6D00071       # P0006_DontAttackMeGeneric
    pred_cd_naz_tele = 0x20E000B8    # AI_Nazgul_TeleportAttack_Recent (shared)
    pred_cd_dodge = 0x20E00082       # Infight_DodgeCooldown [2.0, 2.0]s
    pred_cd_wk_bp = 0x20E000C0       # AI_WitchKing_Bprompt_Attacks [0.1, 0.2]s
    pred_cd_warg_5s = 0x20E00016     # AI_Warg_CombatNoAttack [5.0, 5.0]s (applied to WK Rage_Ranged_AOE only)
    cd_warg_5s = 0x99600027          # Combat.Cooldown:AI_Warg_CombatNoAttack [5.0, 5.0]s
    pred_dist_12m = 0x136000F0       # Combat.Predicate.DistanceToTarget:BIP_Bannerman_PlantRange [0, 1200] cm (shared, do NOT mutate 0xA66001A3)
    pred_tele_short = 0x1360013E     # AI_Hammerhand_Melee_Attacks_D1_D2_D3 [0, 710]
    pred_tele_long = 0x136000BC      # AI_Nazgul_WitchKing_Melee_Teleport_Intro [300, 4000]
    cd_wk_bp = 0x9960015C            # Combat.Cooldown:AI_WitchKing_Bprompt_Attacks [0.1, 0.2]s
    wk_teleport_atks = {0x58F039AC, 0x58F032E0, 0x58F0121A, 0x58F006C7, 0x58F01276}

    stats = {
        "attacks_total": len(wk_attacks),
        "preds_updated": 0,
        "anims_135x": 0,
        "dmg_heavy_2800": 0,
        "dmg_rage_1800": 0,
        "align_cleared": 0,
        "weights_updated": 0,
    }

    for atk_ref, name in sorted(wk_attacks.items()):
        is_heavy = name.startswith("AI_WitchK_Melee_Heavy_Attack_")
        is_bp = name.startswith("AI_WitchK_Melee_Heavy_Bp_")
        is_rage = name.startswith("AI_WitchKing_Melee_Rage_Attack_")
        is_aoe_cast = (atk_ref == 0x58F03531)  # AI_WitchKing_Rage_Ranged_AOE
        is_tick = atk_ref in (0x58F035D7, 0x58F03C07, 0x58F02324)
        is_postpull_rec = (atk_ref == 0x58F00513)
        is_realhit = atk_ref in (0x58F00EBC, 0x58F0262B)
        is_recoil = name.startswith("AI_WitchKing_RecAttack")
        is_pull = "PullPlayer" in name

        # 1. Strip AttackTypeIncluded (0x9E8xxxxx), CanPath (0x7F400000), RecoilCounter on recoils, story gates; exclude Player
        orig_preds = mg.get_array(atk_ref, 0xBABC0C3C)
        new_preds: list[int] = []
        for p in orig_preds:
            if (p >> 20) == 0x9E8:  # Combat.Predicate.AttackTypeIncluded:* (blocks NPC-vs-NPC attacks)
                continue
            if p == 0x7F400000:      # CanPathAttackerToTarget:True (blocked by mob crowds)
                continue
            if p == 0x7A800006 and (is_recoil or atk_ref == 0x58F032E0):
                continue
            if p in (
                0xA8500070,  # AI_WitchKing_Phase1_Summon
                0xA8500167,  # AI_Nazgul_I_Am_WitchKing
                0xA8500176,  # AI_Nazgul_I_Am_Hammerhand_Or_WitchKing
                0x13100084,  # AI_Nazgul_I_Am_Hammerhand
                0x13100025,  # AI_WitchKing_Phase1_Summon
                0x1310008B,  # AI_WitchKing_Phase2_Summon
                0x90100014,  # P0016_NazgulIsildurWarform
                0x9010001B,  # P0018_NazgulIsildurWarform_NazgulIsildurWarform
                0x69F00058,  # P0022_AIWitchKingAttackChargeUpAttackRec_AIWitc
                0x8EF00003,  # PC_PoolAttacks_Generic
            ):
                continue
            if p == pred_cd_dodge and atk_ref not in (0x58F039AC, 0x58F032E0):
                continue
            if p in (pred_player, pred_chars_all):
                np = pred_chars_no_player
            elif p in (pred_predeath, pred_bh_predeath):
                np = pred_dont_atk
            elif p in (pred_cd_naz_tele, pred_cd_dodge) and atk_ref in (0x58F039AC, 0x58F032E0):
                np = pred_cd_wk_bp
            elif atk_ref == 0x58F039AC and p == pred_tele_short:
                np = pred_tele_long
            else:
                np = p
            if np not in new_preds:
                new_preds.append(np)
        if not is_tick and not is_realhit:
            if 0x90E00034 in new_preds:
                new_preds.remove(0x90E00034)
            if pred_target_alive not in new_preds:
                new_preds.insert(0, pred_target_alive)
            if pred_target_normal_stun not in new_preds:
                new_preds.append(pred_target_normal_stun)
            if pred_not_follower_atk not in new_preds:
                new_preds.insert(0, pred_not_follower_atk)
            if pred_excl_balrog not in new_preds:
                new_preds.insert(0, pred_excl_balrog)
            if pred_excl_nazgul_atk not in new_preds:
                new_preds.insert(0, pred_excl_nazgul_atk)
            if pred_excl_player not in new_preds:
                new_preds.insert(0, pred_excl_player)
        if is_aoe_cast:
            if pred_chars_no_player not in new_preds:
                new_preds.append(pred_chars_no_player)
            if pred_dist_12m not in new_preds:
                new_preds.append(pred_dist_12m)
            if pred_cd_warg_5s not in new_preds:
                new_preds.append(pred_cd_warg_5s)
        if new_preds != orig_preds:
            assert mg.set_array(atk_ref, 0xBABC0C3C, new_preds)
            stats["preds_updated"] += 1

        # 2. Add Curse + KnockDown + ImpactByForce categories on Heavy, Rage, and AOE attacks

        if is_heavy or is_bp or is_rage or is_aoe_cast or is_tick or is_postpull_rec:
            cats = mg.get_array(atk_ref, 0x9E5ECDBE)
            changed_cats = False
            for c in (cat_curse, cat_knockdown, cat_impact_force):
                if c not in cats:
                    cats.append(c)
                    changed_cats = True
            if changed_cats:
                assert mg.set_array(atk_ref, 0x9E5ECDBE, cats)

        # 3. Speed up CombatAttackAnimationData (0x9417041b -> [1.35, 1.35]) on combat swing/pull/recoil/AOE anims
        if (is_heavy or is_bp or is_rage or is_aoe_cast or is_postpull_rec or is_recoil or is_pull) and mg.has_field(atk_ref, 0xA7FE524E):
            for anim_ref in mg.get_array(atk_ref, 0xA7FE524E):
                if anim_ref != NONE:
                    xrefs = mg.scan_word_xrefs(anim_ref)
                    non_wk = [f"{c}:{n}" for _r, c, n in xrefs if "WitchK" not in n]
                    if non_wk:
                        continue
                    assert mg.set_scalar(anim_ref, 0x9417041B, anim_speed_135)
                    stats["anims_135x"] += 1

        # 4. Update CombatAttackData (damage, alignment, teleport cooldown, unblockable TypeOfAttack)
        if mg.has_field(atk_ref, 0x8A2BA672):
            for ad_ref in mg.get_array(atk_ref, 0x8A2BA672):
                if ad_ref == NONE:
                    continue
                if mg.get_scalar(ad_ref, 0x5921EC7F) == 0x64A00032:  # Aligned_DamageAll
                    assert mg.set_scalar(ad_ref, 0x5921EC7F, NONE)
                    stats["align_cleared"] += 1

                if atk_ref in (0x58F039AC, 0x58F032E0):
                    assert mg.set_array(ad_ref, 0x2083AC7A, [cd_wk_bp])
                elif is_aoe_cast:
                    assert mg.set_array(ad_ref, 0x2083AC7A, [cd_warg_5s])

                if atk_ref in wk_teleport_atks:
                    assert mg.set_scalar(ad_ref, 0x5198C732, NONE)
                    assert mg.set_array(ad_ref, 0x19049F9E, [0x0F500007])  # AI_Nazgul_Teleport_Close (open-world)

                if is_heavy or is_bp or is_rage or is_aoe_cast or is_tick or is_postpull_rec or is_realhit:
                    assert mg.set_scalar(ad_ref, 0x363AEA4F, heavy_dmg_formula)
                    stats["dmg_heavy_2800"] += 1
                    if is_heavy or is_bp or is_tick or is_postpull_rec:
                        assert mg.set_scalar(ad_ref, 0x6B38026F, toa_heavy_d2u)
                        assert mg.set_scalar(ad_ref, 0xFEA2AD29, toa_heavy_d2u)

        # 5. Rebalance CombatAttackPredicate weights (0xfbcfe68d)
        if mg.has_field(atk_ref, 0xF6BB663F):
            new_wt = None
            if atk_ref == 0x58F039AC:       # AI_WitchKing_Teleport_Far
                new_wt = 300
            elif is_bp:                     # All 16 Directional Overhead Mace Ground-Slam AOEs
                new_wt = 180
            elif is_rage:                   # All 16 Directional Rage Combos
                new_wt = 150
            elif atk_ref == 0x58F03531:     # AI_WitchKing_Rage_Ranged_AOE (right-hand green sky-beam)
                new_wt = 250
            if new_wt is not None:
                for p_ref in mg.get_array(atk_ref, 0xF6BB663F):
                    if p_ref != NONE:
                        assert mg.set_scalar(p_ref, 0xFBCFE68D, u32_int(new_wt))
                        stats["weights_updated"] += 1

    # Also exclude Player_Character, Balrog, Nazgul & Followers + require IsAlive on remaining non-WitchK attacks reachable from Combat.Tree:AI_WitchKing
    for extra_atk in (0x58F012F0, 0x58F00513):
        ep = mg.get_array(extra_atk, 0xBABC0C3C)
        changed_ep = False
        if extra_atk == 0x58F012F0:
            if pred_target_alive not in ep:
                ep.insert(0, pred_target_alive)
                changed_ep = True
            if pred_target_normal_stun not in ep:
                ep.append(pred_target_normal_stun)
                changed_ep = True
        for gp in (pred_not_follower_atk, pred_excl_balrog, pred_excl_nazgul_atk, pred_excl_player):
            if gp not in ep:
                ep.insert(0, gp)
                changed_ep = True
        if changed_ep:
            assert mg.set_array(extra_atk, 0xBABC0C3C, ep)

    # --- G. Guardrail #1: Block [E] Domination / Drain / WraithGrab / ShadowBrand on Allied Nazgul ---
    pred_not_follower = 0x90E0000F  # Combat.Predicate:P0017_IsNotPlayerFollower
    pred_no_interrogate = 0x6A80003F  # Combat.Predicate:Script_DoNotInterrogate
    pred_excl_nazgul = 0x0430002B   # Combat.Predicate.CharacterTypeTargetExcluded:P0004_Nazgul
    naz_pc_refs = [
        ref for ref, cat, nm in mg.scan_word_xrefs(0x98C000CD)
        if cat == "Combat.Attack" and nm.startswith(("PC_", "AI_Tal_"))
    ]
    stats["nazgul_follower_shielded"] = 0
    for atk_ref in sorted(set(naz_pc_refs)):
        orig_preds = mg.get_array(atk_ref, 0xBABC0C3C)
        prefix = [pred_not_follower, pred_no_interrogate] if atk_ref == 0x58F00DCD else [pred_not_follower]
        new_preds = list(orig_preds)
        for p in reversed(prefix):
            if p not in new_preds:
                new_preds.insert(0, p)
        if new_preds != orig_preds:
            assert mg.set_array(atk_ref, 0xBABC0C3C, new_preds)
            stats["nazgul_follower_shielded"] += 1

    naz_lists = {r for r, _, _ in mg.scan_word_xrefs(0x5BF0004E)}
    biped_naz_preds = {r for lid in naz_lists for r, _, _ in mg.scan_word_xrefs(lid) if (r >> 20) == 0x98C}
    drain_kws = (
        "hog", "drain", "dom", "brand", "interrogat", "wraithgrab",
        "stealthbrand", "stealthdom", "shadowbrand", "shadowdrain",
        "groundbrand", "jumpdown_brand", "consume",
    )
    stats["biped_drain_nazgul_excluded"] = 0
    for atk_ref, name in sorted(mg.find_records("PC_", "Combat.Attack")):
        if not name.startswith("PC_"):
            continue
        lname = name.lower()
        if any(skip in lname for skip in ("wargriding", "graugride", "graugriding")):
            continue
        if not any(kw in lname for kw in drain_kws):
            continue
        orig_preds = mg.get_array(atk_ref, 0xBABC0C3C)
        if not orig_preds:
            continue
        if any(tag in lname for tag in ("nazgul", "nazgen", "sauron", "srnwar")):
            if pred_not_follower not in orig_preds:
                assert mg.set_array(atk_ref, 0xBABC0C3C, [pred_not_follower] + orig_preds)
                stats["nazgul_follower_shielded"] += 1
        else:
            if pred_excl_nazgul in orig_preds or pred_not_follower in orig_preds:
                continue
            ct_inc = [p for p in orig_preds if (p >> 20) == 0x98C]
            if not ct_inc or any(p in biped_naz_preds for p in ct_inc):
                assert mg.set_array(atk_ref, 0xBABC0C3C, [pred_excl_nazgul] + orig_preds)
                stats["biped_drain_nazgul_excluded"] += 1

    # Assert zero Aligned_DamageAll left on any WitchKing/WitchK CombatAttackData
    for atk_ref, name in wk_attacks.items():
        if mg.has_field(atk_ref, 0x8A2BA672):
            for ad_ref in mg.get_array(atk_ref, 0x8A2BA672):
                if ad_ref != NONE:
                    aln = mg.get_scalar(ad_ref, 0x5921EC7F)
                    assert aln != 0x64A00032, f"Aligned_DamageAll still present on {name} (0x{ad_ref:08x})"

    return stats


def patch_balrog_boss_stats(mg: MutableGadb) -> dict[str, int]:
    """Upgrade Tar-Goroth (Balrog) HP (75,000) and attack damage (25,000-30,000 including fireball projectiles)."""
    balrog_hp_ref = 0x3260019A  # unused Combat.VariableFloatIndex:BaseHealth_AI_Blackhand
    assert mg.set_scalar(balrog_hp_ref, 0xBDD44FBB, f32_word(75000.0))

    bal_inv = "Combat.InventorySetup:AI_Balrog"
    vf_arr = mg.get_array(bal_inv, 0x88679579)
    vf_arr = [balrog_hp_ref if x == 0x326002C8 else x for x in vf_arr]
    assert balrog_hp_ref in vf_arr
    assert mg.set_array(bal_inv, 0x88679579, vf_arr)

    dmg_balrog = mg.append_vec2_atom(25000.0, 30000.0)
    # DmgForm_Balrog_WhipAttack, DmgForm_AI_Balrog_Melee_VsPC, DmgForm_Balrog_WhipAttack_DoT_MinDamage (ranged fireball projectile)
    for dmg_ref in (0x6AC00143, 0x6AC0008C, 0x6AC0007C):
        assert mg.set_scalar(dmg_ref, 0xE53CF640, dmg_balrog)
        if mg.has_field(dmg_ref, 0xC016C081):
            assert mg.set_array(dmg_ref, 0xC016C081, [])
        if mg.has_field(dmg_ref, 0x6F31F623):
            assert mg.set_array(dmg_ref, 0x6F31F623, [])

    repointed = 0
    low_dmg_forms = {0x6AC0007D, 0x6AC000E2, 0x6AC000F3}
    for atk_ref, atk_name in mg.find_records("AI_Balrog", "Combat.Attack"):
        if not atk_name.startswith("AI_Balrog") or "Sync_Carnun" in atk_name:
            continue
        if mg.has_field(atk_ref, 0x8A2BA672):
            for ad_ref in mg.get_array(atk_ref, 0x8A2BA672):
                if ad_ref != 0xFFFFFFFF and mg.get_scalar(ad_ref, 0x363AEA4F) in low_dmg_forms:
                    assert mg.set_scalar(ad_ref, 0x363AEA4F, 0x6AC00143)
                    repointed += 1

    # v12: Preload Server.NPCBundle:Balrog (0x11700059) in siege/invasion & faction-base bundle lists
    bal_npc_bundle = 0x11700059
    bal_siege_lists = (
        0x84200010,  # FortAssaultCharBundle
        0x84200072,  # FortDefenseCharBundle
        0x84200056,  # DLC3_FortSnowMtn
        0x84200069,  # DLC3_FortIsland
        0x84200037,  # DLC3_FortMtnPass
        0x84200083,  # DLC3_FortVolcano
        0x84200003,  # PS_Invasion
        0x8420005F,  # FactionBase
        0x84200063,  # FactionBase_Eltariel
        0x84200041,  # FactionBase_Baranor
    )
    bal_lists_added = 0
    for bl_ref in bal_siege_lists:
        bl_bundles = mg.get_array(bl_ref, 0x7AB8B862)
        if bal_npc_bundle not in bl_bundles:
            bl_bundles.append(bal_npc_bundle)
            assert mg.set_array(bl_ref, 0x7AB8B862, bl_bundles)
            bal_lists_added += 1

    return {"balrog_hp": 75000, "balrog_dmg": 25000, "balrog_ads_repointed": repointed, "balrog_siege_lists": bal_lists_added}


def patch_isildur(mg: MutableGadb) -> dict[str, int]:
    """Hermetically isolated Isildur (Nazgul) 'Permanent Warform Boss' patch (v18).

    GUARANTEE: NEVER mutates any record owned by Tar-Goroth (Balrog) or The Witch-king of Angmar!
    All repurposed helper records (0x6AC00109, 0x57100005, 0x70E00000, 0x7F200011, 0x1420006F,
    0x52C00029, 0x99600053) have zero Combat.Tree / Balrog / Witch-king xrefs.
    """
    NONE = 0xFFFFFFFF

    # --- 1. Core Identity, Solid Body, Perception & Preload ---
    is_tree = "Combat.Tree:AI_Nazgul_Isildur"
    is_model = 0x8510003A  # Character.Models:Nazgul_Isildur
    is_ct = 0x40200013     # AI.CharacterTypes:Nazgul_Isildur (1 xref: Nazgul_Isildur model only)
    is_inv = "Combat.InventorySetup:AI_Nazgul_Isildur"
    is_stats = "Combat.Stats:Nazgul_Isildur"

    assert mg.set_scalar(is_tree, 0xACDEB7B3, 0x64800025)  # AI.Template:Nazgul_Isildur
    assert mg.set_scalar(is_tree, 0x745C1217, 1)           # CanBecomeFactionMember = True
    assert mg.set_scalar(is_tree, 0xB515B665, 0x2F500000)  # Combat.XPSetup:Orc
    assert mg.set_scalar(is_tree, 0xC65536F9, 0x35200114)  # Assault_Capture_Off_Rate
    assert mg.set_scalar(is_tree, 0xCA514967, 0x35200234)  # Assault_Capture_Def_Rate
    assert mg.set_scalar(is_tree, 0x8A12B740, NONE)        # Remove WraithGhost VisionModeFXSetup (solid visible armor)
    if mg.has_field(is_tree, 0x1DB8A6C2):
        assert mg.set_array(is_tree, 0x1DB8A6C2, [])       # Clear AI_Nazgul_Ambient (match AI_WitchKing: no idle wandering!)

    # Isolated CombatCirclePolicy: repurpose unused BlackHand_CirclePolicy (0x70E00000, 0 Combat.Tree xrefs)
    # and unused CombatCircleParticipant:BlackHand (0x7F200011, 0 xrefs) — NEVER touches WK (0x70E00004) or generic Nazgul (0x70E0000D)!
    assert mg.set_scalar(0x68100000, 0x0DBD2D23, 0x7F200013)  # GenericVsFellBeast
    assert mg.set_scalar(0x68100000, 0xE79046C9, 0x57100021)  # FellBeast
    assert mg.set_scalar(0x68100001, 0x0DBD2D23, 0x7F200011)  # Isildur dedicated participant
    assert mg.set_scalar(0x68100001, 0xE79046C9, 0x57100074)  # Characters_All
    for unused_entry in (0x68100002, 0x68100003):
        assert mg.set_scalar(unused_entry, 0x0DBD2D23, NONE)
        assert mg.set_scalar(unused_entry, 0xE79046C9, NONE)
    assert mg.set_scalar(is_tree, 0x30C0534A, 0x70E00000)
    assert mg.set_scalar(is_tree, 0x82279A03, 0x7F200011)

    # Zero idle pauses & 35m engagement (v31 Balrog/Sisters v30 recipe!) on Isildur's dedicated CombatCircleParticipant (0x7F200011)
    is_ccp = 0x7F200011
    for fhash, val in (
        (0x8B30F0E4, 0.0),
        (0xB7B729D0, 0.0),
        (0x766B1FB2, 0.0),
        (0xB006EE2C, 0.02),
        (0x734A3EC2, 0.05),
        (0x7A2C4361, 100.0),
        (0x62EDA95B, 3500.0),  # v31: 35m capture-point engagement (matches Balrog 30m & Sisters 35m!)
    ):
        if mg.has_field(is_ccp, fhash):
            assert mg.set_scalar(is_ccp, fhash, f32_word(val))
    if mg.has_field(is_ccp, 0x31E9983E):
        assert mg.set_scalar(is_ccp, 0x31E9983E, 0)  # RequireLOSToAttack = False
    # v20: Mirror Witch-king's CombatCircleParticipant (0x7F20002D) engagement flags & ring settings onto Isildur's
    # dedicated 0x7F200011 (READ-ONLY refs to 0x3F70001A and 0x4C100085..90; NEVER mutates 0x3F700005 or WK records!).
    if mg.has_field(is_ccp, 0x9078EB30):
        assert mg.set_scalar(is_ccp, 0x9078EB30, 1)
    if mg.has_field(is_ccp, 0x9B70EADC):
        assert mg.set_scalar(is_ccp, 0x9B70EADC, f32_word(0.0))
    if mg.has_field(is_ccp, 0x473CA77C):
        assert mg.set_scalar(is_ccp, 0x473CA77C, f32_word(75.0))
    if mg.has_field(is_ccp, 0x0B7DEBBB):
        assert mg.set_array(is_ccp, 0x0B7DEBBB, [
            0x4C100087, 0x4C100088, 0x4C100089, 0x4C10008A, 0x4C10008B, 0x4C10008C,
            0x4C10008D, 0x4C10008E, 0x4C10008F, 0x4C100090, 0x4C100085, 0x4C100086,
        ])
    if mg.has_field(is_ccp, 0x25E7011B):
        assert mg.set_array(is_ccp, 0x25E7011B, [0x3F70001A])

    # Solid armor, clean NavMarker, Monster action settings on Character.Models:Nazgul_Isildur
    assert mg.set_scalar(is_model, 0x588838FB, NONE)        # remove BorderMember NavMarker override
    assert mg.set_scalar(is_model, 0x01E953C1, 0x04E00004)  # StateEffects:LegendaryTrollFX (solid armor, no ghost/Broken)
    assert mg.set_scalar(is_model, 0x2017AF01, 0x881001A6)  # NavMarkerType:BalrogNav
    assert mg.set_scalar(is_model, 0x8731DD42, 0x47700000)  # PossibleActionSettings:Monsters

    # Point Isildur-exclusive AI.CharacterTypes (0x40200013) to the already-configured 100m/+/-20m/0s perception/sensor/alertness (READ-ONLY refs!)
    assert mg.set_scalar(is_ct, 0x7F3C2CF5, 0x62D00001)  # AI.Perception:Nazgul_Generic_Solo (read-only ref)
    assert mg.set_scalar(is_ct, 0x7E402290, 0x31700004)  # AI.SensorSets:WarlordLookout (read-only ref, no corpses)
    assert mg.set_scalar(is_ct, 0xFF4D88B6, 0x0480000E)  # AI.Alertness.Profile:Default
    assert mg.set_scalar(is_ct, 0xC5614F4E, 0xA0A00010)  # AI.Perception.TargetTypes:Bipeds
    assert mg.set_scalar(is_ct, 0x0E2A6ADD, 0x1C200003)  # AI.TargetSelectSets:Family_Weaponless
    assert mg.set_scalar(is_ct, 0x666EC69C, 0x5A40000D)  # AI.CombatThreatPicker:Infantry_Orc
    assert mg.set_scalar(is_ct, 0x8EC536BC, 0x64A0000B)  # PlayerFollower
    assert mg.set_scalar(is_ct, 0xCC2E3F45, 0x64A00024)  # WraithInfight
    assert mg.set_scalar(is_ct, 0xC2F8DFB5, 0x64A00025)  # Branded

    if mg.has_field(is_ct, 0x40B5D178):
        assert mg.set_scalar(is_ct, 0x40B5D178, 1)
    for amb_ref, _amb_nm in mg.find_records("Nazgul_Isildur", "AI.SpawnAmbientAIType"):
        if mg.has_field(amb_ref, 0x70BA7779):
            assert mg.set_scalar(amb_ref, 0x70BA7779, 1)

    # Additive preload of Server.NPCBundle:Isildur (0x1170005A, budget 50/5/5) into the 27 NPCBundleLists
    # Combined Character_Story demand = Nazgul_Base(400) + WK(50) + Isildur(50) + Balrog(125) = 625/75/75 << 2400/240/240!
    is_npc_bundle = 0x1170005A
    is_bundle_lists = (
        0x84200065, 0x84200084, 0x8420007E, 0x8420004E, 0x84200053, 0x84200075,
        0x84200078, 0x84200002, 0x8420006A, 0x84200070, 0x84200017, 0x84200048,
        0x84200047, 0x84200046, 0x8420005B, 0x84200039, 0x84200006, 0x84200010,
        0x84200072, 0x84200056, 0x84200069, 0x84200037, 0x84200083, 0x84200003,
        0x8420005F, 0x84200063, 0x84200041,
    )
    lists_added = 0
    for bl_ref in is_bundle_lists:
        bl_bundles = mg.get_array(bl_ref, 0x7AB8B862)
        if is_npc_bundle not in bl_bundles:
            bl_bundles.append(is_npc_bundle)
            assert mg.set_array(bl_ref, 0x7AB8B862, bl_bundles)
            lists_added += 1

    # --- 2. Exclusive Raid-Boss HP, Damage, Inventory & Stats ---
    # Remove I_Am_Nazgul_Isildur (0x6E400942) so no story predicate deadlocks combat vs Orcs
    inv_items = [it for it in mg.get_array(is_inv, 0x4877A6C8) if it != 0x6E400942]
    for extra_item in (
        0x6E40006E,  # Inventory.Item:Nazgul_Isildur_FinalBattle (unlocks SummonFire ranged weapon)
        0x6E401317,  # Inventory.Item:GP_B4_Isildur_WarForm
        0x6E400AB9,  # Inventory.Item:Unbreakable
        0x6E40097F,  # Inventory.Item:EventItem_I_Am_Enraged
        0x6E400AD5,  # Inventory.Item:Item_Quirk_RunsFast
        0x6E4003D7,  # Inventory.Item:Buddy_Command_SetRunSpeed
    ):
        if extra_item not in inv_items:
            inv_items.append(extra_item)
    assert mg.set_array(is_inv, 0x4877A6C8, inv_items)

    if mg.has_field(is_inv, 0x84385676):
        hidden_items = [x for x in mg.get_array(is_inv, 0x84385676) if x != 0x6E4008B0]  # remove DisallowIdentify_IT
        assert mg.set_array(is_inv, 0x84385676, hidden_items)
    assert mg.set_array(is_inv, 0x1BD8EBAB, [0x6E4009AF])  # Grunt_PlayerFollowerItems -> FactionPlayerFollower
    assert mg.set_array(is_inv, 0x9223DAD4, [0x6E4009AF])  # Named_PlayerFollowerItems -> FactionPlayerFollower

    # Exclusive VariableFloats (1 xref each — Isildur only!)
    assert mg.set_scalar(0x32600016, 0xBDD44FBB, f32_word(50000.0))  # BaseHealth_AI_Isildur -> 50,000 HP
    assert mg.set_scalar(0x32600257, 0xBDD44FBB, f32_word(1500.0))   # BaseDmg_AI_Boss_Isildur_M -> 1,500

    # Remove HoldB / ZeroDmg_LowHealth so Isildur stays lethal and mortal like WK
    stat_structs = [x for x in mg.get_array(is_stats, 0x446E1134) if x not in (0x3F900374, 0x3F900375)]
    assert len(stat_structs) == 5, f"Unexpected Isildur stats: {[hex(x) for x in stat_structs]}"
    assert mg.set_array(is_stats, 0x446E1134, stat_structs)

    # Exclusive Isildur FormulaDamage (0x6AC00109 TEMP_DMG_FORM_30HEAL_FLAT, 0 xrefs!) -> [15000, 17000]
    is_dmg_formula = 0x6AC00109
    assert mg.set_scalar(is_dmg_formula, 0xE53CF640, mg.append_vec2_atom(15000.0, 17000.0))

    # v21 (Option A — lean, ZERO cols=0 animations, REAL orphan 0x20E... cooldown predicates!):
    # Uses ONLY 2 orphan (0x20E..., 0x996...) cooldown pairs with 0 external xrefs:
    #   - 0x20E00004 -> 0x99600008 (Teleport_AOE slam: [4.0, 4.0]s)
    #   - 0x20E00006 -> 0x9960000A (RaiseTheDead allied undead: [9.0, 9.0]s)
    #   - Dual_Melee_Far_F (0x58F008C9 -> Hit2/Hit3) has NO cooldown so Isildur ALWAYS slashes between specials!
    is_cd_pred_teleport = 0x20E00004
    is_cd_teleport = 0x99600008
    is_cd_pred_raise = 0x20E00006
    is_cd_raise = 0x9960000A
    assert mg.set_scalar(is_cd_teleport, 0x31B676AF, mg.append_vec2_atom(4.0, 4.0))
    assert mg.set_scalar(is_cd_raise, 0x31B676AF, mg.append_vec2_atom(9.0, 9.0))

    # v48 FIX: Exclusive Isildur AOE target CharacterTypeList (0x5710000F Orc_Infantry_and_Defender_FacA, 0 xrefs!)
    # (0x57100005 collided with patch_suladan's sul_non_orc_ctl which stripped ALL Orcs/Ologs/Trolls/Easterlings!)
    # Cloned from Characters_All_Except_Player (0x57100127) excluding AI_Balrog, AI_Nazgul & friendly story/Carnan types
    is_aoe_exclude_types = {
        0x5BF00063, 0x5BF0004E, 0x5BF00057, 0x5BF00028, 0x5BF00071, 0x5BF0005B,
        0x5BF000A4, 0x5BF00016, 0x5BF00011, 0x5BF0004F, 0x5BF000AE, 0x5BF0001F, 0x5BF000B6,
    }
    is_aoe_targets = [ct for ct in mg.get_array(0x57100127, 0x014BA459) if ct not in is_aoe_exclude_types]
    assert 0x5BF00063 not in is_aoe_targets and 0x5BF0004E not in is_aoe_targets
    assert 0x5BF00048 in is_aoe_targets and 0x5BF00035 in is_aoe_targets
    is_aoe_list = claim_orphan(0x5710000F, "isildur")
    assert mg.set_array(is_aoe_list, 0x014BA459, is_aoe_targets)

    # --- 3. Permanent Warform (at 100% HP!) & Clean Open-World Teleport Offset ---
    # Keep flaming weapon + enraged FX + Shadowstrike immunity; clear CirclePlayBook lock to Talion!
    warform_buff = 0xA8E00458  # Combat.Buff:Nazgul_Isildur_Warform
    if mg.has_field(warform_buff, 0x92FF09F0):
        assert mg.set_scalar(warform_buff, 0x92FF09F0, NONE)  # CirclePlayBook:Isildur_RMT_Blade4 -> None
    if mg.has_field(warform_buff, 0x115FA87C):
        assert mg.set_scalar(warform_buff, 0x115FA87C, NONE)  # CirclePlayRoleList -> None

    # Clear BubbleShield_HitBoG AOE from EnterPhase2_65Pct (0x93201287) so entering Warform never harms allies
    if mg.has_field(0x93201287, 0x000D18EF):
        assert mg.set_scalar(0x93201287, 0x000D18EF, NONE)
    # Unlock Isildur-exclusive teleport offset LOS check (0x0F500008 AI_Isildur_MultiTeleport_Far)
    if mg.has_field(0x0F500008, 0x19CDA181):
        assert mg.set_scalar(0x0F500008, 0x19CDA181, 0)

    # --- 4. v21 Option A Arsenal: ONLY 4 Real Working Attacks (cols >= 1, 0 Warform lock, real 0x20E cooldown preds!) ---
    # Drops 0x58F0319A (Taunt_BL4, cols=0!), 0x58F00428 (DashOver, cols=0!), 0x58F01F17 (aoe=[]), GetThere_01..04 & Far_F_01!
    # Also means ZERO overlap with AI_WitchKing's AI_Nazgul_Recoils (0x52C005F2) and ZERO overlap with Balrog!
    sword_atks = [
        0x58F008C9,  # AI_Isildur_Melee_Light_Attack_Far_Multi_F (0-12m, cols=1, 0s CD, wt=150, chains Hit2/Hit3!)
    ]
    combo_followups = [0x58F02C1A, 0x58F02C1B]  # AI_Isildur_Melee_Far_Hit2 / Hit3 (exclusive, cols=1!)
    teleport_aoe_atks = [
        0x58F03832,  # Isildur_RMT_RaiseTheDead_AOE_Teleport_FinBtl (9-100m, cols=2, AOE 0x13300137, tp, 4.0s CD, wt=260)
        0x58F03CC2,  # Isildur_RMT_Blade (0-12m, cols=2, AOE 0x13300250, in-place slam, 4.0s CD, wt=260)
    ]
    raise_atks = [
        0x58F02008,  # Isildur_RMT_RaiseTheDead_AOE (0-12m, cols=2, AOE 0x133000DF, 9.0s CD, wt=280 -> chains 0x58F039B6!)
    ]
    raise_followups = [0x58F039B6]  # Isildur_RMT_RaiseTheDead_AOE_Multi (cols=2, AOE 0x13300256, NO CD so chain finishes!)
    special_atks = sword_atks + teleport_aoe_atks + raise_atks
    tick_atks = {0x58F037ED, 0x58F00B9B, 0x58F035B7, 0x58F04020}
    weight_map = {
        0x58F008C9: 150,
        0x58F03832: 260,
        0x58F03CC2: 260,
        0x58F02008: 280,
    }
    cd_map = {
        0x58F03832: is_cd_teleport,
        0x58F03CC2: is_cd_teleport,
        0x58F02008: is_cd_raise,
    }
    cd_pred_map = {
        0x58F03832: is_cd_pred_teleport,
        0x58F03CC2: is_cd_pred_teleport,
        0x58F02008: is_cd_pred_raise,
    }
    # Gapless DistanceToTarget predicates (read-only refs): 0-12m covers close/mid, 9-100m covers teleport-slam!
    d_0_12 = 0x136000F0    # 0..1200 (0m-12m)
    d_9_100 = 0x136000BC   # 900..10000 (9m-100m)
    dist_map = {
        0x58F008C9: d_0_12,
        0x58F03CC2: d_0_12,
        0x58F02008: d_0_12,
        0x58F03832: d_9_100,
    }

    # Exclusive Enraged trigger node (0x14200192 -> 0x52C0018F): fire EnterPhase2_65Pct IMMEDIATELY at 100% HP!
    assert mg.set_array(0x52C0018F, 0xE9B632DB, [0x58F01475])
    assert mg.set_scalar(0x14200192, 0x9863B9D7, 1)
    assert mg.set_scalar(0x14200192, 0x190951BF, 0)

    # Exclusive RapidMultiTeleport node (0x1420014D -> 0x52C0013A): Option A (4 real moves!)
    assert mg.set_array(0x52C0013A, 0xE9B632DB, [0x58F03832, 0x58F03CC2, 0x58F02008, 0x58F008C9])
    assert mg.set_scalar(0x1420014D, 0x9863B9D7, 1)
    assert mg.set_scalar(0x1420014D, 0x190951BF, 0)

    # Exclusive RecoilOnStop node (0x14200410 -> 0x52C0013C): Option A (4 real moves!)
    assert mg.set_array(0x52C0013C, 0xE9B632DB, [0x58F03CC2, 0x58F02008, 0x58F03832, 0x58F008C9])
    assert mg.set_scalar(0x14200410, 0x9863B9D7, 1)
    assert mg.set_scalar(0x14200410, 0x190951BF, 0)

    # Repurpose unused node 0x1420006F + unused pool 0x52C00029 as Isildur's main combat offense node
    # CRITICAL FIX: 0x2306F985 = False and 0x1E45337E = [] (matches all 1,321 real combat nodes including WK!)
    is_special_node = 0x1420006F
    is_special_pool = 0x52C00029
    assert mg.set_array(is_special_pool, 0xE9B632DB, [0x58F02008, 0x58F03832, 0x58F03CC2, 0x58F008C9])
    assert mg.set_scalar(is_special_node, 0xE6A2E99F, is_special_pool)
    assert mg.set_scalar(is_special_node, 0x9863B9D7, 1)
    assert mg.set_scalar(is_special_node, 0x190951BF, 0)
    if mg.has_field(is_special_node, 0x2306F985):
        assert mg.set_scalar(is_special_node, 0x2306F985, 0)
    if mg.has_field(is_special_node, 0x1E45337E):
        assert mg.set_array(is_special_node, 0x1E45337E, [])
    if mg.has_field(is_special_node, 0x85069A49):
        assert mg.set_array(is_special_node, 0x85069A49, [])

    # v31: Balrog/Sisters-v30 Aggro Pass — drop tok=True nodes (0x1420004D CantPathOnly & 0x14200590 Ranged_NonBIP w/ Taunt),
    # add read-only 0x14200222 (AI_Nazgul_Melee_CantAttack_Far_GetThere, tok=False -> blinks TO distant enemies!).
    is_atk_nodes = [
        0x142001D3,       # AI_Nazgul_OutOfBounds_Teleport (tok=False, read-only)
        0x14200192,       # AI_Isildur_State_Enraged (tok=False, instant Warform at 100% HP)
        is_special_node,  # Isildur dedicated special/melee offense pool (tok=False, 4 approved moves untouched!)
        0x1420014D,       # AI_Isildur_RapidMultiTeleport (tok=False, 4 approved moves untouched!)
        0x14200222,       # AI_Nazgul_Melee_CantAttack_Far_GetThere (tok=False, blinks TO distant enemies!)
    ]
    assert mg.set_array(is_tree, 0xC016C081, is_atk_nodes)

    # Strip story gates/predicates on EnterPhase2_65Pct (0x58F01475) + add Warform exclusion so it fires ONCE at 100% HP!
    p_excl_player = 0x0430001C
    p_excl_balrog = 0x0430000D
    p_excl_nazgul = 0x0430002B
    p_not_follower = 0x90E0000F
    p_is_alive = 0x03F00001
    p_normal_stun = 0x38000019
    p_chars_no_player = 0x98C00058
    p_excl_warform_self = 0x90100014  # BuffAttackerExcluded:P0016_NazgulIsildurWarform
    assert mg.set_array(0x58F01475, 0xBABC0C3C, [p_excl_warform_self])

    cat_curse = 0x0C900782
    cat_knockdown = 0x0C9005E2
    cat_impact_force = 0x0C90080E
    strip_preds = {
        0x7F400000,  # CanPathAttackerToTarget:True
        0x90100014,  # P0016_NazgulIsildurWarform (BuffAttackerExcluded!)
        0x9010001B,  # P0018_NazgulIsildurWarform_NazgulIsildurWarform (BuffAttackerExcluded!)
        0xA6D00089,  # P0002_PCInPredeathState
        0xA6D00080,  # P0003_PCInBHRecoilCounter_PCInPredeathState
        0xA6D0004C,  # P0005_DontAttackMeGeneric_PCInPredeathState
        0x84B00014,  # Back_Normal (allows DashOver_HeavyAttack head-on!)
        0xA0B00006,  # Not_OnTheGround (allows DashOver_HeavyAttack on grounded foes!)
        0x0E700006,  # ShortToLong (allows Far_F_01 at any melee range!)
    }
    strip_pred_names = {
        "AI_Nazgul_I_Am_Isildur",
        "AI_Isildur_FinalBattle",
        "Sauron_65Pct",
        "Sauron_35Pct",
        "AI_ArPharazon_Phase2_65PctHealth",
        "AI_ArPharazon_Phase2_35PctHealth",
        "P0007_AIIsildurPostDashOver",
    }
    # Resolve exact refs of strip_pred_names from DB (avoid missing any hash)
    for ref, _cat, nm in mg.fg.conn.execute(
        "SELECT r.ref, c.name, r.name FROM records r JOIN categories c ON r.ci=c.ci WHERE c.name LIKE 'Combat.Predicate%'"
    ).fetchall():
        if nm in strip_pred_names:
            strip_preds.add(ref)

    preds_updated = 0
    ads_updated = 0
    for atk_ref in special_atks + combo_followups + raise_followups + sorted(tick_atks):
        is_tick = atk_ref in tick_atks
        is_followup = (atk_ref in combo_followups or atk_ref in raise_followups)
        if not is_tick and not is_followup:
            orig_p = mg.get_array(atk_ref, 0xBABC0C3C)
            new_p = []
            for p in orig_p:
                if (p >> 20) == 0x9E8 or p in strip_preds:
                    continue
                if p in (0x98C0002A, 0x98C0004C):  # PlayerCharacter / CharactersAll -> CharactersAllExceptPlayer
                    p = p_chars_no_player
                if p not in new_p:
                    new_p.append(p)
            for gp in (p_normal_stun, p_chars_no_player):
                if gp not in new_p:
                    new_p.append(gp)
            for gp in (p_is_alive, p_not_follower, p_excl_balrog, p_excl_nazgul, p_excl_player):
                if gp not in new_p:
                    new_p.insert(0, gp)
            if atk_ref in cd_pred_map and cd_pred_map[atk_ref] not in new_p:
                new_p.append(cd_pred_map[atk_ref])
            if atk_ref in dist_map and dist_map[atk_ref] not in new_p:
                new_p.append(dist_map[atk_ref])
            if new_p != orig_p:
                assert mg.set_array(atk_ref, 0xBABC0C3C, new_p)
                preds_updated += 1

            # Add Curse + KnockDown + ImpactByForce categories
            if mg.has_field(atk_ref, 0x9E5ECDBE):
                cats = mg.get_array(atk_ref, 0x9E5ECDBE)
                chg = False
                for c in (cat_curse, cat_knockdown, cat_impact_force):
                    if c not in cats:
                        cats.append(c)
                        chg = True
                if chg:
                    assert mg.set_array(atk_ref, 0x9E5ECDBE, cats)

            # Balanced Option A weights: specials prioritized when off cooldown (260/280), sword fallback (150)
            if mg.has_field(atk_ref, 0xF6BB663F):
                wt = weight_map[atk_ref]
                for p_ref in mg.get_array(atk_ref, 0xF6BB663F):
                    if p_ref != NONE:
                        assert mg.set_scalar(p_ref, 0xFBCFE68D, u32_int(wt))

        # Patch AttackData: clear Aligned_DamageAll, assign real CD (or [] for sword/followups!), assign 15k-17k DmgForm
        if mg.has_field(atk_ref, 0x8A2BA672):
            for ad_ref in mg.get_array(atk_ref, 0x8A2BA672):
                if ad_ref == NONE:
                    continue
                if mg.has_field(ad_ref, 0x5921EC7F) and mg.get_scalar(ad_ref, 0x5921EC7F) == 0x64A00032:
                    assert mg.set_scalar(ad_ref, 0x5921EC7F, NONE)
                if mg.has_field(ad_ref, 0x2083AC7A):
                    if atk_ref in cd_map:
                        assert mg.set_array(ad_ref, 0x2083AC7A, [cd_map[atk_ref]])
                    elif atk_ref in sword_atks or is_followup:
                        assert mg.set_array(ad_ref, 0x2083AC7A, [])
                if mg.has_field(ad_ref, 0x363AEA4F) or atk_ref in (0x58F037ED, 0x58F04020, 0x58F035B7, 0x58F008C9) or is_followup:
                    cur_df = mg.get_scalar(ad_ref, 0x363AEA4F) if mg.has_field(ad_ref, 0x363AEA4F) else NONE
                    if cur_df != 0x6AC00021 or atk_ref in (0x58F03CC2, 0x58F02C1A):
                        assert mg.set_scalar(ad_ref, 0x363AEA4F, is_dmg_formula)
                ads_updated += 1

    # --- 5. Isolated AOE Friendly-Fire Cleanup + Allied RaiseDead Grunts (0x3630000A) ---
    # 0x133000DF RaiseTheDead_AOE: strip HitPC & HitBoG ticks, clear Aligned_DamageAll
    assert mg.set_scalar(0x133000DF, 0x667502E3, NONE)
    assert mg.set_array(0x133000DF, 0x9DB2AEF5, [0x70700213])
    assert mg.set_scalar(0x70700213, 0xDD4EA5F7, is_aoe_list)
    assert mg.set_array(0x70700213, 0xF15EA6B9, [0x57100050, 0x57100172])  # Player_Character, BladeOfGaladriel

    # 0x13300256 RaiseTheDead_AOE_2: clear Aligned_DamageAll, cap radius 100m -> 25m, isolate targets
    # v49 BUG 3 FIX: 2-phase RaiseTheDead! Step 1 (0x70700213) kills & drops living Orcs first.
    # Step 2 (0x13300256 -> 0x70700119) waits 1.4s for corpses to hit the floor, runs 1 clean wave,
    # sets 0x09FEF88A=False (matching 42/43 vanilla resurrection ticks -> corpses ONLY!), and clears
    # lethal attack 0x4B301C78 so standing living Orcs are NEVER killed & raised on the same frame!
    assert mg.set_scalar(0x13300256, 0x667502E3, NONE)
    assert mg.set_scalar(0x13300256, 0x1CF2DAB5, u32_int(1))
    assert mg.set_scalar(0x13300256, 0xE6C32606, f32_word(1.4))
    assert mg.set_scalar(0x70700119, 0x4FC25CAA, f32_word(2500.0))  # 25m safe FPS radius (was 100m)
    assert mg.set_scalar(0x70700119, 0x09FEF88A, 0)                # False: corpses only (42/43 vanilla!)
    assert mg.set_scalar(0x70700119, 0x4B301C78, NONE)             # No lethal hit inside Raise tick!
    assert mg.set_scalar(0x70700119, 0xE0F6BDF4, 1)                # Keep True (matches AI_Tal_NecroAoE_RaiseOrcs)
    assert mg.set_array(0x70700119, 0xDD4EA5F7, [is_aoe_list])
    assert mg.set_array(0x70700119, 0xF15EA6B9, [0x57100050, 0x57100172])

    # Match BIP_Necro_RaiseDead_AOE_Follower (0x36300003): 0xB5E3AED9=1, 0xFC48A95D=1 so raised grunts are ALLIES (never attack Talion!)
    res_rec = 0x3630000A  # Combat.ResurrectionData:Isildur_RaiseDead_Grunts
    assert mg.set_scalar(res_rec, 0xB5E3AED9, 1)
    assert mg.set_scalar(res_rec, 0xFC48A95D, 1)

    # 0x13300111 SummonFire_AOE: isolate targets
    assert mg.set_scalar(0x13300111, 0x667502E3, NONE)
    assert mg.set_scalar(0x707002CB, 0xDD4EA5F7, is_aoe_list)
    assert mg.set_array(0x707002CB, 0xF15EA6B9, [0x57100050, 0x57100172])

    # 0x13300137 RMT_AOE & 0x13300250 RMT_AOE_TriggerBoG: clear Aligned_DamageAll, strip HitPC/HitBoG ticks, isolate targets
    assert mg.set_scalar(0x13300137, 0x667502E3, NONE)
    assert mg.set_array(0x13300137, 0x9DB2AEF5, [0x7070025D])
    assert mg.set_scalar(0x13300250, 0x667502E3, NONE)
    assert mg.set_array(0x13300250, 0x9DB2AEF5, [0x7070025D])
    assert mg.set_scalar(0x7070025D, 0xDD4EA5F7, is_aoe_list)
    assert mg.set_array(0x7070025D, 0xF15EA6B9, [0x57100050, 0x57100172])

    # Assert zero Aligned_DamageAll left on Isildur AOEs & promoted ticks
    for aoe_ref in (0x133000DF, 0x13300256, 0x13300111, 0x13300137, 0x13300250):
        if mg.has_field(aoe_ref, 0x667502E3):
            assert mg.get_scalar(aoe_ref, 0x667502E3) != 0x64A00032
    for atk_ref in (0x58F037ED, 0x58F00B9B, 0x58F035B7, 0x58F04020):
        for ad_ref in mg.get_array(atk_ref, 0x8A2BA672):
            if ad_ref != NONE and mg.has_field(ad_ref, 0x5921EC7F):
                assert mg.get_scalar(ad_ref, 0x5921EC7F) != 0x64A00032

    return {
        "isildur_hp": 50000,
        "isildur_dmg": 15000,
        "isildur_lists_added": lists_added,
        "isildur_preds_updated": preds_updated,
        "isildur_ads_updated": ads_updated,
    }


def patch_sisters(mg: MutableGadb) -> dict[str, int]:
    """Hermetically isolated Nazgul Sisters ('2-in-1 Twin Bosses' — native Monolith Mount + Role) patch (v25).

    GUARANTEE: NEVER mutates any record owned by Tar-Goroth (Balrog), The Witch-king, Isildur, or world siege attacks!
    All helper records repurposed here have 0 external xrefs (verified offline); 0x996000AC/0x20E00065 are
    exclusive to Nazgul Sisters.
    v25 (Option B complete):
      - Fixes Hover_Into node 0x142003B0 (0x9E810EAA: 0 -> 5 root active node!), opens range to [0, 30m],
        wt=340, CD=6.0s, bumps ChargeUp (5-proj cluster 0x22A00000) wt=300 -> 500 for guaranteed volley + Hover_Out!
      - Activates ALL 3 unused native NazSis_/NazChain_ clips verified in naz_combat_sister_dcbl.anix:
          * Close_F (0x58F01301): swaps duplicated ChainAttack_F_01 -> Quick_Retaliation_01 (double AD hit!), CD=2.0s
          * Orphan 0x58F00015: NazSis_Ranged_ChainAttack_F_02 (teleport-chain sweep!), CD=2.2s
          * Orphan 0x58F00035: NazSis_Ranged_Curse_Quick_Ground (Ranged buildup + SHOOT + 8.0m Curse AoE!), CD=5.5s
      - Eliminates ChainAttack_F_01 monopoly via short private cooldowns (Far_F=2.2s, Close_F=2.0s, F_02=2.2s).
      - Adds exclusive 0-xref 8.0m 360-deg Curse Explosion AoE (0x13300003 -> 0x7070008D -> 0x58F00084) with
        14k-17k Boss dmg (0x6AC00010, allyFF=False), NO Aligned_DamageAll, clean orphan CTL 0x57100003 (42 enemy types,
        zero Player/BoG/Nazgul/Balrog!) + explicit ExcludeTypes=[Player, BoG, Nazgul, Balrog].
    """
    NONE = 0xFFFFFFFF

    # --- 1. Core Identity, Solid Body, Perception, Circle & Preload ---
    sis_tree = 0x21F00073   # Combat.Tree:AI_Nazgul_Twin
    sis_m1 = 0x85100034     # Character.Models:Nazgul_Twin_1
    sis_m2 = 0x85100035     # Character.Models:Nazgul_Twin_2
    sis_ct = 0x40200022     # AI.CharacterTypes:Nazgul_Twin
    sis_inv = 0x48D00027    # Combat.InventorySetup:AI_Nazgul_Twin
    sis_stats = 0x92B0000C  # Combat.Stats:Nazgul_Twins
    sis_amb1 = 0x09B000A9   # AI.SpawnAmbientAIType:DLC_Nazgul_Twin_1
    sis_amb2 = 0x09B000AA   # AI.SpawnAmbientAIType:DLC_Nazgul_Twin_2

    assert mg.set_scalar(sis_tree, 0xACDEB7B3, 0x64800021)  # AI.Template:Nazgul_Twin_1
    assert mg.set_scalar(sis_tree, 0x745C1217, 1)           # CanBecomeFactionMember = True
    assert mg.set_scalar(sis_tree, 0xB515B665, 0x2F500000)  # Combat.XPSetup:Orc
    assert mg.set_scalar(sis_tree, 0xC65536F9, 0x35200114)  # Assault_Capture_Off_Rate
    assert mg.set_scalar(sis_tree, 0xCA514967, 0x35200234)  # Assault_Capture_Def_Rate
    assert mg.set_scalar(sis_tree, 0x8A12B740, NONE)        # Remove WraithGhost VisionModeFXSetup
    assert mg.set_scalar(sis_tree, 0xC60FFDC7, NONE)        # Disable BoG Light Meter (never Blinded!)
    if mg.has_field(sis_tree, 0x1DB8A6C2):
        assert mg.set_array(sis_tree, 0x1DB8A6C2, [])       # Clear AI_Nazgul_Ambient (proactive combat)

    # Read-only policy ref (0x70E00000: FellBeast + Characters_All) + orphan participant 0x7F20000F + orphan weights 0x3F70003B
    sis_ccp = claim_orphan(0x7F20000F, "sisters")    # Combat.CombatCircleParticipant:BlackHand_InitialEncounter (0 xrefs)
    sis_rw = claim_orphan(0x3F70003B, "sisters")     # CombatCircleRingWeights orphan (0 xrefs)
    assert mg.set_scalar(sis_rw, 0xA8D8C8C5, f32_word(1.0))       # DistanceWeight
    assert mg.set_scalar(sis_rw, 0x7237C8DA, f32_word(2.0))       # MoraleWeight (match WK/IS 0x3F70001A)
    if mg.has_field(sis_rw, 0xF838C1BB):
        assert mg.set_scalar(sis_rw, 0xF838C1BB, 0x53300006)      # MoraleRange:CombatCircle (match WK/IS)
    for fhash, val in (
        (0x8B30F0E4, 0.0),
        (0xB7B729D0, 0.0),
        (0x766B1FB2, 0.0),
        (0xB006EE2C, 0.02),
        (0x734A3EC2, 0.05),
        (0x7A2C4361, 100.0),
        (0x62EDA95B, 3500.0),                                      # v30: 35m engagement radius (matches Balrog 30m to hold capture points!)
        (0x9B70EADC, 0.0),
        (0x473CA77C, 75.0),
        (0xB091F94C, 50.0),                                       # FarDistance (was 500.0 -> match WK/IS 50.0)
    ):
        if mg.has_field(sis_ccp, fhash):
            assert mg.set_scalar(sis_ccp, fhash, f32_word(val))
    if mg.has_field(sis_ccp, 0x31E9983E):
        assert mg.set_scalar(sis_ccp, 0x31E9983E, 0)  # RequireLOSToAttack = False
    if mg.has_field(sis_ccp, 0x9078EB30):
        assert mg.set_scalar(sis_ccp, 0x9078EB30, 1)
    if mg.has_field(sis_ccp, 0x0B7DEBBB):
        assert mg.set_array(sis_ccp, 0x0B7DEBBB, [
            0x4C100087, 0x4C100088, 0x4C100089, 0x4C10008A, 0x4C10008B, 0x4C10008C,
            0x4C10008D, 0x4C10008E, 0x4C10008F, 0x4C100090, 0x4C100085, 0x4C100086,
        ])
    if mg.has_field(sis_ccp, 0x25E7011B):
        assert mg.set_array(sis_ccp, 0x25E7011B, [sis_rw])
    assert mg.set_scalar(sis_tree, 0x30C0534A, 0x70E00000)
    assert mg.set_scalar(sis_tree, 0x82279A03, sis_ccp)

    # Solid armor, clean ally NavMarker (Followers 0x8810002C, replaces BalrogNav on Twin_2!) & Monster action settings
    for m_ref in (sis_m1, sis_m2):
        assert mg.set_scalar(m_ref, 0x588838FB, NONE)        # remove BorderMember override
        assert mg.set_scalar(m_ref, 0x01E953C1, 0x04E00004)  # StateEffects:LegendaryTrollFX
        assert mg.set_scalar(m_ref, 0x2017AF01, 0x8810002C)  # SelfNavMarker:Followers (Twin_1 keeps [80] shield, Twin_2 clean ally icon!)
        assert mg.set_scalar(m_ref, 0x8731DD42, 0x47700000)  # PossibleActionSettings:Monsters

    # Point Nazgul_Twin CharacterType (0x40200022) to 100m/+/-20m/0s perception/sensor/alertness (read-only refs!)
    assert mg.set_scalar(sis_ct, 0x7F3C2CF5, 0x62D00001)  # AI.Perception:Nazgul_Generic_Solo
    assert mg.set_scalar(sis_ct, 0x7E402290, 0x31700004)  # AI.SensorSets:WarlordLookout
    assert mg.set_scalar(sis_ct, 0xFF4D88B6, 0x0480000E)  # AI.Alertness.Profile:Default
    assert mg.set_scalar(sis_ct, 0xC5614F4E, 0xA0A00010)  # AI.Perception.TargetTypes:Bipeds
    assert mg.set_scalar(sis_ct, 0x0E2A6ADD, 0x1C200003)  # AI.TargetSelectSets:Family_Weaponless
    assert mg.set_scalar(sis_ct, 0x666EC69C, 0x5A40000D)  # AI.CombatThreatPicker:Infantry_Orc
    assert mg.set_scalar(sis_ct, 0x8EC536BC, 0x64A0000B)  # PlayerFollower
    assert mg.set_scalar(sis_ct, 0xCC2E3F45, 0x64A00024)  # WraithInfight
    assert mg.set_scalar(sis_ct, 0xC2F8DFB5, 0x64A00025)  # Branded
    if mg.has_field(sis_ct, 0x40B5D178):
        assert mg.set_scalar(sis_ct, 0x40B5D178, 1)
    for amb_ref in (sis_amb1, sis_amb2):
        if mg.has_field(amb_ref, 0x70BA7779):
            assert mg.set_scalar(amb_ref, 0x70BA7779, 1)

    # Additive preload of Server.NPCBundle:NazgulSisters (0x11700018, budget 470/47/47) into the 27 NPCBundleLists
    # Combined Character_Story demand = 625/75/75 + 470/47/47 = 1095/122/122 << 2400/240/240!
    sis_npc_bundle = 0x11700018
    sis_bundle_lists = (
        0x84200065, 0x84200084, 0x8420007E, 0x8420004E, 0x84200053, 0x84200075,
        0x84200078, 0x84200002, 0x8420006A, 0x84200070, 0x84200017, 0x84200048,
        0x84200047, 0x84200046, 0x8420005B, 0x84200039, 0x84200006, 0x84200010,
        0x84200072, 0x84200056, 0x84200069, 0x84200037, 0x84200083, 0x84200003,
        0x8420005F, 0x84200063, 0x84200041,
    )
    lists_added = 0
    for bl_ref in sis_bundle_lists:
        bl_bundles = mg.get_array(bl_ref, 0x7AB8B862)
        if sis_npc_bundle not in bl_bundles:
            bl_bundles.append(sis_npc_bundle)
            assert mg.set_array(bl_ref, 0x7AB8B862, bl_bundles)
            lists_added += 1

    # --- 2. Raid-Boss HP, Damage, Clean Inventory & Stats (BOTH Twin_1 & Twin_2) ---
    # Keep Kusarigama (0x6E400F68) & its I_Am_Nazgul_Twin passive; purge I_Am_Nazgul_Generic (0x6E400288) & DisallowIdentify_IT
    inv_items = [it for it in mg.get_array(sis_inv, 0x4877A6C8) if it != 0x6E400288]
    for extra_item in (
        0x6E400723,  # Inventory.Item:Nazgul_Ranged_Curse_Generic_Far (used by Hover projectiles)
        0x6E400031,  # Inventory.Item:DLC3_Nazgul_Twins_Ranged_Cluster (5-projectile volley cluster)
        0x6E400AB9,  # Inventory.Item:Unbreakable
        0x6E40097F,  # Inventory.Item:EventItem_I_Am_Enraged
        0x6E400AD5,  # Inventory.Item:Item_Quirk_RunsFast
        0x6E4003D7,  # Inventory.Item:Buddy_Command_SetRunSpeed
    ):
        if extra_item not in inv_items:
            inv_items.append(extra_item)
    assert mg.set_array(sis_inv, 0x4877A6C8, inv_items)
    if mg.has_field(sis_inv, 0x84385676):
        hidden_items = [x for x in mg.get_array(sis_inv, 0x84385676) if x != 0x6E4008B0]
        assert mg.set_array(sis_inv, 0x84385676, hidden_items)
    assert mg.set_array(sis_inv, 0x1BD8EBAB, [0x6E4009AF])  # Grunt_PlayerFollowerItems -> FactionPlayerFollower
    assert mg.set_array(sis_inv, 0x9223DAD4, [0x6E4009AF])  # Named_PlayerFollowerItems -> FactionPlayerFollower

    # Exclusive BaseHealth_AI_NazgulTwin_DLC3 (1 xref: AI_Nazgul_Twin only) -> 38,000 HP each (76,000 per slot!)
    assert mg.set_scalar(0x3260007D, 0xBDD44FBB, f32_word(38000.0))

    # Keep only clean stats (drop NoDamageWhenImmunePhysical, TakeDamage_HoldB, ZeroDmg_LowHealth, ExtraDamageEverything)
    stat_structs = [
        x for x in mg.get_array(sis_stats, 0x446E1134)
        if x not in (0x3F9001E6, 0x3F9001E7, 0x3F9001E8, 0x3F9001EA)
    ]
    assert len(stat_structs) == 3, f"Unexpected Sisters stats: {[hex(x) for x in stat_structs]}"
    assert mg.set_array(sis_stats, 0x446E1134, stat_structs)

    # True 0-xref orphan FormulaDamage (0x6AC00010 DmgForm_AI_CaragorBiteDeadly) -> [14000, 17000], no ally FF!
    # Leaves 0x6AC00008 (DmgForm_SteamBlast, used by Siege_Impact / Steam_Blast_AoE) 100% untouched!
    sis_dmg_formula = 0x6AC00010
    assert mg.set_scalar(sis_dmg_formula, 0xE53CF640, mg.append_vec2_atom(14000.0, 17000.0))
    if mg.has_field(sis_dmg_formula, 0xCC58BF85):
        assert mg.set_scalar(sis_dmg_formula, 0xCC58BF85, 0)  # PlayerCanTakeDamageFromAllies = False
    if mg.has_field(sis_dmg_formula, 0xC016C081):
        assert mg.set_array(sis_dmg_formula, 0xC016C081, [])

    # --- 3. Native Monolith 2-in-1 Sisters Pairing (Read-Only Refs!) ---
    # Applied cleanly via CaptainForms.dll v0.7.8:
    #   Faction.Role:DLC3_NazgulTwins (0x87A00136) -> dual Army UI anims (Idle_L/Idle_R) + TribeDef_NazgulTwins
    #   Faction.TraitPicker:PickerDLC3_Nazgul_2_Mount (0x0E600117) -> Trait_DLC3_Nazgul_2_Mount (0x22700081)
    #   -> MountAITemplate (0x4F811513) = AI.Template:Nazgul_Twin_2 (0x64800022)
    sis_role_native = 0x87A00136
    picker_twin_mount = 0x0E600117

    # --- 4. Combat Arsenal (v25 Option B): Hover 5-Proj Volley + All 3 Unused Native Clips + 8m Curse AoE ---
    # ChainHit_Trap (0x21E00002 / 0x21E00008) stays STRICTLY OFF (zero risk of chaining Talion/allies!).
    def setup_private_cd(cd_ref: int, pred_ref: int, seconds: float) -> None:
        assert mg.set_scalar(cd_ref, 0x31B676AF, mg.append_vec2_atom(seconds, seconds))
        for opt_h in (0xE3B6584F, 0x120223E1):
            for opt_ref in mg.get_array(cd_ref, opt_h):
                if opt_ref != NONE:
                    assert mg.set_scalar(opt_ref, 0x0A9F2D31, f32_word(seconds))
        assert mg.set_scalar(pred_ref, 0x716240D3, cd_ref)

    cd_pred_tp_aoe = 0x20E00065  # freed exclusive Sisters cooldown predicate -> Teleport_AOE direct ground slam!
    cd_tp_aoe = 0x996000AC       # freed exclusive Sisters cooldown -> [4.5, 4.5]s
    setup_private_cd(cd_tp_aoe, cd_pred_tp_aoe, 4.5)

    cd_pred_tp_twin = 0x20E0000C  # orphan AI_BH_DashOver_Cooldown predicate (0 xrefs)
    cd_tp_twin = 0x99600016       # orphan AI_BH_DashOver_Cooldown -> [14.0, 14.0]s (stop breaking combos to regroup!)
    setup_private_cd(cd_tp_twin, cd_pred_tp_twin, 14.0)

    # Private 0-xref cooldown pairs (v30 Balrog-style aggression cadence!)
    cd_far_f1, cd_pred_far_f1 = 0x99600005, 0x20E0000D        # Far_F (ChainAttack_F_01) -> 0.8s
    cd_close_retal, cd_pred_close_retal = 0x9960000E, 0x20E0001E  # Close_F (Quick_Retaliation_01) -> 0.8s
    cd_far_f2, cd_pred_far_f2 = 0x99600013, 0x20E00026        # ChainAttack_F_02 -> 0.8s
    cd_ground_aoe, cd_pred_ground_aoe = 0x9960001B, 0x20E0002E  # Curse_Quick_Ground (5-orb explosive cluster!) -> 5.0s
    setup_private_cd(cd_far_f1, cd_pred_far_f1, 0.8)
    setup_private_cd(cd_close_retal, cd_pred_close_retal, 0.8)
    setup_private_cd(cd_far_f2, cd_pred_far_f2, 0.8)
    setup_private_cd(cd_ground_aoe, cd_pred_ground_aoe, 5.0)

    # Safety timeout on Hover_Active buff (was -1.0 infinite -> 6.0s in v29: Hover_Into 2.07s + ChargeUp@1.35x 1.63s = 3.70s -> 2.30s margin!)
    assert mg.set_scalar(0xA8E003F9, 0x67CBC785, f32_word(6.0))

    # Standard ally-safe predicates
    p_excl_player = 0x0430001C
    p_excl_balrog = 0x0430000D
    p_excl_nazgul = 0x0430002B
    p_not_follower = 0x90E0000F
    p_is_alive = 0x03F00001
    p_normal_stun = 0x38000019
    p_chars_no_player = 0x98C00058
    d_0_4 = 0x1360005D     # [0, 400]
    d_0_12 = 0x136000F0    # [0, 1200]
    p_hover_active = 0x79600022
    p_hover_excl = 0x90100016

    # --- 4A. Orphan 8.0m 360-deg Curse Explosion AoE (0 xrefs, 0 friendly fire, 0 overlaps vs Isildur!) ---
    sis_aoe_ctl = 0x57100003   # 0-xref Combat.CharacterTypeList orphan
    enemy_types_42 = [
        t for t in mg.get_array(0x57100127, 0x014BA459)
        if t not in (0x5BF000A4, 0x5BF0004E, 0x5BF00063)  # exclude BoG, AI_Nazgul, AI_Balrog
    ]
    assert len(enemy_types_42) == 42
    assert mg.set_array(sis_aoe_ctl, 0x014BA459, enemy_types_42)

    sis_aoe_tick_atk = 0x58F00084  # 0-xref Combat.Attack + all 4 private children
    sis_aoe_tick_ad, sis_aoe_tick_anim, sis_aoe_tick_pred, sis_aoe_tick_post = (
        0x932012EB, 0x08900224, 0x2C902DF3, 0x0BA016EB
    )
    mg.clone_record_from(sis_aoe_tick_atk, 0x58F035B7)
    mg.clone_record_from(sis_aoe_tick_ad, 0x93202052)
    mg.clone_record_from(sis_aoe_tick_anim, 0x08900F8B)
    mg.clone_record_from(sis_aoe_tick_pred, 0x2C9022C0)
    mg.clone_record_from(sis_aoe_tick_post, 0x0BA02452)
    assert mg.set_array(sis_aoe_tick_atk, 0x8A2BA672, [sis_aoe_tick_ad])
    assert mg.set_array(sis_aoe_tick_atk, 0xA7FE524E, [sis_aoe_tick_anim])
    assert mg.set_array(sis_aoe_tick_atk, 0xF6BB663F, [sis_aoe_tick_pred])
    assert mg.set_array(sis_aoe_tick_atk, 0xF5F56F2A, [sis_aoe_tick_post])
    assert mg.set_array(sis_aoe_tick_atk, 0xBABC0C3C, [
        p_excl_player, p_excl_nazgul, p_excl_balrog, p_not_follower, p_is_alive, p_chars_no_player
    ])
    assert mg.set_scalar(sis_aoe_tick_ad, 0x363AEA4F, sis_dmg_formula)  # 14k-17k, allyFF=False
    assert mg.set_scalar(sis_aoe_tick_ad, 0x5921EC7F, NONE)             # NO Aligned_DamageAll
    assert mg.set_scalar(sis_aoe_tick_ad, 0x31351A3A, 0x571000D3)       # HitCharacterTypeExclude=Nazgul
    assert mg.set_scalar(sis_aoe_tick_ad, 0x37C8E38C, mg.append_string_atom("End"))
    # Mirror WK_Rage_Tick_ATK categories (KnockDown + ImpactByForce + CursePoison!) for visceral shockwave feel!
    assert mg.set_array(sis_aoe_tick_atk, 0x9E5ECDBE, [
        0x0C900782,  # ApplyStatusEffect_WitchKing_CursePoison
        0x0C9005E2,  # M_Generic_KnockDown
        0x0C90080E,  # AI_Bip_Death_ImpactByForce
    ])

    sis_aoe_tick = 0x7070008D  # 0-xref Combat.AOETick orphan (cloned from Isildur_RMT_AOE_Tick, matched to WK_Rage_AOE_Tick!)
    mg.clone_record_from(sis_aoe_tick, 0x7070025D)
    assert mg.set_scalar(sis_aoe_tick, 0x4FC25CAA, f32_word(750.0))     # v30: 7.5m radius (devastating ground slam + 5-orb cluster!)
    assert mg.set_scalar(sis_aoe_tick, 0x9B056413, f32_word(180.0))     # 360-deg full ring
    assert mg.set_scalar(sis_aoe_tick, 0xE0F6BDF4, 1)                   # match WK_Rage_AOE_Tick (0x7070025F)!
    assert mg.set_scalar(sis_aoe_tick, 0x3D8A6C0F, 1)                   # match WK_Rage_AOE_Tick (1 vs 3)!
    assert mg.set_scalar(sis_aoe_tick, 0x53A954B9, 0x73D00005)          # SurfaceFXType:ExplosionImpact!
    assert mg.set_scalar(sis_aoe_tick, 0x4B301C78, sis_aoe_tick_atk)    # private hit payload
    assert mg.set_scalar(sis_aoe_tick, 0xDD4EA5F7, sis_aoe_ctl)         # 42 enemy types only
    assert mg.set_array(sis_aoe_tick, 0xF15EA6B9, [0x57100050, 0x57100172, 0x571000D3, 0x571000F9])  # Player, BoG, Nazgul, Balrog
    assert mg.set_array(sis_aoe_tick, 0x56F7581D, [])                   # clear BoG bubble buffs
    assert mg.set_scalar(sis_aoe_tick, 0xC92EAA81, mg.append_string_atom(
        r"fx\characters\enemy\nazgul_kraken\isildur\isildur_teleport_aoe.fxp"
    ))

    sis_aoe = 0x13300003  # 0-xref Combat.AOE orphan (cloned from Isildur_RaiseTheDead_AOE: fires automatically!)
    mg.clone_record_from(sis_aoe, 0x133000DF)
    assert mg.set_scalar(sis_aoe, 0x667502E3, NONE)                     # NO Aligned_DamageAll
    assert mg.set_array(sis_aoe, 0x9DB2AEF5, [sis_aoe_tick])
    assert mg.set_scalar(sis_aoe, 0x1CF2DAB5, 2)                        # auto-trigger mode (same as RaiseDead / WK ClosePostPull)
    assert mg.set_scalar(sis_aoe, 0xE6C32606, f32_word(0.01))
    assert mg.set_scalar(sis_aoe, 0xC9FD8599, 1)
    assert mg.set_scalar(sis_aoe, 0x8E6DEACF, 1)
    assert mg.set_scalar(sis_aoe, 0x20BFF2C4, mg.append_string_atom(""))

    # --- 4A2. CRITICAL v26 FIX: Wire orphan AoE 0x13300003 onto exclusive Sisters Cluster projectile (0x18600001)! ---
    # Mirrors Witch-king's working Rage_Ranged_AOE (0x186000D8): EVERY one of the 5 Hover projectiles AND Hover_Ranged
    # AND Curse_Quick_Ground projectile now explodes in a 6.5m spectral Curse AoE on BOTH target & world/ground impact!
    assert mg.set_scalar(0x18600001, 0x9F66361C, sis_aoe)  # OnEntityImpact AOE (100% exclusive to Sisters!)
    assert mg.set_scalar(0x18600001, 0x585349CB, sis_aoe)  # OnWorldImpact AOE (no more 0-dmg ground misses!)
    # Point Hover_ChargeUp (0x9320019C) & Hover_Ranged (0x932015E7) to exclusive 0x6E400031 (leaves shared 0x6E400723 untouched!)
    assert mg.set_scalar(0x9320019C, 0xB1B44A0F, 0x6E400031)
    assert mg.set_scalar(0x932015E7, 0xB1B44A0F, 0x6E400031)
    # v28/v29 FIX: Attach 6.5m Curse Explosion AoE + [0, 50m] range + close ground teleport (0x0F500007)
    # to ALL 4 Hover exit ADs (Hover_Out, Hover_Out_Rec, Hover_Out_RecHit, Hover_Out_Blinded — each 1-xref exclusive!),
    # AND swap all 4 Hover-exit anim records (1-xref exclusive!) from empty NazSis_Hover_Exit/Recoil_Down clips
    # (ZERO AOE;/SHOOT;/AD; STRI triggers!) to Nazgul_Teleport_AOE (already inside nazgulsisters.bndl, has native
    # COMBATTELEPORTOFFSET; COMBAT_TELEPORT; BPW; EPW; AOE; STRI triggers!).
    rng_0_50m = mg.append_vec2_atom(0.0, 5000.0)
    for hover_exit_ad in (0x93203B9E, 0x93204080, 0x93200276, 0x93200CDE):
        assert mg.set_scalar(hover_exit_ad, 0x000D18EF, sis_aoe)
        assert mg.set_scalar(hover_exit_ad, 0x91A7DFC5, 1)
        assert mg.set_scalar(hover_exit_ad, 0x0CB7F208, rng_0_50m)
        assert mg.set_array(hover_exit_ad, 0x19049F9E, [0x0F500007])  # AI_Nazgul_Teleport_Close (ground snap into crowd)

    hover_exit_clip = mg.append_string_atom("Nazgul_Teleport_AOE")
    empty_clip = mg.append_string_atom("")
    hover_exit_speed = mg.append_vec2_atom(1.6, 1.6)  # ~1.35s snappy slam
    for hover_exit_anim in (0x08902AD7, 0x08902FB9, 0x089033FF, 0x08903E67):
        assert mg.set_scalar(hover_exit_anim, 0x87B8EE23, hover_exit_clip)
        assert mg.set_scalar(hover_exit_anim, 0x109F1383, empty_clip)  # clear NazChain_ override (no stretched chain)
        if mg.has_field(hover_exit_anim, 0xD84FE95E):
            assert mg.set_scalar(hover_exit_anim, 0xD84FE95E, NONE)
        assert mg.set_scalar(hover_exit_anim, 0x9417041B, hover_exit_speed)

    # Speed up Hover_ChargeUp (2.20s -> 1.63s) & Hover_Ranged (2.17s -> 1.61s) so aerial shots finish cleanly
    hover_shot_speed = mg.append_vec2_atom(1.35, 1.35)
    for hover_shot_anim in (0x08903325, 0x08900520):
        assert mg.set_scalar(hover_shot_anim, 0x9417041B, hover_shot_speed)

    # --- 4B. Swap Close_F duplicate anim -> NazSis_Quick_Retaliation_01 (double AD hit!) ---
    assert mg.set_scalar(0x089011A9, 0x87B8EE23, mg.append_string_atom("NazSis_Quick_Retaliation_01"))
    assert mg.set_scalar(0x089011A9, 0x109F1383, mg.append_string_atom("NazChain_Quick_Retaliation_01"))
    if mg.has_field(0x089011A9, 0xD84FE95E):
        assert mg.set_scalar(0x089011A9, 0xD84FE95E, NONE)

    # --- 4C. Orphan Attack #1 (0x58F00015): NazSis_Ranged_ChainAttack_F_02 (teleport-chain sweep!) ---
    sis_atk_f2 = 0x58F00015
    sis_ad_f2, sis_anim_f2, sis_pred_f2, sis_post_f2 = 0x93200859, 0x089039E2, 0x2C9009EF, 0x0BA00C59
    mg.clone_record_from(sis_atk_f2, 0x58F00578)
    mg.clone_record_from(sis_ad_f2, 0x93203D84)
    mg.clone_record_from(sis_anim_f2, 0x08902CBD)
    mg.clone_record_from(sis_pred_f2, 0x2C903570)
    mg.clone_record_from(sis_post_f2, 0x0BA04184)
    assert mg.set_array(sis_atk_f2, 0x8A2BA672, [sis_ad_f2])
    assert mg.set_array(sis_atk_f2, 0xA7FE524E, [sis_anim_f2])
    assert mg.set_array(sis_atk_f2, 0xF6BB663F, [sis_pred_f2])
    assert mg.set_array(sis_atk_f2, 0xF5F56F2A, [sis_post_f2])
    assert mg.set_array(sis_atk_f2, 0x8CB0DA70, [])      # v26: clear residual Far_F_ADV chain!
    assert mg.set_scalar(sis_anim_f2, 0x87B8EE23, mg.append_string_atom("NazSis_Ranged_ChainAttack_F_02"))
    assert mg.set_scalar(sis_anim_f2, 0x109F1383, mg.append_string_atom("NazChain_Ranged_Chain_Attack_F_02"))
    assert mg.set_scalar(sis_anim_f2, 0xD84FE95E, NONE)  # clear MeleeChain_F override!

    # --- 4D. Orphan Attack #2 (0x58F00035): NazSis_Ranged_Curse_Quick_Ground + 8.0m Curse Explosion AoE! ---
    sis_atk_ground_aoe = 0x58F00035
    sis_ad_gao, sis_anim_gao, sis_pred_gao, sis_post_gao = 0x93201175, 0x089000AE, 0x2C90401A, 0x0BA01575
    mg.clone_record_from(sis_atk_ground_aoe, 0x58F00578)
    mg.clone_record_from(sis_ad_gao, 0x93203D84)
    mg.clone_record_from(sis_anim_gao, 0x08902CBD)
    mg.clone_record_from(sis_pred_gao, 0x2C903570)
    mg.clone_record_from(sis_post_gao, 0x0BA04184)
    assert mg.set_array(sis_atk_ground_aoe, 0x8A2BA672, [sis_ad_gao])
    assert mg.set_array(sis_atk_ground_aoe, 0xA7FE524E, [sis_anim_gao])
    assert mg.set_array(sis_atk_ground_aoe, 0xF6BB663F, [sis_pred_gao])
    assert mg.set_array(sis_atk_ground_aoe, 0xF5F56F2A, [sis_post_gao])
    assert mg.set_array(sis_atk_ground_aoe, 0x8CB0DA70, [])  # v26: clear residual Far_F_ADV chain!
    assert mg.set_scalar(sis_anim_gao, 0x87B8EE23, mg.append_string_atom("NazSis_Ranged_Curse_Quick_Ground"))
    assert mg.set_scalar(sis_anim_gao, 0x109F1383, mg.append_string_atom("NazChain_Ranged_Curse_Quick_Ground"))
    assert mg.set_scalar(sis_anim_gao, 0xD84FE95E, NONE)  # clear MeleeChain_F override!
    assert mg.set_scalar(sis_ad_gao, 0x000D18EF, sis_aoe)  # attach 6.5m Curse Explosion AoE!
    assert mg.set_scalar(sis_ad_gao, 0xB1B44A0F, 0x6E400031)  # v26: exclusive explosive Cluster projectile on SHOOT!
    assert mg.set_scalar(sis_ad_gao, 0xA8BFB05C, NONE)     # clear Melee slot override (match RaiseDead/RMT)
    assert mg.set_scalar(sis_ad_gao, 0x60588577, NONE)     # clear OrcInf_Sword collider (single-ref -> None)
    assert mg.set_scalar(sis_ad_gao, 0xE095675B, NONE)     # stay planted during ground cast
    assert mg.set_scalar(sis_ad_gao, 0x91A7DFC5, 1)        # match Isildur_RaiseDead AoE flag
    assert mg.set_scalar(sis_ad_gao, 0x37C8E38C, mg.append_string_atom("End"))

    # --- 4D2. v30: Wire 5-orb explosive cluster (0x22A00000) directly onto ground Curse_Quick_Ground (0x58F00035)! ---
    assert mg.set_scalar(sis_ad_gao, 0xB66BE779, 0x22A00000)  # 5 explosive projectiles firing from ground!
    assert mg.set_scalar(0x22A00000, 0x5EFB27A5, f32_word(40.0))  # tighter horizontal fan (65 -> 40 deg)
    assert mg.set_scalar(0x22A00000, 0xEA83C94D, f32_word(20.0))  # tighter vertical fan (50 -> 20 deg)

    # --- 4D3. v30: Orphan Attack #3 (0x58F00105): Direct ground Nazgul_Teleport_AOE (0-35m, 4.5s CD, 7.5m Curse slam!) ---
    # Exact 21/132/54/5/55 schema match with Isildur's battle-tested Teleport_AOE (0x58F03832)!
    sis_atk_tpaoe = 0x58F00105
    sis_ad_tpaoe, sis_anim_tpaoe, sis_pred_tpaoe, sis_post_tpaoe = (
        0x93204250, 0x08904250, 0x2C904250, 0x0BA04250
    )
    mg.clone_record_from(sis_atk_tpaoe, 0x58F03832)
    mg.clone_record_from(sis_ad_tpaoe, 0x93203902)
    mg.clone_record_from(sis_anim_tpaoe, 0x0890283B)
    mg.clone_record_from(sis_pred_tpaoe, 0x2C903570)
    mg.clone_record_from(sis_post_tpaoe, 0x0BA04184)
    assert mg.set_array(sis_atk_tpaoe, 0x8A2BA672, [sis_ad_tpaoe])
    assert mg.set_array(sis_atk_tpaoe, 0xA7FE524E, [sis_anim_tpaoe])
    assert mg.set_array(sis_atk_tpaoe, 0xF6BB663F, [sis_pred_tpaoe])
    assert mg.set_array(sis_atk_tpaoe, 0xF5F56F2A, [sis_post_tpaoe])
    assert mg.set_array(sis_atk_tpaoe, 0x9E5ECDBE, [
        0x0C900782,  # ApplyStatusEffect_WitchKing_CursePoison
        0x0C9005E2,  # M_Generic_KnockDown
        0x0C90080E,  # AI_Bip_Death_ImpactByForce
    ])
    for clr_h in (0x019C59D3, 0xFD512212, 0x8CB0DA70):
        if mg.has_field(sis_atk_tpaoe, clr_h):
            assert mg.set_array(sis_atk_tpaoe, clr_h, [])
    assert mg.set_scalar(sis_anim_tpaoe, 0x87B8EE23, hover_exit_clip)
    assert mg.set_scalar(sis_anim_tpaoe, 0x109F1383, empty_clip)
    if mg.has_field(sis_anim_tpaoe, 0xD84FE95E):
        assert mg.set_scalar(sis_anim_tpaoe, 0xD84FE95E, NONE)
    assert mg.set_scalar(sis_anim_tpaoe, 0x9417041B, mg.append_vec2_atom(1.8, 1.8))  # ~1.20s snappy aggressive slam!
    assert mg.set_scalar(sis_ad_tpaoe, 0x000D18EF, sis_aoe)         # 7.5m Curse Explosion AoE
    assert mg.set_scalar(sis_ad_tpaoe, 0x91A7DFC5, 1)
    assert mg.set_scalar(sis_ad_tpaoe, 0xE1F66389, f32_word(180.0))  # 360-deg cone
    assert mg.set_array(sis_ad_tpaoe, 0x19049F9E, [0x0F500007])      # AI_Nazgul_Teleport_Close (ground snap into crowd!)
    assert mg.set_scalar(sis_ad_tpaoe, 0x363AEA4F, sis_dmg_formula)  # 14k-17k, allyFF=False
    assert mg.set_scalar(sis_ad_tpaoe, 0x5921EC7F, NONE)             # NO Aligned_DamageAll
    assert mg.set_scalar(sis_ad_tpaoe, 0x31351A3A, 0x571000D3)       # HitCharacterTypeExclude=Nazgul
    assert mg.set_array(sis_ad_tpaoe, 0x60588577, [])                # clear template axe collider
    assert mg.set_scalar(sis_ad_tpaoe, 0x6A0455C2, 0x77500096)       # Sisters InterruptException
    assert mg.set_scalar(sis_ad_tpaoe, 0x3676D11C, 0x77500096)
    assert mg.set_scalar(sis_ad_tpaoe, 0xBD2DDF90, NONE)             # no PreventRecoilAtk pause
    assert mg.set_scalar(sis_ad_tpaoe, 0x2CE18799, NONE)
    assert mg.set_scalar(sis_ad_tpaoe, 0x954DE642, 0)
    assert mg.set_scalar(sis_ad_tpaoe, 0x6B38026F, 0x9DF0046D)       # Heavy_DownToUp (unblockable)
    assert mg.set_scalar(sis_ad_tpaoe, 0xFEA2AD29, 0x9DF0046D)
    assert mg.set_scalar(sis_ad_tpaoe, 0x37C8E38C, mg.append_string_atom("End"))

    # Speed up ALL 6 verified 1-xref exclusive Sisters ground anims to 1.3x (Balrog/WK aggressive pace!)
    sis_ground_speed = mg.append_vec2_atom(1.3, 1.3)
    for g_anim in (0x089039D8, 0x089011A9, 0x08902CBD, 0x089039E2, 0x0890398B, 0x089000AE):
        assert mg.set_scalar(g_anim, 0x9417041B, sis_ground_speed)

    # --- 4E. v30 Ground-Only Pools: ZERO Hover, Direct Teleport_AOE (0-35m) + 5-Orb Explosive Cluster (0-20m)! ---
    # Hover attack pool (0x52C00458): kept inert (0x142003B0 removed from sis_tree below!)
    assert mg.set_array(0x52C00458, 0xE9B632DB, [0x58F00EF5, 0x58F03094, 0x58F0229F])
    # Hover_Into pool (0x52C003D1): kept inert
    assert mg.set_array(0x52C003D1, 0xE9B632DB, [0x58F02A69])
    # Melee_Attacks_Close (0x52C005DC): ExtraClose + Retaliation + Direct Teleport_AOE slam!
    assert mg.set_array(0x52C005DC, 0xE9B632DB, [0x58F00427, 0x58F01301, sis_atk_tpaoe])
    # Melee_Attacks_Far (0x52C003A3): Far_F1 + F2 + Sever + Ground 5-Orb Cluster + Direct Teleport_AOE slam!
    assert mg.set_array(0x52C003A3, 0xE9B632DB, [0x58F00578, sis_atk_f2, 0x58F02C5A, sis_atk_ground_aoe, sis_atk_tpaoe])

    # Clear ImmuneToPhysical & traps from Hover_Into / Hover_Into_Far
    for h_atk in (0x58F02A69, 0x58F03964):
        if mg.has_field(h_atk, 0x019C59D3):
            acts = [a for a in mg.get_array(h_atk, 0x019C59D3) if a != 0x2D200019]  # drop ADD_ImmuneToPhysical
            assert mg.set_array(h_atk, 0x019C59D3, acts)
    # Remove ChainHit_TrapCreate & WaitTimeForHoverInto from Far_F_ADV & HitPL
    for t_atk in (0x58F022DC, 0x58F02C5A):
        if mg.has_field(t_atk, 0xFD512212):
            assert mg.set_array(t_atk, 0xFD512212, [])

    # Ensure BOTH Hover_Attack_Ranged_ChargeUp (0x58F00EF5) & Hover_Attack_Ranged (0x58F03094) clear Hover_Active (0xA720005C)!
    assert mg.set_scalar(0x932015E7, 0x2CE18799, 0xA720005C)
    assert mg.set_scalar(0x932015E7, 0x954DE642, 1)

    # Unlock combat nodes (free selection + ignore circle token lock)
    for nd in (0x14200170, 0x142003B0, 0x1420011D, 0x142002F3, 0x14200196):
        assert mg.set_scalar(nd, 0x9863B9D7, 1)
        assert mg.set_scalar(nd, 0x190951BF, 0)
    # CRITICAL v25 FIX: Hover_Into (0x142003B0) was promoted to root AttackNode in v23 with 0x9E810EAA=0 (child node)!
    # ALL root attack nodes on WK, Isildur & Sisters MUST have 0x9E810EAA=5 or the engine never picks them!
    assert mg.set_scalar(0x142003B0, 0x9E810EAA, 5)

    # v30: Retire Hover_Into (0x142003B0), AI_Nazgul_Ranged (0x14200411, tok=True + Teleport_Away_PreRanged!),
    # and AI_Nazgul_Ranged_NonBIP (0x14200590, tok=True) from sis_tree (shared nodes untouched for WK/IS!).
    sis_atk_nodes = [
        0x142001D3,  # AI_Nazgul_OutOfBounds_Teleport (tok=False)
        0x14200170,  # AI_Nazgul_Twins_Melee_TeleportToTwin (tok=False, 14.0s CD, wt=60)
        0x14200196,  # AI_Nazgul_Twins_Melee_Attacks (tok=False, Kusarigama@1.3x + 5-orb cluster + Teleport_AOE@1.8x!)
        0x14200222,  # AI_Nazgul_Melee_CantAttack_Far_GetThere (tok=False, blinks TO enemies!)
    ]
    assert mg.set_array(sis_tree, 0xC016C081, sis_atk_nodes)

    # Clean recoils: drop ShoulderRam (P0016_NazgulIsildurWarform), trap OnHit, ToLightCone & Hover_Recoils (0x52C0059C)
    sis_rec_nodes = [
        0x14200292,  # AI_Nazgul_OutOfBounds_Teleport_Recoil
        0x142003C2,  # AI_Nazgul_Twins_Recoils_Specific (TeleportOffset only — zero Hover recoils!)
        0x1420015F,  # AI_Nazgul_Twins_Recoils_Teleport
        0x14200220,  # AI_Nazgul_Twins_Recoils
        0x1420039E,  # AI_Nazgul_Twins_Ranged_RecoilAttack
        0x1420035B,  # AI_Nazgul_Twins_RecoilOnStop_Attacks
    ]
    assert mg.set_array(sis_tree, 0x8BE6057F, sis_rec_nodes)
    assert mg.set_array(0x142003C2, 0xE6A2E99F, [0x52C0059B])  # drop Hover_Recoils too!

    strip_preds = {
        0xA6D0005A,  # DLC3_AI_NazgulTwins_Melee_ExcludeTargetCat
        0xA6D0004C,  # P0005_DontAttackMeGeneric_PCInPredeathState
        0x0E700000,  # DistanceToPlayer:HoverInto
        0x0E700004,  # DistanceToPlayer:HoverInto_Far
        0x0E700005,  # DistanceToPlayer:ShortToLong400
        0x13600122,  # v25: remove [3m, 25m] min-distance lock on Hover_Into
        0x20E00065,  # Repurposed to direct ground Teleport_AOE (0x58F00105)!
    }

    sis_melee_atks = [0x58F00427, 0x58F01301, 0x58F00578, sis_atk_f2, 0x58F022DC, 0x58F02C5A, sis_atk_ground_aoe, sis_atk_tpaoe]
    sis_hover_loop_atks = [0x58F00EF5, 0x58F03094, 0x58F0229F]
    sis_cfg = {
        0x58F00427:        (180, d_0_4,  None,                None,           500.0,  True),   # ExtraClose Quick_Heavy
        0x58F01301:        (200, d_0_4,  cd_pred_close_retal, cd_close_retal, 500.0,  True),   # Close Quick_Retaliation_01 (0.8s CD)
        0x58F00578:        (200, d_0_12, cd_pred_far_f1,      cd_far_f1,      1200.0, True),   # Far ChainAttack_F_01 (0.8s CD)
        sis_atk_f2:        (220, d_0_12, cd_pred_far_f2,      cd_far_f2,      1200.0, True),   # Far ChainAttack_F_02 (0.8s CD)
        0x58F022DC:        (180, None,   None,                None,           1200.0, True),   # legacy unused ADV (cleaned)
        0x58F02C5A:        (200, d_0_12, None,                None,           1200.0, True),   # Far ChainAttack_Sever
        sis_atk_ground_aoe:(320, None,   cd_pred_ground_aoe,  cd_ground_aoe,  2000.0, True),   # Ground 5-Orb Explosive Cluster (0-20m, 5.0s CD, wt=320!)
        sis_atk_tpaoe:     (340, None,   cd_pred_tp_aoe,      cd_tp_aoe,      3500.0, True),   # Direct Ground Teleport_AOE (0-35m, 4.5s CD, wt=340!)
        0x58F0266E:        (60,  None,   cd_pred_tp_twin,     cd_tp_twin,     500.0,  False),  # TeleportToTwin (14.0s CD, wt=60!)
        0x58F02A69:        (180, None,   None,                None,           3000.0, False),  # inert Hover_Into (disconnected from sis_tree!)
        0x58F00EF5:        (500, None,   None,                None,           5000.0, True),   # inert Hover ChargeUp
        0x58F03094:        (200, None,   None,                None,           5000.0, True),   # inert Hover single shot
        0x58F0229F:        (400, None,   None,                None,           5000.0, False),  # inert Hover_Out landing
    }

    preds_updated = 0
    ads_updated = 0
    for atk_ref, (wt, dist_p, cd_p, cd_r, max_rng, set_dmg) in sis_cfg.items():
        if atk_ref == 0x58F0229F:
            # Hover_Out MUST keep ONLY BuffAttackerExcluded:Hover_Active so landing stays safe if ever called!
            assert mg.set_array(atk_ref, 0xBABC0C3C, [p_hover_excl])
            preds_updated += 1
        elif atk_ref in (0x58F00EF5, 0x58F03094):
            assert mg.set_array(atk_ref, 0xBABC0C3C, [
                p_excl_player, p_excl_nazgul, p_excl_balrog, p_not_follower, p_is_alive,
                p_chars_no_player, p_hover_active,
            ])
            preds_updated += 1
        elif atk_ref == 0x58F0266E:
            # TeleportToTwin: cooldown gated (14.0s), NormalOnly kept
            assert mg.set_array(atk_ref, 0xBABC0C3C, [0x31A00036, cd_p])
            preds_updated += 1
        elif atk_ref in (sis_atk_f2, sis_atk_ground_aoe, sis_atk_tpaoe):
            new_p = [
                p_excl_player, p_excl_nazgul, p_excl_balrog, p_not_follower, p_is_alive,
                p_normal_stun, p_chars_no_player, cd_p,
            ]
            if dist_p is not None:
                new_p.append(dist_p)
            assert mg.set_array(atk_ref, 0xBABC0C3C, new_p)
            preds_updated += 1
        else:
            orig_p = mg.get_array(atk_ref, 0xBABC0C3C)
            new_p = []
            for p in orig_p:
                if (p >> 20) == 0x9E8 or p in strip_preds:
                    continue
                if p in (0x98C0002A, 0x98C0004C):
                    p = p_chars_no_player
                if p not in new_p:
                    new_p.append(p)
            for gp in (p_normal_stun, p_chars_no_player):
                if gp not in new_p and atk_ref != 0x58F02A69:
                    new_p.append(gp)
            if atk_ref == 0x58F02A69 and p_chars_no_player not in new_p:
                new_p.append(p_chars_no_player)
            for gp in (p_is_alive, p_not_follower, p_excl_balrog, p_excl_nazgul, p_excl_player):
                if gp not in new_p:
                    new_p.insert(0, gp)
            if cd_p and cd_p not in new_p:
                new_p.append(cd_p)
            if dist_p and dist_p not in new_p:
                new_p.append(dist_p)
            if new_p != orig_p:
                assert mg.set_array(atk_ref, 0xBABC0C3C, new_p)
                preds_updated += 1

        if mg.has_field(atk_ref, 0xF6BB663F):
            for p_ref in mg.get_array(atk_ref, 0xF6BB663F):
                if p_ref != NONE:
                    assert mg.set_scalar(p_ref, 0xFBCFE68D, u32_int(wt))

        if mg.has_field(atk_ref, 0x8A2BA672):
            for ad_ref in mg.get_array(atk_ref, 0x8A2BA672):
                if ad_ref == NONE:
                    continue
                if mg.has_field(ad_ref, 0x5921EC7F) and mg.get_scalar(ad_ref, 0x5921EC7F) == 0x64A00032:
                    assert mg.set_scalar(ad_ref, 0x5921EC7F, NONE)
                if mg.has_field(ad_ref, 0x2083AC7A):
                    assert mg.set_array(ad_ref, 0x2083AC7A, [cd_r] if cd_r else [])
                if mg.has_field(ad_ref, 0x0CB7F208):
                    assert mg.set_scalar(ad_ref, 0x0CB7F208, mg.append_vec2_atom(0.0, max_rng))
                if set_dmg:
                    assert mg.set_scalar(ad_ref, 0x363AEA4F, sis_dmg_formula)
                ads_updated += 1

    # Assert zero Aligned_DamageAll left on active Sisters attacks + AoE payload
    for atk_ref in sis_melee_atks + sis_hover_loop_atks + [sis_aoe_tick_atk]:
        for ad_ref in mg.get_array(atk_ref, 0x8A2BA672):
            if ad_ref != NONE and mg.has_field(ad_ref, 0x5921EC7F):
                assert mg.get_scalar(ad_ref, 0x5921EC7F) != 0x64A00032

    return {
        "sisters_hp": 38000,
        "sisters_dmg": 14000,
        "sisters_lists_added": lists_added,
        "sisters_preds_updated": preds_updated,
        "sisters_ads_updated": ads_updated,
        "sisters_mount_picker": picker_twin_mount,
        "sisters_role": sis_role_native,
        "sisters_aoe": sis_aoe,
    }


def patch_suladan(mg: MutableGadb) -> dict[str, int]:
    """5th Boss: Suladan / ArPharazon (Head-Exploder Curse Dome + Blink-Slam + Fast Sword, 0 overlaps vs 4 frozen bosses!)."""
    NONE = 0xFFFFFFFF

    # --- 1. Core Identity, Solid Body, Clean NavMarker, 35m CCP & 100m/0s Sensors ---
    sul_tree = 0x21F0009E    # Combat.Tree:AI_Nazgul_ArPharazon
    sul_model = 0x851000DB   # Character.Models:Nazgul_ArPharazon
    sul_ct = 0x4020003E      # AI.CharacterTypes:Nazgul_ArPharazon
    sul_amb = 0x09B000B1     # AI.SpawnAmbientAIType:Nazgul_ArPharazon
    sul_inv = 0x48D00037     # Combat.InventorySetup:AI_Nazgul_ArPharazon
    sul_stats = 0x92B00039   # Combat.Stats:Nazgul_ArPharazon
    sul_tpl = 0x64800089     # AI.Template:Nazgul_ArPharazon

    assert mg.set_scalar(sul_tree, 0xACDEB7B3, sul_tpl)
    assert mg.set_scalar(sul_tree, 0x745C1217, 1)           # CanBecomeFactionMember = True
    assert mg.set_scalar(sul_tree, 0xB515B665, 0x2F500000)  # Combat.XPSetup:Orc
    assert mg.set_scalar(sul_tree, 0xC65536F9, 0x35200114)  # Assault_Capture_Off_Rate
    assert mg.set_scalar(sul_tree, 0xCA514967, 0x35200234)  # Assault_Capture_Def_Rate
    assert mg.set_scalar(sul_tree, 0x8A12B740, NONE)        # Remove WraithGhost VisionModeFXSetup
    if mg.has_field(sul_tree, 0x1DB8A6C2):
        assert mg.set_array(sul_tree, 0x1DB8A6C2, [])       # Clear AI_Nazgul_Ambient (proactive combat)

    # 0-xref orphan CCP (0x7F200015, 21/21) + orphan RingWeights (0x3F700003, 4/4) -> Balrog/Sisters v30 recipe!
    sul_ccp = claim_orphan(0x7F200015, "suladan")
    sul_rw = claim_orphan(0x3F700003, "suladan")
    mg.clone_record_from(sul_ccp, 0x7F20000F)
    mg.clone_record_from(sul_rw, 0x3F70003B)
    assert mg.set_scalar(sul_rw, 0xA8D8C8C5, f32_word(1.0))
    assert mg.set_scalar(sul_rw, 0x7237C8DA, f32_word(2.0))
    if mg.has_field(sul_rw, 0xF838C1BB):
        assert mg.set_scalar(sul_rw, 0xF838C1BB, 0x53300006)
    for fhash, val in (
        (0x8B30F0E4, 0.0),
        (0xB7B729D0, 0.0),
        (0x766B1FB2, 0.0),
        (0xB006EE2C, 0.02),
        (0x734A3EC2, 0.05),
        (0x7A2C4361, 100.0),
        (0x62EDA95B, 3500.0),  # 35m capture-point engagement radius (matches Balrog 30m & Sisters/Isildur 35m!)
        (0x9B70EADC, 0.0),
        (0x473CA77C, 75.0),
        (0xB091F94C, 50.0),
    ):
        if mg.has_field(sul_ccp, fhash):
            assert mg.set_scalar(sul_ccp, fhash, f32_word(val))
    if mg.has_field(sul_ccp, 0x31E9983E):
        assert mg.set_scalar(sul_ccp, 0x31E9983E, 0)  # RequireLOSToAttack = False
    if mg.has_field(sul_ccp, 0x9078EB30):
        assert mg.set_scalar(sul_ccp, 0x9078EB30, 1)
    if mg.has_field(sul_ccp, 0x25E7011B):
        assert mg.set_array(sul_ccp, 0x25E7011B, [sul_rw])
    assert mg.set_scalar(sul_tree, 0x30C0534A, 0x70E00000)  # read-only policy ref: FellBeast + Characters_All
    assert mg.set_scalar(sul_tree, 0x82279A03, sul_ccp)

    # Solid armor, clean single-boss [80] BalrogNav marker, Monster action settings
    assert mg.set_scalar(sul_model, 0x588838FB, NONE)
    assert mg.set_scalar(sul_model, 0x01E953C1, 0x04E00004)  # StateEffects:LegendaryTrollFX
    assert mg.set_scalar(sul_model, 0x2017AF01, 0x881001A6)  # NavMarkerType:BalrogNav
    assert mg.set_scalar(sul_model, 0x8731DD42, 0x47700000)  # PossibleActionSettings:Monsters

    # Point Suladan CharacterType (0x4020003E) to read-only 100m/+/-20m/0s sensors + ally alignments
    assert mg.set_scalar(sul_ct, 0x7F3C2CF5, 0x62D00001)  # AI.Perception:Nazgul_Generic_Solo
    assert mg.set_scalar(sul_ct, 0x7E402290, 0x31700004)  # AI.SensorSets:WarlordLookout
    assert mg.set_scalar(sul_ct, 0xFF4D88B6, 0x0480000E)  # AI.Alertness.Profile:Default
    assert mg.set_scalar(sul_ct, 0xC5614F4E, 0xA0A00010)  # AI.Perception.TargetTypes:Bipeds
    assert mg.set_scalar(sul_ct, 0x0E2A6ADD, 0x1C200003)  # AI.TargetSelectSets:Family_Weaponless
    assert mg.set_scalar(sul_ct, 0x666EC69C, 0x5A40000D)  # AI.CombatThreatPicker:Infantry_Orc
    assert mg.set_scalar(sul_ct, 0x8EC536BC, 0x64A0000B)  # PlayerFollower
    assert mg.set_scalar(sul_ct, 0xCC2E3F45, 0x64A00024)  # WraithInfight
    assert mg.set_scalar(sul_ct, 0xC2F8DFB5, 0x64A00025)  # Branded
    if mg.has_field(sul_ct, 0x40B5D178):
        assert mg.set_scalar(sul_ct, 0x40B5D178, 1)
    if mg.has_field(sul_amb, 0x70BA7779):
        assert mg.set_scalar(sul_amb, 0x70BA7779, 1)

    # Additive preload of Server.NPCBundle:ArPharazon (0x11700000) into all 27 NPCBundleLists
    sul_npc_bundle = 0x11700000
    sul_bundle_lists = (
        0x84200065, 0x84200084, 0x8420007E, 0x8420004E, 0x84200053, 0x84200075,
        0x84200078, 0x84200002, 0x8420006A, 0x84200070, 0x84200017, 0x84200048,
        0x84200047, 0x84200046, 0x8420005B, 0x84200039, 0x84200006, 0x84200010,
        0x84200072, 0x84200056, 0x84200069, 0x84200037, 0x84200083, 0x84200003,
        0x8420005F, 0x84200063, 0x84200041,
    )
    lists_added = 0
    for bl_ref in sul_bundle_lists:
        bl_bundles = mg.get_array(bl_ref, 0x7AB8B862)
        if sul_npc_bundle not in bl_bundles:
            bl_bundles.append(sul_npc_bundle)
            assert mg.set_array(bl_ref, 0x7AB8B862, bl_bundles)
            lists_added += 1

    # --- 2. Raid-Boss HP (50,000), Damage (15,000-18,000 orphan), Clean Inventory & Stats ---
    # Purge I_Am_Nazgul_ArPharazon (0x6E401126) & DisallowIdentify_IT (0x6E4008B0); keep Nazgul_1HS_Suladan (0x6E401169)
    inv_items = [it for it in mg.get_array(sul_inv, 0x4877A6C8) if it != 0x6E401126]
    for extra_item in (
        0x6E400AB9,  # Unbreakable
        0x6E40097F,  # EventItem_I_Am_Enraged
        0x6E400AD5,  # Item_Quirk_RunsFast
        0x6E4003D7,  # Buddy_Command_SetRunSpeed
    ):
        if extra_item not in inv_items:
            inv_items.append(extra_item)
    assert mg.set_array(sul_inv, 0x4877A6C8, inv_items)
    if mg.has_field(sul_inv, 0x84385676):
        hidden_items = [x for x in mg.get_array(sul_inv, 0x84385676) if x != 0x6E4008B0]
        assert mg.set_array(sul_inv, 0x84385676, hidden_items)
    assert mg.set_array(sul_inv, 0x1BD8EBAB, [0x6E4009AF])
    assert mg.set_array(sul_inv, 0x9223DAD4, [0x6E4009AF])

    # Exclusive BaseHealth_AI_ArPharazon (1 xref: 0x48D00037) -> 50,000 HP
    assert mg.set_scalar(0x326000D7, 0xBDD44FBB, f32_word(50000.0))

    # Drop TakeDamage_HoldB (0x3F90002B), ZeroDmg_LowHealth (0x3F90002C), ExtraDamageEverything (0x3F90002F)
    stat_structs = [
        x for x in mg.get_array(sul_stats, 0x446E1134)
        if x not in (0x3F90002B, 0x3F90002C, 0x3F90002F)
    ]
    assert len(stat_structs) == 4, f"Unexpected Suladan stats: {[hex(x) for x in stat_structs]}"
    assert mg.set_array(sul_stats, 0x446E1134, stat_structs)

    # 0-xref orphan FormulaDamage (0x6AC0003A, 11/11) -> [15000, 18000], PlayerCanTakeDamageFromAllies = False
    sul_dmg_formula = 0x6AC0003A
    mg.clone_record_from(sul_dmg_formula, 0x6AC00010)
    assert mg.set_scalar(sul_dmg_formula, 0xE53CF640, mg.append_vec2_atom(15000.0, 18000.0))
    if mg.has_field(sul_dmg_formula, 0xCC58BF85):
        assert mg.set_scalar(sul_dmg_formula, 0xCC58BF85, 0)
    if mg.has_field(sul_dmg_formula, 0xC016C081):
        assert mg.set_array(sul_dmg_formula, 0xC016C081, [])

    # --- 3. v37 Dual-Effect 12.0m Ally-Safe 360-deg Wave + Victim Head-Clutch Drain/Heal + Anti-Olog/Captain Heavy HeadExplode ---
    sul_aoe_ctl = 0x57100004  # 0-xref orphan CTL (45 enemy types)
    enemy_types_45 = [
        t for t in mg.get_array(0x57100127, 0x014BA459)
        if t not in (0x5BF000A4, 0x5BF0004E, 0x5BF00063)  # exclude BoG, AI_Nazgul, AI_Balrog
    ]
    assert len(enemy_types_45) == 42
    for extra_olog in (
        0x5BF0009E,  # PORC_Olog
        0x5BF000A7,  # Troll_Legendary
        0x5BF000B9,  # FreePrisoner_Olog
    ):
        if extra_olog not in enemy_types_45:
            enemy_types_45.append(extra_olog)
    assert len(enemy_types_45) == 45
    assert mg.set_array(sul_aoe_ctl, 0x014BA459, enemy_types_45)

    all_orcs_types = list(mg.get_array(0x571000E7, 0x014BA459))
    assert len(all_orcs_types) == 8
    non_orc_types_37 = [t for t in enemy_types_45 if t not in all_orcs_types]
    assert len(non_orc_types_37) == 37
    # v42: Split enemy Ologs/Trolls (11 types, excluding friendly Carnun Trolls!) into dedicated WraithHeadPop agony+HeadExplode recoil!
    olog_enemy_types_11 = [
        0x5BF0006C,  # Troll_Cave
        0x5BF00018,  # Troll_Fire
        0x5BF000BB,  # Troll_Ice
        0x5BF00031,  # Troll_Rare
        0x5BF0007C,  # Troll_Tame
        0x5BF0000F,  # Troll_Poison
        0x5BF00035,  # OlogHai_Infantry
        0x5BF00025,  # AI_Carnun_Troll_Enemy
        0x5BF0009E,  # PORC_Olog
        0x5BF000A7,  # Troll_Legendary
        0x5BF000B9,  # FreePrisoner_Olog
    ]
    for ot in olog_enemy_types_11:
        assert ot in non_orc_types_37, f"Olog type {hex(ot)} missing from non_orc_types_37!"
    sul_olog_only_ctl = claim_orphan(0x57100008, "suladan")  # 0-xref orphan CTL (11 enemy Olog/Troll types, 0 friendly Trolls!)
    assert mg.set_array(sul_olog_only_ctl, 0x014BA459, olog_enemy_types_11)
    beast_types_26 = [t for t in non_orc_types_37 if t not in olog_enemy_types_11]
    assert len(beast_types_26) == 26
    sul_non_orc_ctl = claim_orphan(0x57100005, "suladan")  # 0-xref orphan CTL (26 remaining non-Orc non-Olog enemy types)
    assert mg.set_array(sul_non_orc_ctl, 0x014BA459, beast_types_26)

    p_excl_player = 0x0430001C
    p_excl_balrog = 0x0430000D
    p_excl_nazgul = 0x0430002B
    p_not_follower = 0x90E0000F
    p_is_alive = 0x03F00001
    p_normal_stun = 0x38000019
    p_chars_no_player = 0x98C00058
    ally_safe_preds = [
        p_excl_player, p_excl_nazgul, p_excl_balrog, p_not_follower, p_is_alive, p_chars_no_player
    ]
    d_0_12 = 0x136000F0
    cat_head_explode = 0x0C90011C  # M_Generic_HeadExplode!
    cat_curse = 0x0C900782
    cat_knockdown = 0x0C9005E2
    cat_impact_force = 0x0C90080E

    # Tick 1 (Orcs only): DmgForm_ZERO + KillOrc (0x9DF00026) -> Orcs live to play 0x58F005E7 (clutch heads in agony!),
    # then burst their heads via 0x51600053 & trigger shielded 0x13300073 (suladan_decimate_aoe.fxp + Heal Suladan)!
    # Also fix 0x921900E0 (real target OnDeathSeverAction) and clear wrong 0xC5CB93FB!
    sul_aoe_tick_atk = 0x58F02D51
    sul_aoe_tick_ad = 0x93202562
    assert mg.set_array(sul_aoe_tick_atk, 0xBABC0C3C, ally_safe_preds)
    assert mg.set_array(sul_aoe_tick_atk, 0x9E5ECDBE, [
        cat_head_explode, cat_curse, cat_knockdown, cat_impact_force
    ])
    assert mg.set_scalar(sul_aoe_tick_ad, 0x363AEA4F, 0x6AC00021)   # DmgForm_ZERO so Orcs play 0x58F005E7 head-clutch!
    assert mg.set_scalar(sul_aoe_tick_ad, 0x5921EC7F, NONE)         # ZERO Aligned_DamageAll
    if mg.has_field(sul_aoe_tick_ad, 0x586F0DF3):
        assert mg.set_scalar(sul_aoe_tick_ad, 0x586F0DF3, NONE)
    assert mg.set_scalar(sul_aoe_tick_ad, 0x9E5DE058, NONE)         # Clear extra filter
    assert mg.set_scalar(sul_aoe_tick_ad, 0xE1F66389, f32_word(180.0))
    assert mg.set_scalar(sul_aoe_tick_ad, 0x6B38026F, 0x9DF00026)   # AI_ArPharazon_CurseDecimate_KillOrc
    assert mg.set_scalar(sul_aoe_tick_ad, 0xFEA2AD29, 0x9DF00026)   # AI_ArPharazon_CurseDecimate_KillOrc
    assert mg.set_scalar(sul_aoe_tick_ad, 0x0BDB39C4, 0x9DF00026)   # AI_ArPharazon_CurseDecimate_KillOrc
    assert mg.set_array(sul_aoe_tick_ad, 0x921900E0, [0x51600053])  # Real target OnDeathSeverAction -> HeadExplodeMelee!
    assert mg.set_array(sul_aoe_tick_ad, 0xC5CB93FB, [])            # Clear wrong self-action field!
    assert mg.set_array(sul_aoe_tick_ad, 0x89F82AE5, [0x27F00066])  # AI_Death_WraithAttacks
    assert mg.set_scalar(sul_aoe_tick_ad, 0x31351A3A, 0x571000D3)
    assert mg.set_scalar(sul_aoe_tick_ad, 0x37C8E38C, mg.append_string_atom("End"))

    sul_aoe_tick = 0x70700009  # 0-xref orphan AOETick (56/56) - Orc drain wave + bh_aoe.fxp ring
    mg.clone_record_from(sul_aoe_tick, 0x7070025D)
    assert mg.set_scalar(sul_aoe_tick, 0x4FC25CAA, f32_word(1200.0))  # 12.0m wave!
    assert mg.set_scalar(sul_aoe_tick, 0x9B056413, f32_word(180.0))   # 360-deg
    assert mg.set_scalar(sul_aoe_tick, 0xE0F6BDF4, 1)
    assert mg.set_scalar(sul_aoe_tick, 0x3D8A6C0F, 1)
    assert mg.set_scalar(sul_aoe_tick, 0x53A954B9, 0x73D00005)
    assert mg.set_scalar(sul_aoe_tick, 0x4B301C78, sul_aoe_tick_atk)
    assert mg.set_scalar(sul_aoe_tick, 0xDD4EA5F7, 0x571000E7)        # All_Orcs (8 grunt types)
    assert mg.set_array(sul_aoe_tick, 0xF15EA6B9, [0x57100050, 0x57100172, 0x571000D3, 0x571000F9])
    assert mg.set_array(sul_aoe_tick, 0x56F7581D, [])
    assert mg.set_scalar(sul_aoe_tick, 0xC92EAA81, mg.append_string_atom(
        r"fx\characters\enemy\blackcaptain\bh_aoe.fxp"
    ))

    # Tick 2 (Ologs/Trolls/Beasts/non-All_Orcs): Heavy_Straight + 15k-18k dmg + real 0x921900E0=0x51600053 + suladan_decimate_aoe.fxp!
    sul_olog_atk = 0x58F00109  # Proven v36 0-overlap orphan (subrefs 1 xref each)
    sul_olog_ad = 0x93200B7A
    mg.clone_record_from(sul_olog_atk, 0x58F02D51)
    mg.clone_record_from(sul_olog_ad, 0x93202562)
    assert mg.set_array(sul_olog_atk, 0x8A2BA672, [sul_olog_ad])
    assert mg.set_array(sul_olog_atk, 0xA7FE524E, [0x08903D03])
    assert mg.set_array(sul_olog_atk, 0xF6BB663F, [0x2C903673])
    assert mg.set_array(sul_olog_atk, 0xF5F56F2A, [0x0BA00F7A])
    assert mg.set_array(sul_olog_atk, 0xBABC0C3C, ally_safe_preds)
    assert mg.set_array(sul_olog_atk, 0x9E5ECDBE, [
        cat_head_explode, cat_curse, cat_knockdown, cat_impact_force
    ])
    assert mg.set_scalar(sul_olog_ad, 0x363AEA4F, sul_dmg_formula)    # 15k-18k ally-safe!
    assert mg.set_scalar(sul_olog_ad, 0x5921EC7F, NONE)
    if mg.has_field(sul_olog_ad, 0x586F0DF3):
        assert mg.set_scalar(sul_olog_ad, 0x586F0DF3, NONE)
    assert mg.set_scalar(sul_olog_ad, 0x9E5DE058, NONE)
    assert mg.set_scalar(sul_olog_ad, 0xE1F66389, f32_word(180.0))
    assert mg.set_scalar(sul_olog_ad, 0x6B38026F, 0x9DF00913)         # Heavy_Straight
    assert mg.set_scalar(sul_olog_ad, 0xFEA2AD29, 0x9DF009BF)         # Block_Heavy
    assert mg.set_scalar(sul_olog_ad, 0x0BDB39C4, NONE)
    assert mg.set_array(sul_olog_ad, 0x921900E0, [0x51600053])        # Real target OnDeathSeverAction -> HeadExplodeMelee!
    assert mg.set_array(sul_olog_ad, 0xC5CB93FB, [])
    assert mg.set_array(sul_olog_ad, 0x89F82AE5, [0x27F00066])
    assert mg.set_scalar(sul_olog_ad, 0x31351A3A, 0x571000D3)
    assert mg.set_scalar(sul_olog_ad, 0x37C8E38C, mg.append_string_atom("End"))

    sul_aoe_tick_olog = 0x7070003D  # 0-xref orphan AOETick (56/56)
    mg.clone_record_from(sul_aoe_tick_olog, 0x7070025D)
    assert mg.set_scalar(sul_aoe_tick_olog, 0x4FC25CAA, f32_word(1200.0))  # 12.0m!
    assert mg.set_scalar(sul_aoe_tick_olog, 0x9B056413, f32_word(180.0))   # 360-deg
    assert mg.set_scalar(sul_aoe_tick_olog, 0xE0F6BDF4, 1)
    assert mg.set_scalar(sul_aoe_tick_olog, 0x3D8A6C0F, 1)
    assert mg.set_scalar(sul_aoe_tick_olog, 0x53A954B9, 0x73D00005)
    assert mg.set_scalar(sul_aoe_tick_olog, 0x4B301C78, sul_olog_atk)
    assert mg.set_scalar(sul_aoe_tick_olog, 0xDD4EA5F7, sul_non_orc_ctl)   # 37 non-All_Orcs enemy types
    assert mg.set_array(sul_aoe_tick_olog, 0xF15EA6B9, [0x57100050, 0x57100172, 0x571000D3, 0x571000F9])
    assert mg.set_array(sul_aoe_tick_olog, 0x56F7581D, [])
    assert mg.set_scalar(sul_aoe_tick_olog, 0xC92EAA81, mg.append_string_atom(
        r"fx\characters\enemy\nazgul_kraken\suladan\suladan_decimate_aoe.fxp"
    ))

    # Tick 3 (Visual buildup green ring FX carrier, DmgForm_ZERO, no KillOrc, no Sever, 12.0m!)
    sul_fx_atk = 0x58F00294  # Proven v36 0-overlap orphan (subrefs 1 xref each)
    sul_fx_ad = 0x932022D3
    mg.clone_record_from(sul_fx_atk, 0x58F02D51)
    mg.clone_record_from(sul_fx_ad, 0x93202562)
    assert mg.set_array(sul_fx_atk, 0x8A2BA672, [sul_fx_ad])
    assert mg.set_array(sul_fx_atk, 0xA7FE524E, [0x0890120C])
    assert mg.set_array(sul_fx_atk, 0xF6BB663F, [0x2C902575])
    assert mg.set_array(sul_fx_atk, 0xF5F56F2A, [0x0BA026D3])
    assert mg.set_array(sul_fx_atk, 0xBABC0C3C, ally_safe_preds)
    assert mg.set_array(sul_fx_atk, 0x9E5ECDBE, [cat_curse])
    assert mg.set_scalar(sul_fx_ad, 0x363AEA4F, 0x6AC00021)
    assert mg.set_scalar(sul_fx_ad, 0x5921EC7F, NONE)
    if mg.has_field(sul_fx_ad, 0x586F0DF3):
        assert mg.set_scalar(sul_fx_ad, 0x586F0DF3, NONE)
    assert mg.set_scalar(sul_fx_ad, 0x9E5DE058, NONE)
    assert mg.set_scalar(sul_fx_ad, 0xE1F66389, f32_word(180.0))
    assert mg.set_scalar(sul_fx_ad, 0x6B38026F, NONE)
    assert mg.set_scalar(sul_fx_ad, 0xFEA2AD29, NONE)
    assert mg.set_scalar(sul_fx_ad, 0x0BDB39C4, NONE)
    assert mg.set_array(sul_fx_ad, 0x921900E0, [])
    assert mg.set_array(sul_fx_ad, 0xC5CB93FB, [])
    assert mg.set_scalar(sul_fx_ad, 0x31351A3A, 0x571000D3)

    sul_aoe_tick_fx = 0x707001F1  # 0-xref orphan AOETick (56/56)
    mg.clone_record_from(sul_aoe_tick_fx, 0x7070025D)
    assert mg.set_scalar(sul_aoe_tick_fx, 0x4FC25CAA, f32_word(1200.0))
    assert mg.set_scalar(sul_aoe_tick_fx, 0x9B056413, f32_word(180.0))
    assert mg.set_scalar(sul_aoe_tick_fx, 0xE0F6BDF4, 1)
    assert mg.set_scalar(sul_aoe_tick_fx, 0x3D8A6C0F, 1)
    assert mg.set_scalar(sul_aoe_tick_fx, 0x53A954B9, 0x73D00005)
    assert mg.set_scalar(sul_aoe_tick_fx, 0x4B301C78, sul_fx_atk)
    assert mg.set_scalar(sul_aoe_tick_fx, 0xDD4EA5F7, sul_aoe_ctl)
    assert mg.set_array(sul_aoe_tick_fx, 0xF15EA6B9, [0x57100050, 0x57100172, 0x571000D3, 0x571000F9])
    assert mg.set_array(sul_aoe_tick_fx, 0x56F7581D, [])
    assert mg.set_scalar(sul_aoe_tick_fx, 0xC92EAA81, mg.append_string_atom(
        r"fx\characters\enemy\suladan\suladan_curse_aoe_buildup.fxp"
    ))

    # v42 Tick 4 (11 enemy Olog/Troll types -> WraithHeadPop native agony + HeadExplode + backward collapse!):
    # Repurpose unused ArPharazon Phase2 recoil 0x58F03160 (already inside AI_Bip_Recoil_07 shared by ALL Olog trees, 0 v31 hits!)
    assert mg.set_scalar(0x08901083, 0x87B8EE23, mg.append_string_atom("Olo_Recoil_HandOfGod_F_Upgrade_Complete"))
    assert mg.set_scalar(0x08901083, 0x109F1383, mg.append_string_atom("")) if mg.has_field(0x08901083, 0x109F1383) else True
    assert mg.set_scalar(0x08901083, 0x9417041B, mg.append_vec2_atom(1.0, 1.0))
    assert mg.set_array(0x9320214A, 0xC5CB93FB, [0x51600234])        # PC_HoG_Standing_Out -> HeadExplode (OlogHai_HeadExplode)!
    assert mg.set_scalar(0x9320214A, 0x000D18EF, 0x13300073)         # Shielded decimate burst + 50m Heal Suladan!
    assert mg.set_scalar(0x9320214A, 0x37C8E38C, mg.append_string_atom("End"))
    assert mg.set_scalar(0x0BA0254A, 0x3FBF8876, 0x2B500715)         # Nazgul_Curse_Decimate green head-smoke FX!
    assert mg.set_array(0x58F03160, 0xBABC0C3C, [0x9E8010E3])        # Triggered strictly by our exclusive 0x9DF00974!

    # Reuse freed sword-clone #2 (0x58F00442 / 0x932038EB / 0x08902824 / 0x2C903C3C / 0x0BA03CEB, 0 v31 hits!)
    sul_olog_pop_atk = 0x58F00442
    sul_olog_pop_ad = 0x932038EB
    mg.clone_record_from(sul_olog_pop_atk, 0x58F02D51)
    mg.clone_record_from(sul_olog_pop_ad, 0x93202562)
    assert mg.set_array(sul_olog_pop_atk, 0x8A2BA672, [sul_olog_pop_ad])
    assert mg.set_array(sul_olog_pop_atk, 0xA7FE524E, [0x08902824])
    assert mg.set_array(sul_olog_pop_atk, 0xF6BB663F, [0x2C903C3C])
    assert mg.set_array(sul_olog_pop_atk, 0xF5F56F2A, [0x0BA03CEB])
    assert mg.set_array(sul_olog_pop_atk, 0xBABC0C3C, ally_safe_preds)
    assert mg.set_array(sul_olog_pop_atk, 0x9E5ECDBE, [
        cat_head_explode, cat_curse, cat_knockdown, cat_impact_force
    ])
    assert mg.set_scalar(sul_olog_pop_ad, 0x363AEA4F, 0x6AC00021)    # DmgForm_ZERO so Olog plays Olo_Recoil_HandOfGod_F_Upgrade_Complete!
    assert mg.set_scalar(sul_olog_pop_ad, 0x5921EC7F, NONE)
    if mg.has_field(sul_olog_pop_ad, 0x586F0DF3):
        assert mg.set_scalar(sul_olog_pop_ad, 0x586F0DF3, NONE)
    assert mg.set_scalar(sul_olog_pop_ad, 0x9E5DE058, NONE)
    assert mg.set_scalar(sul_olog_pop_ad, 0xE1F66389, f32_word(180.0))
    assert mg.set_scalar(sul_olog_pop_ad, 0x6B38026F, 0x9DF00974)    # AI_ArPharazon_CurseDecimate_KillOrc_Phase -> 0x58F03160!
    assert mg.set_scalar(sul_olog_pop_ad, 0xFEA2AD29, 0x9DF00974)
    assert mg.set_scalar(sul_olog_pop_ad, 0x0BDB39C4, 0x9DF00974)
    assert mg.set_array(sul_olog_pop_ad, 0x921900E0, [0x51600234])   # HeadExplode backup!
    assert mg.set_array(sul_olog_pop_ad, 0xC5CB93FB, [])
    assert mg.set_array(sul_olog_pop_ad, 0x89F82AE5, [0x27F00066])
    assert mg.set_scalar(sul_olog_pop_ad, 0x31351A3A, 0x571000D3)
    assert mg.set_scalar(sul_olog_pop_ad, 0x37C8E38C, mg.append_string_atom("End"))

    sul_aoe_tick_olog_pop = 0x70700023  # 0-xref orphan AOETick (56/56)
    mg.clone_record_from(sul_aoe_tick_olog_pop, 0x7070025D)
    assert mg.set_scalar(sul_aoe_tick_olog_pop, 0x4FC25CAA, f32_word(1400.0))  # 14.0m! (zero edge survivors!)
    assert mg.set_scalar(sul_aoe_tick_olog_pop, 0x9B056413, f32_word(180.0))   # 360-deg
    assert mg.set_scalar(sul_aoe_tick_olog_pop, 0xE0F6BDF4, 1)
    assert mg.set_scalar(sul_aoe_tick_olog_pop, 0x3D8A6C0F, 1)
    assert mg.set_scalar(sul_aoe_tick_olog_pop, 0x53A954B9, 0x73D00005)
    assert mg.set_scalar(sul_aoe_tick_olog_pop, 0x4B301C78, sul_olog_pop_atk)
    assert mg.set_scalar(sul_aoe_tick_olog_pop, 0xDD4EA5F7, sul_olog_only_ctl) # 11 enemy Olog/Troll types
    assert mg.set_array(sul_aoe_tick_olog_pop, 0xF15EA6B9, [0x57100050, 0x57100172, 0x571000D3, 0x571000F9])
    assert mg.set_array(sul_aoe_tick_olog_pop, 0x56F7581D, [])
    assert mg.set_scalar(sul_aoe_tick_olog_pop, 0xC92EAA81, mg.append_string_atom(""))  # No early explosion flash!

    # v45 Tick 5 (Headless-Zombie Captain + Olog anti-flee surekill backup: 14.0m, 55k-65k, NO NormalOrStunned!)
    # Uses separate 0-xref orphan CTL 0x5710000E (11 enemy Ologs/Trolls + 8 All_Orcs = 19 enemy types, 0 friendly!)
    # so OlogPop (0x70700023) stays STRICTLY on 0x57100008 (11 Ologs/Trolls only!).
    sul_surekill_ctl = claim_orphan(0x5710000E, "suladan")
    assert mg.set_array(sul_surekill_ctl, 0x014BA459, olog_enemy_types_11 + all_orcs_types)
    sul_olog_sk_dmg = 0x6AC0003D  # 0-xref orphan FormulaDamage (11/11)
    mg.clone_record_from(sul_olog_sk_dmg, 0x6AC00010)
    # v51: 90,000-95,000 pure physical dmg (0 friendly fire, bypasses Curse Immunity!) to reliably kill & HeadExplode maxed Lv.85 Captains!
    assert mg.set_scalar(sul_olog_sk_dmg, 0xE53CF640, mg.append_vec2_atom(90000.0, 95000.0))
    if mg.has_field(sul_olog_sk_dmg, 0xCC58BF85):
        assert mg.set_scalar(sul_olog_sk_dmg, 0xCC58BF85, 0)
    if mg.has_field(sul_olog_sk_dmg, 0xC016C081):
        assert mg.set_array(sul_olog_sk_dmg, 0xC016C081, [])

    sul_olog_sk_atk = 0x58F00453  # freed sword clone #3 (0 hits in v42!)
    sul_olog_sk_ad = 0x93202370
    mg.clone_record_from(sul_olog_sk_atk, 0x58F02D51)
    mg.clone_record_from(sul_olog_sk_ad, 0x93202562)
    assert mg.set_array(sul_olog_sk_atk, 0x8A2BA672, [sul_olog_sk_ad])
    assert mg.set_array(sul_olog_sk_atk, 0xA7FE524E, [0x089012A9])
    assert mg.set_array(sul_olog_sk_atk, 0xF6BB663F, [0x2C900F96])
    assert mg.set_array(sul_olog_sk_atk, 0xF5F56F2A, [0x0BA02770])
    assert mg.set_array(sul_olog_sk_atk, 0xBABC0C3C, ally_safe_preds)  # NO NormalOrStunned! Kills fleeing Ologs!
    assert mg.set_array(sul_olog_sk_atk, 0x9E5ECDBE, [
        cat_head_explode, cat_curse, cat_knockdown, cat_impact_force
    ])
    assert mg.set_scalar(sul_olog_sk_ad, 0x363AEA4F, sul_olog_sk_dmg)
    assert mg.set_scalar(sul_olog_sk_ad, 0x5921EC7F, NONE)
    if mg.has_field(sul_olog_sk_ad, 0x586F0DF3):
        assert mg.set_scalar(sul_olog_sk_ad, 0x586F0DF3, NONE)
    assert mg.set_scalar(sul_olog_sk_ad, 0x9E5DE058, NONE)
    assert mg.set_scalar(sul_olog_sk_ad, 0xE1F66389, f32_word(180.0))
    assert mg.set_scalar(sul_olog_sk_ad, 0x6B38026F, 0x9DF00913)
    assert mg.set_scalar(sul_olog_sk_ad, 0xFEA2AD29, 0x9DF009BF)
    assert mg.set_scalar(sul_olog_sk_ad, 0x0BDB39C4, NONE)
    assert mg.set_array(sul_olog_sk_ad, 0x921900E0, [0x51600234])
    assert mg.set_array(sul_olog_sk_ad, 0xC5CB93FB, [])
    assert mg.set_array(sul_olog_sk_ad, 0x89F82AE5, [0x27F00066])
    assert mg.set_scalar(sul_olog_sk_ad, 0x31351A3A, 0x571000D3)
    assert mg.set_scalar(sul_olog_sk_ad, 0x37C8E38C, mg.append_string_atom("End"))

    sul_aoe_tick_olog_sk = 0x7070002D  # 0-xref orphan AOETick (56/56)
    mg.clone_record_from(sul_aoe_tick_olog_sk, 0x7070025D)
    assert mg.set_scalar(sul_aoe_tick_olog_sk, 0x4FC25CAA, f32_word(1400.0))  # 14.0m!
    assert mg.set_scalar(sul_aoe_tick_olog_sk, 0x9B056413, f32_word(180.0))   # 360-deg
    assert mg.set_scalar(sul_aoe_tick_olog_sk, 0xE0F6BDF4, 1)
    assert mg.set_scalar(sul_aoe_tick_olog_sk, 0x3D8A6C0F, 1)
    assert mg.set_scalar(sul_aoe_tick_olog_sk, 0x53A954B9, 0x73D00005)
    assert mg.set_scalar(sul_aoe_tick_olog_sk, 0x4B301C78, sul_olog_sk_atk)
    assert mg.set_scalar(sul_aoe_tick_olog_sk, 0xDD4EA5F7, sul_surekill_ctl)
    assert mg.set_array(sul_aoe_tick_olog_sk, 0xF15EA6B9, [0x57100050, 0x57100172, 0x571000D3, 0x571000F9])
    assert mg.set_array(sul_aoe_tick_olog_sk, 0x56F7581D, [])
    assert mg.set_scalar(sul_aoe_tick_olog_sk, 0xC92EAA81, mg.append_string_atom(""))

    # v43 Move #1 planted-sword delayed Combat.AOE (0x1330000A, 0xE6C32606 = 0.25s, 16 slots <= vanilla 17):
    #   slot 0  (+0.00s -> anim 0.17s): sul_aoe_tick_fx       (buildup green rings ONLY)
    #   slot 5  (+1.25s -> anim 1.42s): sul_aoe_tick          (Orcs ~2.13s -> pop ~3.55s!)
    #   slot 9  (+2.25s -> anim 2.42s): sul_aoe_tick_olog_pop (Ologs ~1.25s -> pop ~3.67s, synced w/ emerald wave!)
    #   slot 13 (+3.25s -> anim 3.42s): sul_aoe_tick_olog     (26 beasts 15k-18k + suladan_decimate_aoe.fxp!)
    #   slot 15 (+3.75s -> anim 3.92s): sul_aoe_tick_olog_sk  (14m 26k-30k anti-flee surekill backup!)
    sul_aoe = 0x1330000A  # 0-xref orphan Combat.AOE (17/17) - planted-sword delayed ritual
    mg.clone_record_from(sul_aoe, 0x133000DF)
    assert mg.set_scalar(sul_aoe, 0x667502E3, NONE)
    assert mg.set_array(sul_aoe, 0x9DB2AEF5, [
        sul_aoe_tick_fx,
        NONE, NONE, NONE, NONE,
        sul_aoe_tick,
        NONE, NONE, NONE,
        sul_aoe_tick_olog_pop,
        NONE, NONE, NONE,
        sul_aoe_tick_olog,
        NONE,
        sul_aoe_tick_olog_sk,
    ])
    assert mg.set_scalar(sul_aoe, 0x1CF2DAB5, 2)
    assert mg.set_scalar(sul_aoe, 0xE6C32606, f32_word(0.25))
    assert mg.set_scalar(sul_aoe, 0xC9FD8599, 1)
    assert mg.set_scalar(sul_aoe, 0x8E6DEACF, 1)
    assert mg.set_scalar(sul_aoe, 0x20BFF2C4, mg.append_string_atom(""))

    # v43 Move #2 left-hand raise Combat.AOE (0x1330000F, fired by SHOOT;@133ms -> L_Hand proj 0x1860005F!):
    #   slot 0  (+0.00s): sul_aoe_tick_fx       (buildup green rings on impact ~0.3-0.5s!)
    #   slot 1  (+0.25s): sul_aoe_tick          (Orcs ~2.13s -> pop ~2.38s!)
    #   slot 5  (+1.25s): sul_aoe_tick_olog_pop (Ologs ~1.25s -> pop ~2.50s!)
    #   slot 9  (+2.25s): sul_aoe_tick_olog     (26 beasts + suladan_decimate_aoe.fxp!)
    #   slot 10 (+2.50s): sul_aoe_tick_olog_sk  (14m 26k-30k anti-flee surekill backup!)
    sul_aoe_fast = 0x1330000F
    mg.clone_record_from(sul_aoe_fast, 0x133000DF)
    assert mg.set_scalar(sul_aoe_fast, 0x667502E3, NONE)
    assert mg.set_array(sul_aoe_fast, 0x9DB2AEF5, [
        sul_aoe_tick_fx,
        sul_aoe_tick,
        NONE, NONE, NONE,
        sul_aoe_tick_olog_pop,
        NONE, NONE, NONE,
        sul_aoe_tick_olog,
        sul_aoe_tick_olog_sk,
    ])
    assert mg.set_scalar(sul_aoe_fast, 0x1CF2DAB5, 2)
    assert mg.set_scalar(sul_aoe_fast, 0xE6C32606, f32_word(0.25))
    assert mg.set_scalar(sul_aoe_fast, 0xC9FD8599, 1)
    assert mg.set_scalar(sul_aoe_fast, 0x8E6DEACF, 1)
    assert mg.set_scalar(sul_aoe_fast, 0x20BFF2C4, mg.append_string_atom(""))

    # v43 Exclusive Projectile + Launcher (cloned from Sisters v30 proven L_Hand 0x18600001 / 0x6E400031!)
    sul_proj = 0x1860005F      # 0-xref orphan RangedWeaponData (83/83)
    sul_proj_item = 0x6E400004 # 0-xref orphan Inventory.Item (75/75)
    mg.clone_record_from(sul_proj, 0x18600001)
    mg.clone_record_from(sul_proj_item, 0x6E400031)
    assert mg.set_scalar(sul_proj, 0x9F66361C, sul_aoe_fast)  # OnEntityImpact -> 12-14m 360° wave!
    assert mg.set_scalar(sul_proj, 0x585349CB, sul_aoe_fast)  # OnWorldImpact  -> 12-14m 360° wave!
    assert mg.set_scalar(sul_proj_item, 0x328CA2CD, sul_proj)

    # Shield Suladan-exclusive victim recoil chain 0x13300073 (only 2 xrefs: 0x93201937 & 0x9320214A)!
    assert mg.set_scalar(0x13300073, 0x667502E3, NONE)               # Remove Aligned_DamageAll!
    assert mg.set_scalar(0x707000ED, 0x4FC25CAA, f32_word(5000.0))   # Clamp 1,000,000 cm -> 50.0m Heal radius!
    assert mg.set_scalar(0x707001EC, 0x4FC25CAA, f32_word(800.0))    # 8.0m Blast_Tick around exploding Orc
    assert mg.set_array(0x707001EC, 0xDD4EA5F7, [sul_aoe_ctl])      # 45 enemy types (NO Player/BoG/Nazgul/Balrog!)
    assert mg.set_array(0x707001EC, 0x56F7581D, [])                 # Clear BoG BubbleShield requirement
    assert mg.set_array(0x58F024F2, 0xBABC0C3C, ally_safe_preds)
    assert mg.set_scalar(0x9320093D, 0x363AEA4F, sul_dmg_formula)    # 15k-18k blasts Captains/Ologs beside exploding Orc!
    assert mg.set_scalar(0x9320093D, 0x5921EC7F, NONE)
    if mg.has_field(0x9320093D, 0x586F0DF3):
        assert mg.set_scalar(0x9320093D, 0x586F0DF3, NONE)
    assert mg.set_scalar(0x9320093D, 0xE1F66389, f32_word(180.0))
    assert mg.set_scalar(0x9320093D, 0x6B38026F, 0x9DF00913)         # Heavy_Straight (no infinite KillOrc loop!)
    assert mg.set_scalar(0x9320093D, 0xFEA2AD29, 0x9DF009BF)         # Block_Heavy
    assert mg.set_scalar(0x9320093D, 0x0BDB39C4, NONE)
    assert mg.set_array(0x9320093D, 0x921900E0, [0x51600053])        # HeadExplodeMelee on blast victims!
    assert mg.set_array(0x9320093D, 0xC5CB93FB, [])
    assert mg.set_scalar(0x9320093D, 0x31351A3A, 0x571000D3)

    # --- 4. Private Orphan Cooldowns ---
    def setup_private_cd(cd_ref: int, pred_ref: int, seconds: float) -> None:
        assert mg.set_scalar(cd_ref, 0x31B676AF, mg.append_vec2_atom(seconds, seconds))
        for opt_h in (0xE3B6584F, 0x120223E1):
            for opt_ref in mg.get_array(cd_ref, opt_h):
                if opt_ref != NONE:
                    assert mg.set_scalar(opt_ref, 0x0A9F2D31, f32_word(seconds))
        assert mg.set_scalar(pred_ref, 0x716240D3, cd_ref)

    cd_decim, cd_pred_decim = 0x9960001F, 0x20E00041   # #2 Decimate_Faster (L_Hand SHOOT->AOE!) -> 7.0s
    cd_slam, cd_pred_slam = 0x99600049, 0x20E0005E     # #1 Nazgul_ArPharazon_Curse_AoE (planted sword) -> 7.0s
    cd_global, cd_pred_global = 0x9960003C, 0x20E00047 # Global anti-overlap special gate -> 4.0s
    cd_sw_close, cd_pred_sw_close = 0x9960003A, 0x20E0005A # Sword #1 Close_F (0-4m) -> 1.5s
    cd_sw_rush, cd_pred_sw_rush = 0x9960002E, 0x20E00064   # Sword #2 Far_GetThere_01 (4-20m) -> 1.8s
    setup_private_cd(cd_decim, cd_pred_decim, 7.0)
    setup_private_cd(cd_slam, cd_pred_slam, 7.0)
    setup_private_cd(cd_global, cd_pred_global, 4.0)
    setup_private_cd(cd_sw_close, cd_pred_sw_close, 1.5)
    setup_private_cd(cd_sw_rush, cd_pred_sw_rush, 1.8)

    # Strict DistanceToTarget bands (0-xref orphan Combat.Distance + predicate pairs — zero whiffing from 10m!)
    d_0_4m = 0x13600017
    d_4_20m = 0x1360001B
    assert mg.set_scalar(0xA6600007, 0xC90B117D, mg.append_vec2_atom(0.0, 400.0))
    assert mg.set_scalar(0xA660000A, 0xC90B117D, mg.append_vec2_atom(400.0, 2000.0))
    assert mg.set_scalar(d_0_4m, 0xC90B117D, 0xA6600007)
    assert mg.set_scalar(d_4_20m, 0xC90B117D, 0xA660000A)

    # --- 5. v43 QUAD (2 NATIVE SULADAN SPECIALS + 2 RANGE-LOCKED ALTERNATING SWORD ATTACKS) ---
    empty_clip = mg.append_string_atom("")
    end_str = mg.append_string_atom("End")
    none_str = mg.append_string_atom("None")
    rng_0_4m = mg.append_vec2_atom(0.0, 400.0)
    rng_0_14m = mg.append_vec2_atom(0.0, 1400.0)
    rng_4_20m = mg.append_vec2_atom(400.0, 2000.0)

    # Clean residual vanilla AI_ArPharazon_StartPlaceTraps (0x9DF0069E) from PostData 0x0BA003F5
    # Keep vanilla 0x3FBF8876 = 0x2B50065A (Nazgul_Suladan_AOE_BuildUp green sword FX!)
    assert mg.set_scalar(0x0BA003F5, 0x3673178D, NONE)
    assert mg.set_scalar(0x0BA003F5, 0x3FBF8876, 0x2B50065A)

    # Move #1: 0x58F00AFB -> REAL native Nazgul_ArPharazon_Curse_AoE@1.0x (4.83s, packed in nazgul_generic_dcbl.embb!)
    assert mg.set_scalar(0x0890317E, 0x87B8EE23, mg.append_string_atom("Nazgul_ArPharazon_Curse_AoE"))
    assert mg.set_scalar(0x0890317E, 0x109F1383, empty_clip)
    assert mg.set_scalar(0x0890317E, 0x9417041B, mg.append_vec2_atom(1.0, 1.0))
    if mg.has_field(0x93204245, 0x19049F9E):
        assert mg.set_array(0x93204245, 0x19049F9E, [])

    # Move #2: 0x58F02899 -> REAL native Nazgul_ArPharazon_Curse_AoE_Decimate_Faster@1.0x (3.00s, L_Hand blazing green!)
    # Guaranteed 100% 360-deg AOE via native SHOOT;@133ms -> sul_proj_item (0x6E400004) -> L_Hand bolt (0x1860005F) -> sul_aoe_fast (0x1330000F)!
    assert mg.set_scalar(0x08903CBD, 0x87B8EE23, mg.append_string_atom("Nazgul_ArPharazon_Curse_AoE_Decimate_Faster"))
    assert mg.set_scalar(0x08903CBD, 0x109F1383, empty_clip)
    assert mg.set_scalar(0x08903CBD, 0x9417041B, mg.append_vec2_atom(1.0, 1.0))
    if mg.has_field(0x08903CBD, 0x3B8F5733):
        assert mg.set_scalar(0x08903CBD, 0x3B8F5733, f32_word(0.5))
    if mg.has_field(0x08903CBD, 0x13F0E3F0):
        assert mg.set_scalar(0x08903CBD, 0x13F0E3F0, f32_word(0.1))
    if mg.has_field(0x08903CBD, 0x960FAE2B):
        assert mg.set_scalar(0x08903CBD, 0x960FAE2B, f32_word(0.0))
    assert mg.set_scalar(0x0BA00F34, 0x3FBF8876, 0x2B500705)
    assert mg.set_scalar(0x0BA00F34, 0x3673178D, NONE)
    if mg.has_field(0x2C90013F, 0x0677E637):
        assert mg.set_scalar(0x2C90013F, 0x0677E637, u32_int(0))
    if mg.has_field(0x2C90013F, 0xF8AA67F4):
        assert mg.set_scalar(0x2C90013F, 0xF8AA67F4, NONE)
    if mg.has_field(0x93200B34, 0x19049F9E):
        assert mg.set_array(0x93200B34, 0x19049F9E, [])
    assert mg.set_scalar(0x93200B34, 0xB1B44A0F, sul_proj_item)  # SHOOT;@133ms launches L_Hand green bolt!
    assert mg.set_scalar(0x93200B34, 0x000D18EF, NONE)           # Projectile fires sul_aoe_fast (no dead 'End' double-fire!)
    assert mg.set_scalar(0x93200B34, 0xA8BFB05C, NONE)           # Clear melee slot override
    assert mg.set_array(0x93200B34, 0x60588577, [])              # Zero single-target melee collider!

    # 2 distinct cloned generic Nazgul 1.35x sword attacks with strict distance bands (0 overlaps vs Isildur!):
    #   #3 Close_F (0x58F00305): 0.0-4.0m close slash, CD 1.5s
    #   #4 Far_GetThere_01 (0x58F00443): 4.0-20.0m advancing rush slash, CD 1.8s
    # v44 fix: use 0x58F01D72's REAL clean subrefs (0x93203BDC, 0x08902B15, 0x2C901EB9, 0x0BA03FDC)!
    # (v43 accidentally cloned Dom_Enter_EVT / Dom_Enter_Ranged_CT / PC_Wraith_Domination_IN from 0x93201053 / 0x0BA01453!)
    sul_sword_clones = [
        ((0x58F01D72, 0x93203BDC, 0x08902B15, 0x2C901EB9, 0x0BA03FDC), (0x58F00305, 0x932003E6, 0x0890356F, 0x2C902A58, 0x0BA007E6), 100, d_0_4m,  cd_pred_sw_close, cd_sw_close, rng_0_4m),
        ((0x58F016CB, 0x93200167, 0x089032F0, 0x2C9007EB, 0x0BA00567), (0x58F00443, 0x93201183, 0x089000BC, 0x2C902B76, 0x0BA01583), 100, d_4_20m, cd_pred_sw_rush,  cd_sw_rush,  rng_4_20m),
    ]
    sul_sword_spd = mg.append_vec2_atom(1.35, 1.35)

    # 4 active attacks in pool: 2 pure native Suladan specials + 2 range-locked distinct sword slashes!
    # Tuple: (wt, dist_p, cd_preds, cd_refs, rng_off, aoe_ref, is_aoe_cats, aoe_trigger, ba_val, f91_val, clr_de)
    sul_cfg = {
        0x58F00AFB: (420, d_0_12, [cd_pred_slam,  cd_pred_global], [cd_slam,  cd_global], rng_0_14m, sul_aoe, True, none_str, None, 1, False),  # #1 Curse_AoE@1.0x (v41 PERFECT!)
        0x58F02899: (380, d_0_12, [cd_pred_decim, cd_pred_global], [cd_decim, cd_global], rng_0_14m, None,    True, end_str,  3,    0, True),   # #2 Decimate_Faster@1.0x (SHOOT->0x1860005F->0x1330000F!)
    }
    for (s_atk, s_ad, s_anim, s_pred, s_post), (d_atk, d_ad, d_anim, d_pred, d_post), wt, dist_p, cd_p, cd_r, rng_off in sul_sword_clones:
        mg.clone_record_from(d_atk, s_atk)
        mg.clone_record_from(d_ad, s_ad)
        mg.clone_record_from(d_anim, s_anim)
        mg.clone_record_from(d_pred, s_pred)
        mg.clone_record_from(d_post, s_post)
        assert mg.set_array(d_atk, 0x8A2BA672, [d_ad])
        assert mg.set_array(d_atk, 0xA7FE524E, [d_anim])
        assert mg.set_array(d_atk, 0xF6BB663F, [d_pred])
        assert mg.set_array(d_atk, 0xF5F56F2A, [d_post])
        assert mg.set_scalar(d_anim, 0x9417041B, sul_sword_spd)
        sul_cfg[d_atk] = (wt, dist_p, [cd_p], [cd_r], rng_off, None, False, end_str, None, 0, False)

    for atk_ref, (wt, dist_p, cd_ps, cd_rs, rng_off, aoe_ref, is_aoe_cats, aoe_trig, ba_val, f91_val, clr_de) in sul_cfg.items():
        preds = [p_excl_player, p_excl_nazgul, p_excl_balrog, p_not_follower, p_is_alive, p_normal_stun, p_chars_no_player]
        preds.extend(cd_ps)
        if dist_p:
            preds.append(dist_p)
        assert mg.set_array(atk_ref, 0xBABC0C3C, preds)
        for clr_h in (0x8CB0DA70, 0xFD512212):
            if mg.has_field(atk_ref, clr_h):
                assert mg.set_array(atk_ref, clr_h, [])
        cats = [cat_head_explode, cat_curse, cat_knockdown, cat_impact_force] if is_aoe_cats else [cat_curse, cat_knockdown, cat_impact_force]
        assert mg.set_array(atk_ref, 0x9E5ECDBE, cats)
        for p_ref in mg.get_array(atk_ref, 0xF6BB663F):
            if p_ref != NONE:
                assert mg.set_scalar(p_ref, 0xFBCFE68D, u32_int(wt))
        for ad_ref in mg.get_array(atk_ref, 0x8A2BA672):
            if ad_ref == NONE:
                continue
            assert mg.set_scalar(ad_ref, 0x363AEA4F, sul_dmg_formula)
            assert mg.set_scalar(ad_ref, 0x5921EC7F, NONE)
            assert mg.set_scalar(ad_ref, 0x0CB7F208, rng_off)
            assert mg.set_scalar(ad_ref, 0x31351A3A, 0x571000D3)
            if mg.has_field(ad_ref, 0xBD2DDF90):
                assert mg.set_scalar(ad_ref, 0xBD2DDF90, NONE)
            if mg.has_field(ad_ref, 0x2083AC7A):
                assert mg.set_array(ad_ref, 0x2083AC7A, cd_rs)
            if aoe_ref:
                assert mg.set_scalar(ad_ref, 0x000D18EF, aoe_ref)
                assert mg.set_scalar(ad_ref, 0x91A7DFC5, f91_val)
                assert mg.set_scalar(ad_ref, 0xE1F66389, f32_word(180.0))
                assert mg.set_scalar(ad_ref, 0x6B38026F, 0x9DF0046D)
                assert mg.set_scalar(ad_ref, 0xFEA2AD29, 0x9DF0046D)
                assert mg.set_scalar(ad_ref, 0x37C8E38C, aoe_trig)
            if ba_val is not None and mg.has_field(ad_ref, 0xBA508A9B):
                assert mg.set_scalar(ad_ref, 0xBA508A9B, u32_int(ba_val))
            if clr_de and mg.has_field(ad_ref, 0xDE594D8E):
                assert mg.set_scalar(ad_ref, 0xDE594D8E, NONE)

    # Exclusive orphan pool (0x52C0000D, 2/2) + exclusive orphan node (0x1420002E, 17/17)
    sul_pool = claim_orphan(0x52C0000D, "suladan")
    sul_node = claim_orphan(0x1420002E, "suladan")
    mg.clone_record_from(sul_pool, 0x52C003A3)
    mg.clone_record_from(sul_node, 0x14200196)
    assert mg.set_array(sul_pool, 0xE9B632DB, list(sul_cfg.keys()))
    assert mg.set_array(sul_node, 0xE6A2E99F, [sul_pool])
    assert mg.set_scalar(sul_node, 0x9E810EAA, 5)
    assert mg.set_scalar(sul_node, 0x9863B9D7, 1)
    assert mg.set_scalar(sul_node, 0x190951BF, 0)

    # All active nodes tok=False, ZERO BailOUT, ZERO Taunt, ZERO PlaceCurseTraps, ZERO Teleport_Away!
    assert mg.set_array(sul_tree, 0xC016C081, [0x142001D3, sul_node, 0x14200222])
    assert mg.set_array(sul_tree, 0x8BE6057F, [0x14200292, 0x142003B8])

    return {
        "suladan_hp": 50000,
        "suladan_dmg": 15000,
        "suladan_lists_added": lists_added,
        "suladan_aoe": sul_aoe,
        "suladan_attacks": len(sul_cfg),
    }


def patch_boss_voices_and_sfx(mg: MutableGadb) -> dict[str, int]:
    """v46: Fully isolated real-time 3rd-person Boss combat voices (ZERO out-of-combat chatter!) + native SFX.

    ROOT CAUSE FIXED FROM v45:
      Vanilla AudioHook.Hook records 0xA0D0413E (WK), 0xA0D03682 (IS), 0xA0D042C8 (SIS), and 0xA0D04C7E (SUL)
      are referenced globally by AudioHook.Key:CharacterAttack (0xA6E00B8B, 88 hooks) and CharacterAttack_d3
      (0xA6E024C0, 78 hooks). Clearing 0x2CBF6390 on them in v45 made EVERY NPC/Orc/Caragor attack anywhere in
      the world (even peaceful patrols & menus in Ghashgor) fire Boss voice lines!

    v46 FIX:
      1. Leave ALL 4 global CharacterAttack hooks (0xA0D0413E, 0xA0D03682, 0xA0D042C8, 0xA0D04C7E) AND unused
         BG_040b (0xA0D06C75) 100% VANILLA UNTOUCHED.
      2. Bind WK, IS, SIS, and SUL exclusively to 4 verified 0-xref orphan AudioHook.Hook records (0xA0D0001C,
         0xA0D00026, 0xA0D000E5, 0xA0D0011C); keep Balrog on its private 1-xref hook 0xA0D00914 (NOT in
         CharacterAttack!).
      3. Enforce safe AudioHook.Condition guards on all 5 private hooks (NO HasItem_I_Am_* because CaptainForms
         strips them!) + 45.0m max distance on all 5 Dialog.Event records + 12s-15s per-event cooldowns.
    """
    NONE = 0xFFFFFFFF

    def append_attack_action(atk_ref: int, action_ref: int) -> None:
        cur = [x for x in mg.get_array(atk_ref, 0x019C59D3) if x != NONE]
        if action_ref not in cur:
            cur.append(action_ref)
            assert mg.set_array(atk_ref, 0x019C59D3, cur)

    def bind_key_hook(key_ref: int, hook_ref: int) -> None:
        assert mg.set_scalar(key_ref, 0x4EA9AD00, hook_ref)

    def bind_action_audio(act_ref: int, key_ref: int) -> None:
        assert mg.set_scalar(act_ref, 0x6FEC1731, key_ref)

    def configure_private_hook(hook_ref: int, ah_action_ref: int, conds: list[int]) -> None:
        assert mg.set_scalar(hook_ref, 0x0B1D03BD, ah_action_ref)
        assert mg.set_array(hook_ref, 0x2CBF6390, conds)

    # 1. Unlock Talion (0x50400001) to stream DLC3 female Nazgul Sisters voices (Nazgul4 + Nazgul5)
    tal_pcks = list(mg.get_array(0x50400001, 0xC161002C))
    vo_dlc3_off = mg.append_string_atom(r"sound\localized\vo_dlc_3.pck")
    tal_pcks.append(vo_dlc3_off)
    assert mg.set_array(0x50400001, 0xC161002C, tal_pcks)

    tal_bndls = list(mg.get_array(0x50400001, 0xE0AD0EB2))
    vox_dlc3_off = mg.append_string_atom(r"sound\bundles\localized\snd_dlc3_global_vox.bndl")
    tal_bndls.append(vox_dlc3_off)
    assert mg.set_array(0x50400001, 0xE0AD0EB2, tal_bndls)

    # 2. Safe combat/distance/menu AudioHook.Condition guards (ZERO HasItem_I_Am_*!)
    base_conds = [
        0x306007B2,  # PlayerInGame
        0x306008D7,  # PresentationIsNotOccurring
        0x3060033B,  # NotInFortHierarchyMenu
        0x30600018,  # PlayerNotInDomination
        0x3060089D,  # ConversationsQueued_0
        0x306006ED,  # SourceIsInGameCharacter
        0x306005AA,  # SourceAlertnessIsNotInactive
        0x30600991,  # SourceWithin40mOfPlayer
    ]
    c_chance65 = 0x306003E8
    c_chance70 = 0x306003E9
    c_src_wk = 0x3060043E       # CharModel == WitchKing
    c_src_sis_d3 = 0x3060067F   # CharModel IN [Nazgul_Generic_DCBL, Nazgul_Twin_1, Nazgul_Twin_2]

    # 3. Configure dual hooks per Boss on each private AudioHook.Key (0x4EA9AD00 = [online_hook, camp_hook]):
    #    - Online Conquest / FortAssault (0x306006DA): 100% IDENTICAL to v46 (Chance65/70, 12-15s CD, 0x54C00027 kept!)
    #    - Campaign / Open World (0x30600B74): 100% chance (immediate 1st attack!), 5.0s CD, decoupled from cbt_CombatCalloutPlayer!
    c_fort_true = 0x306006DA   # CurrentMission_FortAssault_true
    c_fort_false = 0x30600B74  # CurrentMission_FortAssault_false

    # (boss, act_006, key_a6e, on_hook, on_act, on_dlg, on_cd, on_chance, camp_hook, camp_act, camp_dlg, camp_cd, extra_conds)
    dual_voice_cfg = [
        ("BG",  0x006000B0, 0xA6E005AC, 0xA0D00914, 0x8490091E, 0x8EB005D6, 12.0, c_chance65, 0xA0D00143, 0x8490001A, 0x8EB00022, 5.0, []),
        ("WK",  0x00600008, 0xA6E0484A, 0xA0D0001C, 0x84904184, 0x8EB028B3, 15.0, c_chance70, 0xA0D001C6, 0x84900023, 0x8EB00078, 5.0, [c_src_wk]),
        ("IS",  0x006000B8, 0xA6E034B7, 0xA0D00026, 0x849036B5, 0x8EB021FA, 14.0, c_chance70, 0xA0D0020D, 0x849000DE, 0x8EB00089, 5.0, []),
        ("SIS", 0x006000BA, 0xA6E04842, 0xA0D000E5, 0x84904310, 0x8EB02993, 13.0, c_chance65, 0xA0D00259, 0x84900107, 0x8EB001BB, 3.0, [c_src_sis_d3]),
        ("SUL", 0x00600036, 0xA6E04848, 0xA0D0011C, 0x84904CC1, 0x8EB02D53, 14.0, c_chance65, 0xA0D00339, 0x84900294, 0x8EB0026C, 5.0, []),
    ]
    for _boss, act_ref, key_ref, on_hk, on_act, on_dlg, on_cd, on_ch, c_hk, c_act, c_dlg, c_cd, extra in dual_voice_cfg:
        owner_map = {"BG": "balrog", "WK": "witchking", "IS": "isildur", "SIS": "sisters", "SUL": "suladan"}
        b_owner = owner_map[_boss]
        claim_orphan(on_hk, b_owner)
        claim_orphan(c_hk, b_owner)
        claim_orphan(c_act, b_owner)
        claim_orphan(c_dlg, b_owner)
        # Online hook (EXACT v46 timing + chance + shared 8s anti-overlap limiter)
        configure_private_hook(on_hk, on_act, base_conds + extra + [c_fort_true, on_ch])
        assert mg.set_scalar(on_dlg, 0x4CED6E3A, f32_word(on_cd))
        assert mg.set_scalar(on_dlg, 0x4712593B, f32_word(45.0))
        assert mg.set_scalar(on_dlg, 0xC927856F, f32_word(45.0))

        # Campaign hook (100% chance, fast CD: 3.0s Sisters / 5.0s others, decoupled from cbt_CombatCalloutPlayer!)
        mg.clone_record_from(c_dlg, on_dlg)
        assert mg.set_scalar(c_dlg, 0x4CED6E3A, f32_word(c_cd))
        assert mg.set_scalar(c_dlg, 0x4712593B, f32_word(45.0))
        assert mg.set_scalar(c_dlg, 0xC927856F, f32_word(45.0))
        if mg.has_field(c_dlg, 0x587ADED5):
            assert mg.set_scalar(c_dlg, 0x587ADED5, NONE)

        mg.clone_record_from(c_act, on_act)
        assert mg.set_scalar(c_act, 0x55D509E8, c_dlg)

        configure_private_hook(c_hk, c_act, base_conds + extra + [c_fort_false])

        # Wire AudioKey -> Key -> [online_hook, camp_hook]
        assert mg.set_array(key_ref, 0x4EA9AD00, [on_hk, c_hk])
        bind_action_audio(act_ref, key_ref)

    act_bg, act_wk, act_is, act_sis, act_sul = 0x006000B0, 0x00600008, 0x006000B8, 0x006000BA, 0x00600036

    voice_attachments = {
        act_bg:  [0x58F015AF, 0x58F036AB, 0x58F0151C, 0x58F02B56],  # Balrog whips & heavy attacks
        act_wk:  [0x58F03531, 0x58F039AC, 0x58F0275D, 0x58F006AD],  # WK RageAOE, TeleportFar, Heavy Close/Far
        act_is:  [0x58F02008, 0x58F03832, 0x58F03CC2],              # Isildur RaiseDead, RaiseDead_TP, RMT_Blade
        act_sis: [0x58F00105, 0x58F00035, 0x58F00578, 0x58F00015, 0x58F00427, 0x58F01301, 0x58F02C5A, 0x58F0266E],  # v48: ALL 8 exclusive Twin_1/2 attacks!
        act_sul: [0x58F00AFB, 0x58F02899, 0x58F00443],              # Suladan Curse_AoE, Decimate_Faster, Far_GetThere (append!)
    }
    atks_wired = 0
    for act_ref, atk_list in voice_attachments.items():
        for atk_ref in atk_list:
            append_attack_action(atk_ref, act_ref)
            atks_wired += 1

    # 5. Wire native Teleport / Ability PostData SFX (all 8 PostData records verified 1-xref exclusive!)
    post_sfx = [
        (0x0BA01E7F, 0xA6E02C79),  # WK_TeleportFar -> cbt_nazgul_teleprt_aoe
        (0x0BA007D2, 0xA6E016F7),  # WK_RageAOE     -> cbt_nazgul_telprt_in_gen
        (0x0BA03D02, 0xA6E02C79),  # IS_RaiseDeadTP -> cbt_nazgul_teleprt_aoe
        (0x0BA03E3F, 0xA6E016F7),  # IS_RaiseDead   -> cbt_nazgul_telprt_in_gen
        (0x0BA04250, 0xA6E02F80),  # SIS_TP_AOE     -> d3_cbt_nazsister_bamf
        (0x0BA003F5, 0xA6E027E7),  # SUL_CurseAOE   -> cbt_nazgul_suladan_swrd_pnd
        (0x0BA00F34, 0xA6E02C66),  # SUL_DecimFast  -> cbt_nazgul_suladan_decimAOE
        (0x0BA01583, 0xA6E034B9),  # SUL_FarGetTh   -> cbt_nazgul_suladan_farGetTh
    ]
    for post_ref, key_ref in post_sfx:
        assert mg.set_scalar(post_ref, 0xFD71EF03, key_ref)

    return {
        "voices_dual_hooks": len(dual_voice_cfg) * 2,
        "voices_attacks_wired": atks_wired,
        "post_sfx_wired": len(post_sfx),
        "talion_dlc3_vox": 1,
        "voice_max_dist_m": 45,
        "voice_camp_cd_s": 5,
    }


def patch_nazgul_proactive_aggro(mg: MutableGadb) -> dict[str, int]:
    """v47: Mirror Balrog's proactive Captain-hunting perception, alertness & threat picker onto ALL 4 Nazgul
    (WitchKing, Isildur, Sisters/Twin, Suladan/ArPharazon) with ZERO mutations to Balrog (0x40200038 / 0x62D0001A /
    0x5A400019 / 0x04800008 / 0x31700008)!

    ROOT CAUSES FOUND IN v46 AUDIT:
      1. Sight records 0x01200043/69/2A/55/2C still had 0x5B575176=5.0cm, 0x28750B43=0.0, 0x0D052E33=100cm, 0xE02F073D=2.0
         (vs Balrog_SuperHighPerception 0x01200037: 15000cm, 1.0, 20000cm, 0.0!).
      2. AI.Perception:Nazgul_Generic_Solo (0x62D00001) had INVERTED booleans (0xB21FBA91=True/0xE46CDC41=False and
         0xD66887AC=True/0xE341A9BA=False) vs BOTH Balrog (0x62D0001A) and Orc_Default (0x62D00022), shorter 16-22m range,
         and NO Bipeds override (0x28200087).
      3. AI.Alertness.Profile:Default (0x0480000E) required AtLeastOneRecognizedInstant (0x9A500002) instead of Balrog's
         immediate AtLeastOneRecognized (0x9A500016).
      4. AI.CombatThreatPicker:Infantry_Orc (0x5A40000D) had BattleNode_OwnerDefense/InvaderGateBreaker (0x70200004/5)
         idle anchors AND gated Captain priority (0x8C4000D1) on selfHasItem=Named_Enemy, which NONE of our 4 Nazgul carry!
    """
    NONE = 0xFFFFFFFF
    nazgul_cts = (0x40200025, 0x40200013, 0x40200022, 0x4020003E)  # WK, Isildur, Twin, ArPharazon

    # 1. Upgrade all 5 exclusive NazgulSolo sight configs (raw_count==1 each!) to 360-deg Balrog-grade detection
    sight_v_close = mg.append_vec2_atom(-1000.0, 1000.0)
    sight_v_far = mg.append_vec2_atom(-5000.0, 5000.0)
    for ptype_ref in (0x01200043, 0x01200069, 0x0120002A, 0x01200055, 0x0120002C):
        assert mg.set_scalar(ptype_ref, 0x8FF16AC1, f32_word(360.0))
        assert mg.set_scalar(ptype_ref, 0x3A2A2E6B, f32_word(360.0))
        assert mg.set_scalar(ptype_ref, 0x5B575176, f32_word(5000.0))   # 5cm -> 50m!
        assert mg.set_scalar(ptype_ref, 0x28DD68C5, sight_v_close)      # [-100,100] -> [-1000,1000]
        assert mg.set_scalar(ptype_ref, 0x54D841AF, sight_v_far)        # [-2000,2000] -> [-5000,5000]
        assert mg.set_scalar(ptype_ref, 0x8D370628, f32_word(10000.0))
        assert mg.set_scalar(ptype_ref, 0x28750B43, f32_word(1.0))      # 0.0 -> 1.0 (matches Balrog!)
        assert mg.set_scalar(ptype_ref, 0x62E24EBB, f32_word(10000.0))
        assert mg.set_scalar(ptype_ref, 0x0D052E33, f32_word(6000.0))   # 1m -> 60m!
        assert mg.set_scalar(ptype_ref, 0xE02F073D, f32_word(0.0))      # 2.0 -> 0.0 (matches Balrog!)

    # 2. Build exclusive orphan AI.Perception (0x62D00003) cloned from Balrog (0x62D0001A) -> keeps Balrog's
    #    False/True/False/True flags, 25-35m range, and Bipeds/Goblins/Wargs overrides (read-only refs!)
    nz_percep = claim_orphan(0x62D00003, "nazgul_shared_aggro")
    mg.clone_record_from(nz_percep, 0x62D0001A)
    assert mg.set_scalar(nz_percep, 0xBF1F472C, 0x27C00002)  # fast Nazgul perception timer
    assert mg.set_scalar(nz_percep, 0x93FBA0AC, 0x6F900013)  # upgraded 360-deg NazgulSolo sight set
    assert mg.set_scalar(nz_percep, 0x8919FFA4, mg.append_vec2_atom(0.0, 99.0))
    assert mg.set_scalar(nz_percep, 0xB755C1E3, mg.append_vec2_atom(0.0, 99.0))

    # 3. Build exclusive orphan AI.CombatThreatPicker (0x5A400013 -> 0x49C00037 -> 0x41B00011) with ZERO BattleNode
    #    distractions and enemy Captains (Named_Enemy) at #1 priority [90, 100] with NO selfHasItem gate!
    #    v56: Extend Captain range 45m -> 60m & global threat radius 15m -> 60m so Pit Fights / Nemesis Missions engage at 0:00!
    nz_tp_rule_capt = claim_orphan(0x8C4001CD, "nazgul_shared_aggro")
    mg.clone_record_from(nz_tp_rule_capt, 0x8C4000D1)
    assert mg.set_scalar(nz_tp_rule_capt, 0xECC3BF26, NONE)  # Remove selfHasItem=Named_Enemy gate!
    assert mg.set_scalar(nz_tp_rule_capt, 0x7EF27B9F, mg.append_vec2_atom(90.0, 100.0))
    assert mg.set_scalar(nz_tp_rule_capt, 0x38FFC96E, f32_word(60.0))
    assert mg.set_scalar(nz_tp_rule_capt, 0x83DADF19, mg.append_vec2_atom(1500.0, 6000.0))

    nz_tp_cfg = claim_orphan(0x41B00011, "nazgul_shared_aggro")
    mg.clone_record_from(nz_tp_cfg, 0x41B0001B)  # Inherits Balrog's [0xA3800023] scoring
    for thr_h in (0xF006BB74, 0xE371728D, 0xF891B0CC, 0x1A729790):
        if mg.has_field(nz_tp_cfg, thr_h):
            assert mg.set_scalar(nz_tp_cfg, thr_h, f32_word(6000.0))
    assert mg.set_array(nz_tp_cfg, 0xE74CA308, [
        nz_tp_rule_capt,  # Enemy Captains/Warchiefs (Named_Enemy) = [90, 100] @ 60m (NO selfHasItem!)
        0x8C400038,       # Bipeds (read-only Balrog rule) = [21, 25]
        0x8C4000D2,       # Orc_ClassAll_FactionAll = [15, 15] @ 35m
        0x8C4000D5,       # OlogHai_All = [15, 20] @ 35m
        0x8C4000D9,       # Wargs = [25, 35] @ 40m
        0x8C4000DA,       # Trolls = [30, 40] @ 45m
    ])
    assert mg.set_array(nz_tp_cfg, 0xA4745E15, [])  # ZERO BattleNode idle anchors!

    nz_tp_entry = claim_orphan(0x49C00037, "nazgul_shared_aggro")
    mg.clone_record_from(nz_tp_entry, 0x49C00031)
    assert mg.set_scalar(nz_tp_entry, 0x34951C5F, nz_tp_cfg)

    nz_tp = claim_orphan(0x5A400013, "nazgul_shared_aggro")
    mg.clone_record_from(nz_tp, 0x5A400019)
    assert mg.set_array(nz_tp, 0xB28123EE, [nz_tp_entry])

    # v57: Keep bipedal BasicEnemy (0x83100004) steps while stripping CirclingTarget (0x8F50000C),
    # ExitCombatSpace (0x31400000), CircleAlly (0x64C00000), and PathToCircleAlly (0x82900000),
    # AND replace AttackingTarget (0x8F500013) with read-only AttackingTarget_Troll (0x8F50000A, Balrog!)
    # so GoToPreferredAttackPosition (0x29300001) is restored (v56 stripped it together with CirclingTarget!).
    nz_planner = claim_orphan(0x83100003, "nazgul_shared_aggro")
    mg.clone_record_from(nz_planner, 0x83100004)
    drop_steps = {0x8F50000C, 0x31400000, 0x64C00000, 0x82900000}
    nz_steps = [
        0x8F50000A if s == 0x8F500013 else s
        for s in mg.get_array(0x83100004, 0x066F38D7)
        if s not in drop_steps
    ]
    assert 0x8F50000A in nz_steps and 0x8F500013 not in nz_steps
    assert len(nz_steps) >= 48
    assert mg.set_array(nz_planner, 0x066F38D7, nz_steps)

    # 4. Bind upgraded Perception, Balrog Alertness Profile (0x04800008, read-only!), ThreatPicker & clean Biped Planner
    for ct in nazgul_cts:
        assert mg.set_scalar(ct, 0x7F3C2CF5, nz_percep)
        assert mg.set_scalar(ct, 0xFF4D88B6, 0x04800008)  # Balrog Alertness (AtLeastOneRecognized, read-only!)
        assert mg.set_scalar(ct, 0x666EC69C, nz_tp)
        assert mg.set_scalar(ct, 0x3945DDB7, nz_planner)

    return {
        "nazgul_aggro_cts": len(nazgul_cts),
        "nazgul_percep": nz_percep,
        "nazgul_threat_picker": nz_tp,
        "nazgul_capt_rule": nz_tp_rule_capt,
    }


def patch_sisters_v49_ccp(mg: MutableGadb) -> dict[str, int]:
    """v49 BUG 1 FIX: Applied AFTER patch_suladan (so sul_ccp clone keeps frozen v48 12 rings!).
    Mirrors Balrog/OlogHai/Troll circle-ignoring flags onto Sisters' exclusive orphan 0x7F20000F
    so Sisters rush enemy Captains directly instead of idling in Nazgul_Far (Naz_Avoid/Bip_Idle/Bip_Taunt).
    Zero mutations to Balrog (read-only refs 0x4C10006F..71 and 0x3F700012!).
    """
    sis_ccp = claim_orphan(0x7F20000F, "sisters")
    assert mg.set_scalar(sis_ccp, 0x31E9983E, 1)  # True (matches Balrog/Olog/Troll circle-override!)
    assert mg.set_scalar(sis_ccp, 0x9078EB30, 0)  # False (stop waiting outside Captain circles!)
    assert mg.set_array(sis_ccp, 0x0B7DEBBB, [0x4C10006F, 0x4C100070, 0x4C100071])  # read-only Balrog close rings (250..1200cm)
    assert mg.set_array(sis_ccp, 0x25E7011B, [0x3F700012])  # read-only Balrog ring weights
    return {"sisters_v49_ccp_balrog_rings": 3}


def patch_v50_isildur_2pulse_and_nazgul_ccp(mg: MutableGadb) -> dict[str, int]:
    """v50:
    1. Isildur RaiseTheDead clean 2-pulse sequence:
       - Pulse 1 (0x133000DF @ t=0.20s, count=1 -> 0x70700213 -> 0x58F037ED -> orphan 0x6AC0004C [20k-25k]):
         Pure LETHAL AoE slam (0 head-explode, 0 friendly fire, 0 RaiseDead!) killing & dropping living enemies first!
         Aligns 0x70700213 flags (0xE0F6BDF4=True, 0x3D8A6C0F=1, 0x04B2797D=NONE) to SUL_09/SUL_23/WK_25f/BG_8d.
       - Pulse 2 (0x13300256 @ t=1.60s, count=1 -> 0x70700119):
         Pure RaiseDead (0 dmg, 0x4B301C78=NONE, 0x09FEF88A=False -> corpses ONLY, 0 standing living bugs!).
    2. Mirror Balrog/Olog/Troll circle-override (0x31E9983E=True, 0x9078EB30=False, 3 read-only Balrog close rings
       0x4C10006F..71 + weights 0x3F700012) onto WK (0x7F20002D), Isildur (0x7F200011), and Suladan (0x7F200015)!
       Note: 0xEC5589DE does NOT exist in Combat.CombatCircleParticipant.
       Applied AFTER patch_sisters_v49_ccp so balrog and sisters remain 100% LOCKED_OK vs v49!
    """
    NONE = 0xFFFFFFFF

    # 1. Isildur Pulse 1 (lethal kill-before-raise, NO head-explode, orphan dmg [20k-25k] keeps sword 0x6AC00109 intact!)
    is_raise_slam_fd = claim_orphan(0x6AC0004C, "isildur")
    mg.clone_record_from(is_raise_slam_fd, 0x6AC00109)
    assert mg.set_scalar(is_raise_slam_fd, 0xE53CF640, mg.append_vec2_atom(20000.0, 25000.0))
    assert mg.set_scalar(is_raise_slam_fd, 0xCC58BF85, 0)  # 0 friendly fire
    assert mg.set_scalar(0x93203435, 0x363AEA4F, is_raise_slam_fd)

    assert mg.set_scalar(0x133000DF, 0x1CF2DAB5, u32_int(1))
    assert mg.set_scalar(0x133000DF, 0xE6C32606, f32_word(0.20))
    assert mg.set_scalar(0x70700213, 0x4B301C78, 0x58F037ED)
    assert mg.set_scalar(0x70700213, 0xE0F6BDF4, 1)
    assert mg.set_scalar(0x70700213, 0x3D8A6C0F, u32_int(1))
    assert mg.set_scalar(0x70700213, 0x04B2797D, NONE)
    assert mg.set_scalar(0x70700213, 0x09FEF88A, 0)

    # 1b. Isildur Pulse 2 (corpses ONLY @ t=1.60s, 0 dmg!)
    assert mg.set_scalar(0x13300256, 0x1CF2DAB5, u32_int(1))
    assert mg.set_scalar(0x13300256, 0xE6C32606, f32_word(1.60))
    assert mg.set_scalar(0x70700119, 0x09FEF88A, 0)
    assert mg.set_scalar(0x70700119, 0x4B301C78, NONE)
    assert mg.set_scalar(0x70700119, 0xE0F6BDF4, 1)

    # 2. Balrog anti-circle Captain rush on WK (0x7F20002D), Suladan (0x7F200015), and Isildur (0x82279A03 -> read-only 0x7F20000F)!
    #    IMPORTANT: Do NOT mutate 0x7F200011 (BlackHand) because shared CombatCirclePolicy 0x70E00000 also reaches it
    #    from Sisters (caught by Blindagem 2.0!). Zero bytes mutated on 0x7F20000F or 0x7F200011 -> Sisters & Balrog LOCKED_OK!
    for owner, ccp_ref in (("witchking", 0x7F20002D), ("suladan", 0x7F200015)):
        claim_orphan(ccp_ref, owner)
        assert mg.set_scalar(ccp_ref, 0x31E9983E, 1)
        assert mg.set_scalar(ccp_ref, 0x9078EB30, 0)
        assert mg.set_array(ccp_ref, 0x0B7DEBBB, [0x4C10006F, 0x4C100070, 0x4C100071])
        assert mg.set_array(ccp_ref, 0x25E7011B, [0x3F700012])
    assert mg.set_scalar(0x21F00092, 0x82279A03, 0x7F20000F)  # read-only ref to identical Balrog-ring CCP (0 mutations!)

    return {
        "isildur_v50_raise_slam_fd": is_raise_slam_fd,
        "nazgul_v50_ccp_unlocked": 3,
    }


def patch_helm_hammerhand(mg: MutableGadb) -> dict[str, int]:
    """6th Boss: Helm Hammerhand (Nazgul_Hammerhand) v52.

    100% isolated from all 5 locked bosses (balrog, witchking, isildur, sisters, suladan):
      - All shared records (0x62D00003, 0x04800008, 0x5A400013, 0x7F20000F, 0x70E00000,
        0x571000D3, 0xA0D04A6D, 0x84904AB0, 0x8EB02C13, 0x21F00003, 0x4D00000F, 0x5300001F,
        0x53000005, 0x48A0000C, 0xA8E0013D, 0x6E400631, 0x53E00002, 0x6D201716, 0x6E40133E,
        0x18600081, 0x133000A4, 0x707001B4, 0x13300193, 0x707001A8, 0x13300125, 0x70700096)
        are strictly READ-ONLY.
      - Clones an exclusive ally-safe Drake (0x85100000 -> 0x21F00008 -> 3 cloned pools + 11
        cloned attacks + cloned ranged fireball projectile, ZERO Aligned_DamageAll, ZERO
        EnvIgnite_Fire, 40s KillSelf scoped strictly to AI_FellBeast 0x5BF00001).
      - Clones exclusive friendly Ghuls (PlayerFollower_Beast, 8 per cast, 40s timed remove).
      - Wires Helm's 5 native Hammer/NazHam moves (AOE 8.5m 18k-22k, Summon Drake+Ghuls,
        PullPlayer adapted for enemies 12k-15k, Close_F 14k-16k, Far_F 14k-16k).
      - Dual voice hooks (dx_Bl03_040_HelmCombat, 12 lines in vo_dlc_3.pck, 8/8 locales).
    """
    NONE = 0xFFFFFFFF

    # --- 1. Core Identity, Solid Body, BalrogNav, v47 Aggro & v50 Anti-Circle Rush (read-only!) ---
    helm_tree = 0x21F00090    # Combat.Tree:AI_Nazgul_Hammerhand
    helm_model = 0x851000CD   # Character.Models:Nazgul_Hammerhand
    helm_ct = 0x4020003B      # AI.CharacterTypes:Nazgul_Hammerhand
    helm_amb = 0x09B000A8     # AI.SpawnAmbientAIType:Nazgul_Hammerhand
    helm_inv = 0x48D00032     # Combat.InventorySetup:AI_Nazgul_Hammerhand
    helm_stats = 0x92B00034   # Combat.Stats:Nazgul_Hammerhand
    helm_tpl = 0x64800085     # AI.Template:Nazgul_Hammerhand

    assert mg.set_scalar(helm_tree, 0xACDEB7B3, helm_tpl)
    assert mg.set_scalar(helm_tree, 0x745C1217, 1)           # CanBecomeFactionMember = True
    assert mg.set_scalar(helm_tree, 0xB515B665, 0x2F500000)  # Combat.XPSetup:Orc
    assert mg.set_scalar(helm_tree, 0xC65536F9, 0x35200114)  # Assault_Capture_Off_Rate
    assert mg.set_scalar(helm_tree, 0xCA514967, 0x35200234)  # Assault_Capture_Def_Rate
    assert mg.set_scalar(helm_tree, 0x8A12B740, NONE)        # Remove WraithGhost VisionModeFXSetup
    if mg.has_field(helm_tree, 0x1DB8A6C2):
        assert mg.set_array(helm_tree, 0x1DB8A6C2, [])       # Clear AI_Nazgul_Ambient
    # Read-only refs to proven Balrog-ring CCP (0x7F20000F) & policy (0x70E00000) -> 0 mutations!
    assert mg.set_scalar(helm_tree, 0x30C0534A, 0x70E00000)
    assert mg.set_scalar(helm_tree, 0x82279A03, 0x7F20000F)

    assert mg.set_scalar(helm_model, 0x588838FB, NONE)        # Remove BorderMember NavMarker override
    assert mg.set_scalar(helm_model, 0x01E953C1, 0x04E00004)  # StateEffects:LegendaryTrollFX
    assert mg.set_scalar(helm_model, 0x2017AF01, 0x881001A6)  # NavMarkerType:BalrogNav
    assert mg.set_scalar(helm_model, 0x8731DD42, 0x47700000)  # PossibleActionSettings:Monsters

    # v47 proactive aggro (strictly read-only refs to nazgul_shared_aggro & Balrog alertness!)
    assert mg.set_scalar(helm_ct, 0x7F3C2CF5, 0x62D00003)
    assert mg.set_scalar(helm_ct, 0x7E402290, 0x31700004)
    assert mg.set_scalar(helm_ct, 0xFF4D88B6, 0x04800008)
    assert mg.set_scalar(helm_ct, 0xC5614F4E, 0xA0A00010)
    assert mg.set_scalar(helm_ct, 0x0E2A6ADD, 0x1C200003)
    assert mg.set_scalar(helm_ct, 0x666EC69C, 0x5A400013)
    assert mg.set_scalar(helm_ct, 0x3945DDB7, 0x83100003)  # v56: clean biped planner (no CirclingTarget!)
    assert mg.set_scalar(helm_ct, 0x8EC536BC, 0x64A0000B)  # PlayerFollower
    assert mg.set_scalar(helm_ct, 0xCC2E3F45, 0x64A00024)  # WraithInfight
    assert mg.set_scalar(helm_ct, 0xC2F8DFB5, 0x64A00025)  # Branded
    if mg.has_field(helm_ct, 0x40B5D178):
        assert mg.set_scalar(helm_ct, 0x40B5D178, 1)
    if mg.has_field(helm_amb, 0x70BA7779):
        assert mg.set_scalar(helm_amb, 0x70BA7779, 1)

    # Preload Hammerhand (0x1170008D), Fellbeast (0x11700011), Goblin (0x11700079) into all 27 NPCBundleLists
    wk_bundle_lists = (
        0x84200065, 0x84200084, 0x8420007E, 0x8420004E, 0x84200053, 0x84200075,
        0x84200078, 0x84200002, 0x8420006A, 0x84200070, 0x84200017, 0x84200048,
        0x84200047, 0x84200046, 0x8420005B, 0x84200039, 0x84200006, 0x84200010,
        0x84200072, 0x84200056, 0x84200069, 0x84200037, 0x84200083, 0x84200003,
        0x8420005F, 0x84200063, 0x84200041,
    )
    bundles_added = {0x1170008D: 0, 0x11700011: 0, 0x11700079: 0}
    for bl_ref in wk_bundle_lists:
        bl_bundles = mg.get_array(bl_ref, 0x7AB8B862)
        changed = False
        for req_b in (0x1170008D, 0x11700011, 0x11700079):
            if req_b not in bl_bundles:
                bl_bundles.append(req_b)
                bundles_added[req_b] += 1
                changed = True
        if changed:
            assert mg.set_array(bl_ref, 0x7AB8B862, bl_bundles)

    # --- 2. 50,000 HP, Clean Inventory (remove I_Am_Nazgul_Hammerhand, keep I_Am_Nazgul_Any) & Clean Stats ---
    inv_items = [it for it in mg.get_array(helm_inv, 0x4877A6C8) if it != 0x6E401065]
    assert 0x6E401578 in inv_items  # Nazgul_1HB_WarHammer
    assert 0x6E400484 in inv_items  # I_Am_Nazgul_Any (kept, matches WK/IS/SUL!)
    for extra_item in (
        0x6E400AB9,  # Unbreakable
        0x6E40097F,  # EventItem_I_Am_Enraged
        0x6E400AD5,  # Item_Quirk_RunsFast
        0x6E4003D7,  # Buddy_Command_SetRunSpeed
    ):
        if extra_item not in inv_items:
            inv_items.append(extra_item)
    assert mg.set_array(helm_inv, 0x4877A6C8, inv_items)
    if mg.has_field(helm_inv, 0x84385676):
        hidden_items = [x for x in mg.get_array(helm_inv, 0x84385676) if x != 0x6E4008B0]
        assert mg.set_array(helm_inv, 0x84385676, hidden_items)
    assert mg.set_array(helm_inv, 0x1BD8EBAB, [0x6E4009AF])
    assert mg.set_array(helm_inv, 0x9223DAD4, [0x6E4009AF])

    # Exclusive BaseHealth_AI_Hammerhand (1 xref: 0x48D00032): 6,000 -> 50,000 HP
    assert mg.set_scalar(0x326000B5, 0xBDD44FBB, f32_word(50000.0))

    # Drop TakeDamage_HoldB, ZeroDmg_LowHealth, Immune_GhulsOrcs (0x7820026F), ExtraDamageEverything
    stat_structs = [
        x for x in mg.get_array(helm_stats, 0x446E1134)
        if x not in (0x3F900085, 0x3F900086, 0x3F900087, 0x3F90008A)
    ]
    assert len(stat_structs) == 5, f"Unexpected Helm stats: {[hex(x) for x in stat_structs]}"
    assert mg.set_array(helm_stats, 0x446E1134, stat_structs)

    # --- 3. Exclusive Orphan CTLs & Damage Formulas (0 friendly fire!) ---
    helm_aoe_ctl = claim_orphan(0x57100013, "helm")
    # v54: Exclude BoG, AI_Nazgul, AI_Balrog + the 10 story/Carnan friendly types (keep enemy Orcs/Ologs/Beasts!)
    helm_excl_cts = {
        0x5BF000A4, 0x5BF0004E, 0x5BF00063,  # BoG, AI_Nazgul, AI_Balrog
        0x5BF00011, 0x5BF00016, 0x5BF0001F, 0x5BF00028, 0x5BF0004F,
        0x5BF00057, 0x5BF0005B, 0x5BF00071, 0x5BF000AE, 0x5BF000B6,
    }
    enemy_types_35 = [
        t for t in mg.get_array(0x57100127, 0x014BA459)
        if t not in helm_excl_cts
    ]
    for extra_olog in (0x5BF0009E, 0x5BF000A7, 0x5BF000B9):
        if extra_olog not in enemy_types_35:
            enemy_types_35.append(extra_olog)
    assert len(enemy_types_35) == 35
    assert mg.set_array(helm_aoe_ctl, 0x014BA459, enemy_types_35)

    helm_drake_kill_ctl = claim_orphan(0x57100014, "helm")
    assert mg.set_array(helm_drake_kill_ctl, 0x014BA459, [0x5BF00001])  # AI_FellBeast only!

    def make_flat_dmg(dst_ref: int, lo: float, hi: float) -> int:
        claim_orphan(dst_ref, "helm")
        mg.clone_record_from(dst_ref, 0x6AC00010)
        assert mg.set_scalar(dst_ref, 0xE53CF640, mg.append_vec2_atom(lo, hi))
        if mg.has_field(dst_ref, 0xCC58BF85):
            assert mg.set_scalar(dst_ref, 0xCC58BF85, 0)
        if mg.has_field(dst_ref, 0xC016C081):
            assert mg.set_array(dst_ref, 0xC016C081, [])
        return dst_ref

    helm_melee_dmg = make_flat_dmg(0x6AC00000, 14000.0, 16000.0)
    helm_aoe_dmg   = make_flat_dmg(0x6AC00044, 18000.0, 22000.0)
    helm_pull_dmg  = make_flat_dmg(0x6AC0004D, 12000.0, 15000.0)

    helm_drake_dmg = claim_orphan(0x6AC00058, "helm")
    mg.clone_record_from(helm_drake_dmg, 0x6AC00126)  # Drake breath formula (read-only child nodes)
    if mg.has_field(helm_drake_dmg, 0xCC58BF85):
        assert mg.set_scalar(helm_drake_dmg, 0xCC58BF85, 0)  # PlayerCanTakeDamageFromAllies = False

    # --- 4. Exclusive Orphan Cooldowns & CombatStatValueOption Atoms ---
    made_opts: dict[int, float] = {}

    def make_opt(opt_ref: int, seconds: float) -> int:
        if opt_ref not in made_opts:
            claim_orphan(opt_ref, "helm")
            mg.clone_record_from(opt_ref, 0x6D20130B)
            assert mg.set_scalar(opt_ref, 0x0A9F2D31, f32_word(seconds))
            made_opts[opt_ref] = seconds
        else:
            assert made_opts[opt_ref] == seconds
        return opt_ref

    def make_cd(cd_ref: int, opt_ref: int, pred_ref: int | None, seconds: float) -> tuple[int, int | None]:
        claim_orphan(cd_ref, "helm")
        mg.clone_record_from(cd_ref, 0x9960001F)
        opt = make_opt(opt_ref, seconds)
        assert mg.set_scalar(cd_ref, 0x31B676AF, mg.append_vec2_atom(seconds, seconds))
        assert mg.set_array(cd_ref, 0xE3B6584F, [opt])
        assert mg.set_array(cd_ref, 0x120223E1, [opt])
        if pred_ref is not None:
            claim_orphan(pred_ref, "helm")
            mg.clone_record_from(pred_ref, 0x20E00041)
            assert mg.set_scalar(pred_ref, 0x716240D3, cd_ref)
        return cd_ref, pred_ref

    cd_aoe, cd_p_aoe       = make_cd(0x9960003E, 0x6D200137, 0x20E00075, 5.5)
    cd_summon, cd_p_summon = make_cd(0x99600042, 0x6D20073B, 0x20E00078, 25.0)
    cd_pull, cd_p_pull     = make_cd(0x99600046, 0x6D200866, 0x20E0007C, 7.0)
    cd_close, cd_p_close   = make_cd(0x9960004A, 0x6D20098A, 0x20E0007F, 1.5)
    cd_far, cd_p_far       = make_cd(0x9960004D, 0x6D20098A, 0x20E00080, 1.5)
    cd_drake_int, _        = make_cd(0x99600053, 0x6D20073B, None, 25.0)
    cd_ghul_int, _         = make_cd(0x99600056, 0x6D20126F, None, 25.0)
    opt_one = make_opt(0x6D201289, 1.0)

    # Exclusive Drake fireball ranged cooldown [0.5, 1.8]s (does NOT touch shared 0x99600133!)
    opt_drk_fb_min = make_opt(0x6D200181, 0.5)
    opt_drk_fb_max = make_opt(0x6D2001FD, 1.8)
    cd_drk_fb = claim_orphan(0x9960005B, "helm")
    mg.clone_record_from(cd_drk_fb, 0x9960001F)
    assert mg.set_scalar(cd_drk_fb, 0x31B676AF, mg.append_vec2_atom(0.5, 1.8))
    assert mg.set_array(cd_drk_fb, 0xE3B6584F, [opt_drk_fb_min])
    assert mg.set_array(cd_drk_fb, 0x120223E1, [opt_drk_fb_max])
    cd_p_drk_fb = claim_orphan(0x20E00083, "helm")
    mg.clone_record_from(cd_p_drk_fb, 0x20E00041)
    assert mg.set_scalar(cd_p_drk_fb, 0x716240D3, cd_drk_fb)

    # Shared read-only ally-safe predicates
    p_excl_player     = 0x0430001C
    p_excl_balrog     = 0x0430000D
    p_excl_nazgul     = 0x0430002B
    p_not_follower    = 0x90E0000F
    p_is_alive        = 0x03F00001
    p_normal_stun     = 0x38000019
    p_chars_no_player = 0x98C00058
    ally_safe_preds = [
        p_excl_player, p_excl_nazgul, p_excl_balrog, p_not_follower, p_is_alive, p_chars_no_player
    ]
    cat_curse        = 0x0C900782
    cat_knockdown    = 0x0C9005E2
    cat_impact_force = 0x0C90080E

    def get_single_subs(atk_ref: int) -> tuple[int, int, int, int, int]:
        def one(h: int) -> int:
            arr = [x for x in mg.get_array(atk_ref, h) if x != NONE]
            assert len(arr) == 1, f"Expected 1 sub on 0x{atk_ref:08X} field 0x{h:08X}, got {arr}"
            return arr[0]
        return (one(0x8A2BA672), one(0xA7FE524E), one(0xF6BB663F), one(0xF5F56F2A), one(0x96078A9A))

    def clone_attack_full(src_atk: int, dst_atk: int) -> tuple[int, int, int, int, int]:
        claim_orphan(dst_atk, "helm")
        s_ad, s_anim, s_pred, s_post, s_ai = get_single_subs(src_atk)
        d_ad, d_anim, d_pred, d_post, d_ai = get_single_subs(dst_atk)
        mg.clone_record_from(dst_atk, src_atk)
        mg.clone_record_from(d_ad, s_ad)
        mg.clone_record_from(d_anim, s_anim)
        mg.clone_record_from(d_pred, s_pred)
        mg.clone_record_from(d_post, s_post)
        mg.clone_record_from(d_ai, s_ai)
        assert mg.set_array(dst_atk, 0x8A2BA672, [d_ad])
        assert mg.set_array(dst_atk, 0xA7FE524E, [d_anim])
        assert mg.set_array(dst_atk, 0xF6BB663F, [d_pred])
        assert mg.set_array(dst_atk, 0xF5F56F2A, [d_post])
        assert mg.set_array(dst_atk, 0x96078A9A, [d_ai])
        return d_ad, d_anim, d_pred, d_post, d_ai

    # --- 5. Cloned Ally-Safe Drake (0x85100000 -> 0x21F00008 -> 3 pools + 11 attacks + fireball proj!) ---
    drk_fb_atk_ad, *_ = clone_attack_full(0x58F026F6, 0x58F005F0)
    assert mg.set_scalar(drk_fb_atk_ad, 0x5921EC7F, NONE)
    assert mg.set_scalar(drk_fb_atk_ad, 0x363AEA4F, helm_drake_dmg)
    if mg.has_field(drk_fb_atk_ad, 0x586F0DF3):
        assert mg.set_scalar(drk_fb_atk_ad, 0x586F0DF3, NONE)
    assert mg.set_array(0x58F005F0, 0xBABC0C3C, ally_safe_preds)

    drk_fb_tick = claim_orphan(0x70700127, "helm")
    mg.clone_record_from(drk_fb_tick, 0x707001B4)
    assert mg.set_scalar(drk_fb_tick, 0x4B301C78, 0x58F005F0)
    # v53 fix: 0x707001B4 has count=0 on 0xDD4EA5F7; set_scalar previously left it [] and wrote 0xE44C8883!
    assert mg.set_array(drk_fb_tick, 0xDD4EA5F7, [helm_aoe_ctl])
    assert mg.set_scalar(drk_fb_tick, 0xE44C8883, NONE)
    assert mg.set_array(drk_fb_tick, 0xF15EA6B9, [0x57100050, 0x57100172, 0x571000D3, 0x571000F9])

    drk_fb_aoe = claim_orphan(0x1330001D, "helm")
    mg.clone_record_from(drk_fb_aoe, 0x133000A4)
    assert mg.set_scalar(drk_fb_aoe, 0x667502E3, NONE)
    assert mg.set_array(drk_fb_aoe, 0x9DB2AEF5, [drk_fb_tick])  # NO EnvIgnite_Fire!

    drk_fb_data = claim_orphan(0x1860003B, "helm")
    mg.clone_record_from(drk_fb_data, 0x18600081)
    assert mg.set_scalar(drk_fb_data, 0x9F66361C, drk_fb_aoe)
    if mg.has_field(drk_fb_data, 0x585349CB):
        assert mg.set_scalar(drk_fb_data, 0x585349CB, drk_fb_aoe)
    if mg.has_field(drk_fb_data, 0x012DF70F):
        assert mg.set_scalar(drk_fb_data, 0x012DF70F, NONE)  # No mid-air Aligned_DamageAll explosion!

    drk_fb_item = claim_orphan(0x6E40000F, "helm")
    mg.clone_record_from(drk_fb_item, 0x6E40133E)
    assert mg.set_scalar(drk_fb_item, 0x328CA2CD, drk_fb_data)

    def sanitize_drake_atk(src_atk: int, dst_atk: int, replace_proj: bool) -> int:
        d_ad, *_ = clone_attack_full(src_atk, dst_atk)
        if mg.has_field(d_ad, 0x5921EC7F):
            assert mg.set_scalar(d_ad, 0x5921EC7F, NONE)
        if mg.has_field(d_ad, 0x363AEA4F) and mg.get_scalar(d_ad, 0x363AEA4F) == 0x6AC00126:
            assert mg.set_scalar(d_ad, 0x363AEA4F, helm_drake_dmg)
        if replace_proj and mg.has_field(d_ad, 0xB1B44A0F):
            assert mg.set_scalar(d_ad, 0xB1B44A0F, drk_fb_item)
        cur_p = [x for x in mg.get_array(dst_atk, 0xBABC0C3C) if x != NONE] if mg.has_field(dst_atk, 0xBABC0C3C) else []
        for gp in (p_excl_player, p_excl_nazgul, p_excl_balrog, p_not_follower):
            if gp not in cur_p:
                cur_p.append(gp)
        assert mg.set_array(dst_atk, 0xBABC0C3C, cur_p)
        return dst_atk

    # Pool 1: OnGround_Attacks (5 attacks + 4 taunts read-only)
    drk_onground_atks = [
        sanitize_drake_atk(0x58F0242C, 0x58F0034B, False),
        sanitize_drake_atk(0x58F0242D, 0x58F003AC, False),
        sanitize_drake_atk(0x58F0242E, 0x58F00454, False),
        sanitize_drake_atk(0x58F0242F, 0x58F004D2, False),
        sanitize_drake_atk(0x58F03AD8, 0x58F004DF, False),
        0x58F03AFB, 0x58F03AFC, 0x58F03AFD, 0x58F03AFE,
    ]
    drk_p_onground = claim_orphan(0x52C0003A, "helm")
    drk_n_onground = claim_orphan(0x1420003F, "helm")
    mg.clone_record_from(drk_p_onground, 0x52C003B1)
    mg.clone_record_from(drk_n_onground, 0x14200391)
    assert mg.set_array(drk_p_onground, 0xE9B632DB, drk_onground_atks)
    assert mg.set_array(drk_n_onground, 0xE6A2E99F, [drk_p_onground])

    # Pool 2: FlyBy (4 attacks + 1 FlyBy_Air read-only)
    drk_flyby_atks = [
        sanitize_drake_atk(0x58F02264, 0x58F00516, False),
        sanitize_drake_atk(0x58F02268, 0x58F0059B, False),
        sanitize_drake_atk(0x58F0226C, 0x58F0059C, False),
        sanitize_drake_atk(0x58F02276, 0x58F005B0, False),
        0x58F01FB3,
    ]
    drk_p_flyby = claim_orphan(0x52C00040, "helm")
    drk_n_flyby = claim_orphan(0x14200040, "helm")
    mg.clone_record_from(drk_p_flyby, 0x52C0025F)
    mg.clone_record_from(drk_n_flyby, 0x1420024E)
    assert mg.set_array(drk_p_flyby, 0xE9B632DB, drk_flyby_atks)
    assert mg.set_array(drk_n_flyby, 0xE6A2E99F, [drk_p_flyby])

    # Pool 3: RangedAttack (2 fireball attacks -> cloned ally-safe projectile!)
    drk_ranged_atks = [
        sanitize_drake_atk(0x58F0374B, 0x58F005B6, True),
        sanitize_drake_atk(0x58F01F83, 0x58F005C8, True),
    ]
    # v53: Boost cloned Drake fireball rain frequency ONLY on our clone (0x58F005B6; 0x99600133 untouched!)
    drk_fb_preds = [cd_p_drk_fb if p == 0x20E000AB else p for p in mg.get_array(0x58F005B6, 0xBABC0C3C)]
    assert cd_p_drk_fb in drk_fb_preds and 0x20E000AB not in drk_fb_preds
    assert mg.set_array(0x58F005B6, 0xBABC0C3C, drk_fb_preds)
    assert mg.set_array(0x9320256D, 0x2083AC7A, [cd_drk_fb])
    assert mg.set_scalar(0x2C900C52, 0xFBCFE68D, u32_int(200))  # weight 50 -> 200
    drk_p_ranged = claim_orphan(0x52C00042, "helm")
    drk_n_ranged = claim_orphan(0x14200071, "helm")
    mg.clone_record_from(drk_p_ranged, 0x52C00521)
    mg.clone_record_from(drk_n_ranged, 0x142004D2)
    assert mg.set_array(drk_p_ranged, 0xE9B632DB, drk_ranged_atks)
    assert mg.set_array(drk_n_ranged, 0xE6A2E99F, [drk_p_ranged])

    # Drake Combat.Tree / Model / Template / Ambient clones
    drk_tree = claim_orphan(0x21F00008, "helm")
    mg.clone_record_from(drk_tree, 0x21F00003)
    node_repl = {
        0x14200391: drk_n_onground,
        0x1420024E: drk_n_flyby,
        0x142004D2: drk_n_ranged,
    }
    drk_nodes = [node_repl.get(n, n) for n in mg.get_array(drk_tree, 0xC016C081)]
    assert drk_n_onground in drk_nodes and drk_n_flyby in drk_nodes and drk_n_ranged in drk_nodes
    assert mg.set_array(drk_tree, 0xC016C081, drk_nodes)

    # v55: Exclusive Drake AI.CharacterTypes clone (0x40200014, 0 xrefs, dc=62) defaulted to PlayerFollower_Beast
    # so even direct ambient spawns via QueueAmbientSpawn @ 0x1A913E0 are ally-safe from frame 0!
    drk_ct = claim_orphan(0x40200014, "helm")
    mg.clone_record_from(drk_ct, 0x4020001D)  # FellBeast_Tame
    assert mg.set_scalar(drk_ct, 0x667502E3, 0x64A0000D)  # PlayerFollower_Beast

    drk_model = claim_orphan(0x85100000, "helm")
    mg.clone_record_from(drk_model, 0x85100052)
    assert mg.set_scalar(drk_model, 0x55ED7AB2, drk_tree)
    assert mg.set_scalar(drk_model, 0x64A6C5C3, drk_ct)
    assert mg.set_scalar(drk_model, 0x2017AF01, 0x881000C0)  # v56: Blue Fellbeast_Summon NavMarker!

    drk_tpl = claim_orphan(0x64800001, "helm")
    mg.clone_record_from(drk_tpl, 0x64800037)
    assert mg.set_scalar(drk_tpl, 0xB32EA6F8, drk_model)

    drk_amb_ent = claim_orphan(0x61D0017D, "helm")
    mg.clone_record_from(drk_amb_ent, 0x61D00038)
    assert mg.set_scalar(drk_amb_ent, 0xE8A2CCF2, drk_tpl)

    drk_amb = claim_orphan(0x09B00000, "helm")
    mg.clone_record_from(drk_amb, 0x09B000BD)
    assert mg.set_array(drk_amb, 0x31775628, [drk_amb_ent])
    # v58: Mirror vanilla FellBeast_Branded (0x09B0003B) branded spawn flag!
    assert mg.set_scalar(drk_amb, 0xC19F1F81, 1)

    # Drake 40s KillSelf + Buff (BuddyFollower_Beast, NO CrawlFromGround!) + Item + SummonData + NPCSummon
    drk_kill_ad, *_ = clone_attack_full(0x58F0120A, 0x58F005EF)
    assert mg.set_scalar(drk_kill_ad, 0x5921EC7F, NONE)

    drk_kill_tick = claim_orphan(0x707000C6, "helm")
    mg.clone_record_from(drk_kill_tick, 0x70700132)
    assert mg.set_scalar(drk_kill_tick, 0xDD4EA5F7, helm_drake_kill_ctl)
    assert mg.set_scalar(drk_kill_tick, 0x4B301C78, 0x58F005EF)

    drk_kill_aoe = claim_orphan(0x1330001F, "helm")
    mg.clone_record_from(drk_kill_aoe, 0x133000F5)
    assert mg.set_scalar(drk_kill_aoe, 0x667502E3, NONE)
    assert mg.set_scalar(drk_kill_aoe, 0xE6C32606, f32_word(40.0))
    assert mg.set_array(drk_kill_aoe, 0x9DB2AEF5, [NONE, drk_kill_tick])

    drk_buff = claim_orphan(0xA8E00007, "helm")
    mg.clone_record_from(drk_buff, 0xA8E0013D)
    assert mg.set_scalar(drk_buff, 0x5921EC7F, 0x64A0000D)  # v57: PlayerFollower_Beast (matches blue Ghuls!)
    assert mg.set_scalar(drk_buff, 0x01E49FD2, NONE)        # NO CrawlFromGround!
    assert mg.set_scalar(drk_buff, 0x098457EC, drk_kill_aoe)

    drk_item = claim_orphan(0x6E40000A, "helm")
    mg.clone_record_from(drk_item, 0x6E400631)
    assert mg.set_scalar(drk_item, 0xC48DA4A5, 0x53E00002)  # 40.0s timed remove (read-only)
    assert mg.set_scalar(drk_item, 0x3827B934, drk_buff)

    drk_sdata = claim_orphan(0x48A00006, "helm")
    # v57: Clone directly from PC_Summon_Fellbeast (0x48A0000D) to inherit AI.BandType (0x14B00005),
    # Tags ['ExtraSummonDrake', 'PlayerSummonedDismissable'], and TPSettings (0xAA400016),
    # while unifying alignment to PlayerFollower_Beast (0x64A0000D, same as blue Ghuls)!
    mg.clone_record_from(drk_sdata, 0x48A0000D)
    assert mg.set_array(drk_sdata, 0x595DA54C, [drk_item, 0x6E4005A8, 0x6E400E09, 0x6E4009AF])
    assert mg.set_scalar(drk_sdata, 0xA5C7D015, 0x881000C0)  # Interface.NavMarkerType:Fellbeast_Summon
    assert mg.set_scalar(drk_sdata, 0x667502E3, 0x64A0000D)  # v57: PlayerFollower_Beast
    assert mg.set_scalar(drk_sdata, 0xC6D2D7A1, NONE)        # no manual dismiss script
    assert mg.set_scalar(drk_sdata, 0xF9079421, NONE)        # no Talion summon SFX
    if mg.has_field(drk_sdata, 0x2296AF6D):
        assert mg.set_scalar(drk_sdata, 0x2296AF6D, 0x8A400025)

    drk_summon = claim_orphan(0x53000014, "helm")
    mg.clone_record_from(drk_summon, 0x5300001F)
    assert mg.set_scalar(drk_summon, 0xAD50FEFD, drk_amb)
    assert mg.set_array(drk_summon, 0xEFFB4687, [opt_one])  # 1.0 Drake per cast
    # v53: Read-only PC_Summon_Fellbeast TP (0x54D00038): [0, 2000, 0], FellBeast_Flying, Ambush=False (0x54D00050 untouched!)
    assert mg.set_array(drk_summon, 0xBC78A576, [0x54D00038])
    assert mg.set_scalar(drk_summon, 0x6CBF72C3, drk_sdata)
    assert mg.set_scalar(drk_summon, 0xCC01C33A, cd_drake_int)  # 25.0s internal CD

    # Friendly Ghuls (PlayerFollower_Beast, 8.0 per cast, 25s CD, 40s timed remove, ground TP w/ Ambush=False!)
    ghul_buff = claim_orphan(0xA8E00008, "helm")
    mg.clone_record_from(ghul_buff, 0xA8E0013D)
    assert mg.set_scalar(ghul_buff, 0x5921EC7F, 0x64A0000D)  # PlayerFollower_Beast
    assert mg.set_scalar(ghul_buff, 0x098457EC, 0x133000F5)  # Goblin-only KillSelf (read-only)

    ghul_item = claim_orphan(0x6E40000E, "helm")
    mg.clone_record_from(ghul_item, 0x6E400631)
    assert mg.set_scalar(ghul_item, 0xC48DA4A5, 0x53E00002)  # 40.0s timed remove (read-only)
    assert mg.set_scalar(ghul_item, 0x3827B934, ghul_buff)

    ghul_sdata = claim_orphan(0x48A00004, "helm")
    mg.clone_record_from(ghul_sdata, 0x48A0000C)
    # v56: Add FactionPlayerFollower (0x6E4009AF) + Buddy_Summoned_Beast (0x6E4005A8) + blue Followers marker!
    assert mg.set_array(ghul_sdata, 0x595DA54C, [ghul_item, 0x6E4009AF, 0x6E4005A8])
    assert mg.set_scalar(ghul_sdata, 0xA5C7D015, 0x8810002C)  # Interface.NavMarkerType:Followers
    assert mg.set_scalar(ghul_sdata, 0x667502E3, 0x64A0000D)  # PlayerFollower_Beast

    ghul_tp = claim_orphan(0x54D0006F, "helm")
    mg.clone_record_from(ghul_tp, 0x54D00019)  # [0, 0, 1000], PathSystem.QueryProfiles:Default (ground!)
    assert mg.set_scalar(ghul_tp, 0x32E38C42, 0)  # AffectedByAmbushVolumes = False (0x54D00019 untouched!)

    ghul_summon = claim_orphan(0x5300000E, "helm")
    mg.clone_record_from(ghul_summon, 0x53000005)
    assert mg.set_array(ghul_summon, 0xBC78A576, [ghul_tp])
    assert mg.set_scalar(ghul_summon, 0x6CBF72C3, ghul_sdata)
    assert mg.set_scalar(ghul_summon, 0xCC01C33A, cd_ghul_int)  # 25.0s internal CD

    # v55: Restore friendly Ghuls alongside Drake in 0x4D000004 (plus CaptainForms v0.8.7 spawns 1 allied Drake
    # directly via QueueAmbientSpawn @ 0x1A913E0 on Hammerhand_Summon_Goblins if no friendly Drake is live!)
    assert mg.set_array(0x4D000004, 0x83DC5E3A, [ghul_summon, drk_summon])

    # --- 6. Helm's 5 Native Hammer/NazHam Moves ---
    def make_dist_pred(pred_ref: int, dist_ref: int) -> int:
        claim_orphan(pred_ref, "helm")
        mg.clone_record_from(pred_ref, 0x13600017)
        assert mg.set_scalar(pred_ref, 0xC90B117D, dist_ref)
        return pred_ref

    # Pick closest read-only Combat.Distance for Pull (~5-18m), else fallback to 0xA6600150 (0-19m)
    pull_dist_rec = 0xA6600150
    for row_ref, _rn in mg.find_records("", "Combat.Distance"):
        try:
            dv_off = mg.get_scalar(row_ref, 0xC90B117D)
            # check pool vec2 safely via fg raw/extra_pool
            if dv_off < mg.fg.pool_size:
                a, b = struct.unpack_from("<2f", mg.fg.raw, mg.fg.string_base + dv_off)
                if 400.0 <= a <= 600.0 and 1600.0 <= b <= 2000.0:
                    pull_dist_rec = row_ref
                    break
        except Exception:
            pass

    d_close = make_dist_pred(0x1360001D, 0xA66000A2)   # [0, 400] (0-4m)
    d_far   = make_dist_pred(0x1360001E, 0xA6600088)   # [300, 800] (3-8m, matches 9m lunge!)
    d_aoe   = make_dist_pred(0x1360002B, 0xA6600038)   # [0, 500] (0-5m, matches vanilla AI_Hammerhand_Summon_Close_AOE!)
    d_pull  = make_dist_pred(0x13600036, pull_dist_rec)

    end_str = mg.append_string_atom("End")

    # Move #1: NazHam_AOE (0x58F02217) -> cloned 0x1330001C -> cloned 0x70700092 (8.5m, 18k-22k, hh_aoe.fxp)
    # v54: Align tick 1:1 with proven Witch-king/Suladan pattern (0x3D8A6C0F=1, clean [helm_aoe_ctl],
    # preds=[], cats=[Curse, KnockDown, ImpactByForce], 0x339E3AF3=None, Heavy_DownToUp)!
    helm_aoe_tick = claim_orphan(0x70700092, "helm")
    mg.clone_record_from(helm_aoe_tick, 0x70700096)
    assert mg.set_scalar(helm_aoe_tick, 0x4FC25CAA, f32_word(850.0))
    assert mg.set_scalar(helm_aoe_tick, 0x9B056413, f32_word(180.0))
    assert mg.set_scalar(helm_aoe_tick, 0xE0F6BDF4, 1)
    assert mg.set_scalar(helm_aoe_tick, 0x3D8A6C0F, 1)
    assert mg.set_array(helm_aoe_tick, 0xDD4EA5F7, [helm_aoe_ctl])
    assert mg.set_array(helm_aoe_tick, 0xF15EA6B9, [0x57100050, 0x57100172, 0x571000D3, 0x571000F9])
    assert mg.set_scalar(helm_aoe_tick, 0x4B301C78, 0x58F00DA6)

    helm_aoe = claim_orphan(0x1330001C, "helm")
    mg.clone_record_from(helm_aoe, 0x13300125)
    assert mg.set_scalar(helm_aoe, 0x667502E3, NONE)
    assert mg.set_array(helm_aoe, 0x9DB2AEF5, [helm_aoe_tick])

    assert mg.set_array(0x58F00DA6, 0xBABC0C3C, [])
    assert mg.set_array(0x58F00DA6, 0x9E5ECDBE, [cat_curse, cat_knockdown, cat_impact_force])
    assert mg.set_scalar(0x932002E3, 0x5921EC7F, NONE)
    assert mg.set_scalar(0x932002E3, 0x363AEA4F, helm_aoe_dmg)
    assert mg.set_scalar(0x932002E3, 0xE1F66389, f32_word(180.0))
    assert mg.set_scalar(0x932002E3, 0x339E3AF3, NONE)
    assert mg.set_scalar(0x932002E3, 0x6B38026F, 0x9DF0046D)  # Heavy_DownToUp
    assert mg.set_scalar(0x932002E3, 0xFEA2AD29, 0x9DF0046D)
    assert mg.set_scalar(0x932002E3, 0x0BDB39C4, 0x9DF0046D)

    assert mg.set_scalar(0x0890416A, 0x9417041B, mg.append_vec2_atom(1.15, 1.15))
    assert mg.set_scalar(0x2C903F3F, 0xFBCFE68D, u32_int(300))
    assert mg.set_array(0x58F02217, 0xBABC0C3C, ally_safe_preds + [p_normal_stun, cd_p_aoe, d_aoe])
    assert mg.set_array(0x58F02217, 0x9E5ECDBE, [0x0C90052D, cat_curse, cat_knockdown, cat_impact_force])
    assert mg.set_scalar(0x93200FE1, 0x000D18EF, helm_aoe)
    assert mg.set_scalar(0x93200FE1, 0x37C8E38C, end_str)
    if mg.has_field(0x93200FE1, 0x2083AC7A):
        assert mg.set_array(0x93200FE1, 0x2083AC7A, [cd_aoe])

    # Move #2: NazHam_SummonGhul (0x58F02B79) -> Drake (1) + Ghuls (8), 1.5x, wt 500, CD 25s
    assert mg.set_scalar(0x089032C0, 0x9417041B, mg.append_vec2_atom(1.5, 1.5))
    assert mg.set_scalar(0x2C900818, 0xFBCFE68D, u32_int(500))
    assert mg.set_array(0x58F02B79, 0xBABC0C3C, ally_safe_preds + [p_normal_stun, cd_p_summon])
    assert mg.set_scalar(0x93200137, 0x0CB7F208, mg.append_vec2_atom(0.0, 2000.0))
    if mg.has_field(0x93200137, 0x2083AC7A):
        assert mg.set_array(0x93200137, 0x2083AC7A, [cd_summon])

    # Move #3: NazHam_Ranged_PullPlayer (0x58F00547) -> enemy pull 12k-15k, 0 Player locks, cloned AOE/Tick!
    helm_pull_tick = claim_orphan(0x70700088, "helm")
    mg.clone_record_from(helm_pull_tick, 0x707001A8)
    assert mg.set_scalar(helm_pull_tick, 0xDD4EA5F7, helm_aoe_ctl)
    assert mg.set_scalar(helm_pull_tick, 0x4FC25CAA, f32_word(1800.0))
    assert mg.set_array(helm_pull_tick, 0xF15EA6B9, [0x57100050, 0x57100172, 0x571000D3, 0x571000F9])

    helm_pull_aoe = claim_orphan(0x13300012, "helm")
    mg.clone_record_from(helm_pull_aoe, 0x13300193)
    assert mg.set_scalar(helm_pull_aoe, 0x667502E3, NONE)
    assert mg.set_array(helm_pull_aoe, 0x9DB2AEF5, [helm_pull_tick])

    assert mg.set_scalar(0x2C900774, 0xFBCFE68D, u32_int(220))
    assert mg.set_array(0x58F00547, 0xBABC0C3C, ally_safe_preds + [p_normal_stun, cd_p_pull, d_pull])
    assert mg.set_array(0x58F00547, 0x9E5ECDBE, [0x0C90072B, 0x0C90022C, cat_curse, cat_knockdown, cat_impact_force])
    assert mg.set_scalar(0x932002D1, 0x4A625C9A, NONE)        # Remove AI_Nazgul_PullingPlayer
    assert mg.set_scalar(0x932002D1, 0xFB4D75E1, NONE)        # Remove CancelCondition
    assert mg.set_scalar(0x932002D1, 0x2CE18799, NONE)        # Remove Clear_RecoiledDuringPullBuff
    assert mg.set_scalar(0x932002D1, 0x9E5DE058, 0x571000D3)  # Clear Player_Character gate
    assert mg.set_scalar(0x932002D1, 0x000D18EF, helm_pull_aoe)
    assert mg.set_scalar(0x932002D1, 0x363AEA4F, helm_pull_dmg)
    assert mg.set_scalar(0x932002D1, 0x5921EC7F, NONE)
    if mg.has_field(0x932002D1, 0x2083AC7A):
        assert mg.set_array(0x932002D1, 0x2083AC7A, [cd_pull])

    # Move #4 & #5: Close_F (0x58F009BB) emits MeleeFX:Belroth_Standard_Ground in nazgul_prototype.anix!
    # v55: Attach short 4.5m 360-deg KnockDown seismic AOE (14k-16k, 0 friendly fire, helm_aoe_ctl) to Close_F ONLY;
    # keep Far_F (0x58F0058B, NO Belroth_Standard_Ground FX) strictly physical!
    close_aoe_ad, *_ = clone_attack_full(0x58F00DA6, 0x58F00603)
    assert mg.set_array(0x58F00603, 0xBABC0C3C, [])
    assert mg.set_array(0x58F00603, 0x9E5ECDBE, [cat_curse, cat_knockdown, cat_impact_force])
    assert mg.set_scalar(close_aoe_ad, 0x5921EC7F, NONE)
    assert mg.set_scalar(close_aoe_ad, 0x363AEA4F, helm_melee_dmg)
    assert mg.set_scalar(close_aoe_ad, 0xE1F66389, f32_word(180.0))
    assert mg.set_scalar(close_aoe_ad, 0x339E3AF3, NONE)
    assert mg.set_scalar(close_aoe_ad, 0x6B38026F, 0x9DF0046D)  # Heavy_DownToUp
    assert mg.set_scalar(close_aoe_ad, 0xFEA2AD29, 0x9DF0046D)
    assert mg.set_scalar(close_aoe_ad, 0x0BDB39C4, 0x9DF0046D)

    close_aoe_tick = claim_orphan(0x7070015D, "helm")
    mg.clone_record_from(close_aoe_tick, 0x70700096)
    assert mg.set_scalar(close_aoe_tick, 0x4FC25CAA, f32_word(450.0))
    assert mg.set_scalar(close_aoe_tick, 0x9B056413, f32_word(180.0))
    assert mg.set_scalar(close_aoe_tick, 0xE0F6BDF4, 1)
    assert mg.set_scalar(close_aoe_tick, 0x3D8A6C0F, 1)
    assert mg.set_array(close_aoe_tick, 0xDD4EA5F7, [helm_aoe_ctl])
    assert mg.set_array(close_aoe_tick, 0xF15EA6B9, [0x57100050, 0x57100172, 0x571000D3, 0x571000F9])
    assert mg.set_scalar(close_aoe_tick, 0x4B301C78, 0x58F00603)

    close_aoe = claim_orphan(0x1330002A, "helm")
    mg.clone_record_from(close_aoe, 0x13300125)
    assert mg.set_scalar(close_aoe, 0x667502E3, NONE)
    assert mg.set_array(close_aoe, 0x9DB2AEF5, [close_aoe_tick])

    swing_specs = [
        (0x58F009BB, 0x93201E96, 0x08900DCF, 0x2C902F55, 1.25, 240, cd_p_close, cd_close, d_close, 350.0),
        (0x58F0058B, 0x932037EB, 0x08902724, 0x2C90265F, 1.28, 260, cd_p_far,   cd_far,   d_far,   400.0),
    ]
    cd_field_report = {
        hex(ad): mg.has_field(ad, 0x2083AC7A)
        for ad in (0x93200FE1, 0x93200137, 0x932002D1, 0x93201E96, 0x932037EB)
    }
    for atk_r, ad_r, anim_r, pred_r, spd, wt, cd_p, cd_r, d_p, reach in swing_specs:
        assert mg.set_scalar(anim_r, 0x9417041B, mg.append_vec2_atom(spd, spd))
        assert mg.set_scalar(pred_r, 0xFBCFE68D, u32_int(wt))
        assert mg.set_array(atk_r, 0xBABC0C3C, ally_safe_preds + [p_normal_stun, cd_p, d_p])
        if mg.has_field(atk_r, 0x8CB0DA70):
            assert mg.set_array(atk_r, 0x8CB0DA70, [])
        assert mg.set_scalar(ad_r, 0x363AEA4F, helm_melee_dmg)
        assert mg.set_scalar(ad_r, 0x5921EC7F, NONE)
        assert mg.set_scalar(ad_r, 0x0CB7F208, mg.append_vec2_atom(0.0, reach))
        if mg.has_field(ad_r, 0x2083AC7A):
            assert mg.set_array(ad_r, 0x2083AC7A, [cd_r])
    # v57 Option (A): Close_F (0x58F009BB) has NO 'AOE;' STRI event in nazgul_prototype.anix
    # (only 733ms: MeleeFX Belroth_Standard_Ground; between 590ms BCOL and 766ms ECOL!).
    # Replace the dead 'End'/Combat.AOE link with an EXCLUSIVE 4.5m 360-deg physical AOE collider
    # (0x2310000F cloned from Character_KnockedBack_AOEtype 0x23100016 w/ 0xEAD37544=1!).
    close_col_sc = claim_orphan(0x59000067, "helm")
    mg.clone_record_from(close_col_sc, 0x5900004A)  # Torso shapecast
    assert mg.set_scalar(close_col_sc, 0x4FC25CAA, f32_word(450.0))  # 4.5m radius
    close_col_aoe = claim_orphan(0x4F300067, "helm")
    mg.clone_record_from(close_col_aoe, 0x4F300015)  # 360-deg knockback AOE collider
    assert mg.set_scalar(close_col_aoe, 0x4FC25CAA, f32_word(450.0))  # 4.5m radius
    assert mg.set_scalar(close_col_aoe, 0x9B056413, f32_word(360.0))  # full 360 deg
    close_col = claim_orphan(0x2310000F, "helm")
    mg.clone_record_from(close_col, 0x23100016)  # Character_KnockedBack_AOEtype (0xEAD37544=1)
    assert mg.set_array(close_col, 0xD04E69BA, [close_col_sc])
    assert mg.set_array(close_col, 0x5DA752C9, [close_col_aoe])
    assert mg.set_scalar(close_col, 0x8586E6CE, 1)
    assert mg.set_scalar(close_col, 0x6C1EDF28, 1)
    assert mg.set_scalar(close_col, 0xBDB708AD, f32_word(5.0))
    assert mg.set_scalar(close_col, 0x655B8285, 1)

    none_str = mg.append_string_atom("None")
    assert mg.set_array(0x93201E96, 0x60588577, [close_col])
    assert mg.set_scalar(0x93201E96, 0xE1F66389, f32_word(180.0))  # full 360-deg hit arc!
    assert mg.set_scalar(0x93201E96, 0x3C768C8A, f32_word(180.0))
    assert mg.set_scalar(0x93201E96, 0x0CB7F208, mg.append_vec2_atom(0.0, 450.0))  # 4.5m reach
    assert mg.set_scalar(0x93201E96, 0x000D18EF, NONE)      # remove dead Combat.AOE
    assert mg.set_scalar(0x93201E96, 0x37C8E38C, none_str)  # remove dead 'End'
    assert mg.set_scalar(0x932037EB, 0x000D18EF, NONE)

    # Exclusive Helm pool (0x52C00027) + node (0x14200038) -> clean Combat.Tree (0 BailOUT/Taunt/empty RageAttacks!)
    helm_pool = claim_orphan(0x52C00027, "helm")
    helm_node = claim_orphan(0x14200038, "helm")
    mg.clone_record_from(helm_pool, 0x52C003A3)
    mg.clone_record_from(helm_node, 0x14200196)
    helm_atks = [0x58F02217, 0x58F02B79, 0x58F00547, 0x58F009BB, 0x58F0058B]
    assert mg.set_array(helm_pool, 0xE9B632DB, helm_atks)
    assert mg.set_array(helm_node, 0xE6A2E99F, [helm_pool])
    assert mg.set_scalar(helm_node, 0x9E810EAA, 5)
    assert mg.set_scalar(helm_node, 0x9863B9D7, 1)
    assert mg.set_scalar(helm_node, 0x190951BF, 0)
    assert mg.set_array(helm_tree, 0xC016C081, [0x142001D3, helm_node, 0x14200222])
    assert mg.set_array(helm_tree, 0x8BE6057F, [0x14200292, 0x142003B8])

    # --- 7. Dual Voice Hooks (dx_Bl03_040_HelmCombat, global 0xA0D04A6D / 0x84904AB0 / 0x8EB02C13 UNTOUCHED!) ---
    base_conds = [
        0x306007B2, 0x306008D7, 0x3060033B, 0x30600018,
        0x3060089D, 0x306006ED, 0x306005AA, 0x30600991,
    ]
    helm_act_006 = claim_orphan(0x00600028, "helm")
    helm_key     = claim_orphan(0xA6E00003, "helm")
    helm_on_hk   = claim_orphan(0xA0D000E2, "helm")
    helm_on_act  = claim_orphan(0x8490012F, "helm")
    helm_on_dlg  = claim_orphan(0x8EB0009C, "helm")
    helm_c_hk    = claim_orphan(0xA0D000ED, "helm")
    helm_c_act   = claim_orphan(0x849001F9, "helm")
    helm_c_dlg   = claim_orphan(0x8EB002B7, "helm")

    mg.clone_record_from(helm_on_dlg, 0x8EB02C13)  # 12 lines dx_Bl03_040..057a_Helm
    assert mg.set_scalar(helm_on_dlg, 0x4CED6E3A, f32_word(14.0))
    assert mg.set_scalar(helm_on_dlg, 0x4712593B, f32_word(45.0))
    assert mg.set_scalar(helm_on_dlg, 0xC927856F, f32_word(45.0))

    mg.clone_record_from(helm_on_act, 0x84904AB0)
    assert mg.set_scalar(helm_on_act, 0x55D509E8, helm_on_dlg)

    mg.clone_record_from(helm_on_hk, 0xA0D0011C)
    assert mg.set_scalar(helm_on_hk, 0x0B1D03BD, helm_on_act)
    assert mg.set_array(helm_on_hk, 0x2CBF6390, base_conds + [0x306006DA, 0x306003E8])  # Online 14s, 65%

    mg.clone_record_from(helm_c_dlg, helm_on_dlg)
    assert mg.set_scalar(helm_c_dlg, 0x4CED6E3A, f32_word(5.0))
    assert mg.set_scalar(helm_c_dlg, 0x4712593B, f32_word(45.0))
    assert mg.set_scalar(helm_c_dlg, 0xC927856F, f32_word(45.0))
    if mg.has_field(helm_c_dlg, 0x587ADED5):
        assert mg.set_scalar(helm_c_dlg, 0x587ADED5, NONE)

    mg.clone_record_from(helm_c_act, helm_on_act)
    assert mg.set_scalar(helm_c_act, 0x55D509E8, helm_c_dlg)

    mg.clone_record_from(helm_c_hk, 0xA0D00339)
    assert mg.set_scalar(helm_c_hk, 0x0B1D03BD, helm_c_act)
    assert mg.set_array(helm_c_hk, 0x2CBF6390, base_conds + [0x30600B74])  # Campaign 5s, 100%

    assert mg.set_array(helm_key, 0x4EA9AD00, [helm_on_hk, helm_c_hk])
    assert mg.set_scalar(helm_act_006, 0x6FEC1731, helm_key)

    vo_wired_019 = []
    for atk_r in (0x58F02B79, 0x58F02217, 0x58F00547, 0x58F0058B):
        if mg.has_field(atk_r, 0x019C59D3):
            cur_a = [x for x in mg.get_array(atk_r, 0x019C59D3) if x != NONE]
            if helm_act_006 not in cur_a:
                cur_a.append(helm_act_006)
                assert mg.set_array(atk_r, 0x019C59D3, cur_a)
            vo_wired_019.append(hex(atk_r))
    # Also attach voice key on PostData SFX (works even if attack lacks 0x019C59D3!)
    for post_r in (0x0BA013E1, 0x0BA00537, 0x0BA006D1, 0x0BA03BEB):
        if mg.has_field(post_r, 0xFD71EF03):
            assert mg.set_scalar(post_r, 0xFD71EF03, helm_key)

    print(f"  [HELM] pull_dist=0x{pull_dist_rec:08X} ad_has_cd={cd_field_report} vo_019={vo_wired_019} bundles_added={ {hex(k):v for k,v in bundles_added.items()} }")
    return {
        "helm_hp": 50000,
        "helm_attacks": len(helm_atks),
        "helm_drake_cloned_atks": 11,
        "helm_bundles_hh": bundles_added[0x1170008D],
        "helm_bundles_fb": bundles_added[0x11700011],
        "helm_bundles_gb": bundles_added[0x11700079],
    }


def patch_v57_nazgul_gap_closer(mg: MutableGadb) -> dict[str, int]:
    """v57: Explicit 8-60m Teleport Gap-Closer (0x58F000D4, cloned from 0x58F02F8B
    AI_Nazgul_Teleport_Close_CantMelee) added to ALL 5 Nazgul primary attack pools!
    ZERO PlayerCharacter / CantMelee / DuringPull locks, 100% ally-safe, 3.0-4.0s CD,
    weight 400. Leaves Balrog and Online Conquest logic 100% untouched!
    """
    NONE = 0xFFFFFFFF

    def get_single_subs(atk_ref: int) -> tuple[int, int, int, int, int]:
        def one(h: int) -> int:
            arr = [x for x in mg.get_array(atk_ref, h) if x != NONE]
            assert len(arr) == 1, f"Expected 1 sub on 0x{atk_ref:08X} field 0x{h:08X}, got {arr}"
            return arr[0]
        return (one(0x8A2BA672), one(0xA7FE524E), one(0xF6BB663F), one(0xF5F56F2A), one(0x96078A9A))

    gap_dist = claim_orphan(0xA6600019, "nazgul_shared_aggro")
    mg.clone_record_from(gap_dist, 0xA6600070)
    assert mg.set_scalar(gap_dist, 0xC90B117D, mg.append_vec2_atom(800.0, 6000.0))  # 8m - 60m

    gap_dist_p = claim_orphan(0x1360003B, "nazgul_shared_aggro")
    mg.clone_record_from(gap_dist_p, 0x13600017)
    assert mg.set_scalar(gap_dist_p, 0xC90B117D, gap_dist)

    gap_cd = claim_orphan(0x9960005F, "nazgul_shared_aggro")
    mg.clone_record_from(gap_cd, 0x9960001F)
    assert mg.set_scalar(gap_cd, 0x31B676AF, mg.append_vec2_atom(3.0, 4.0))
    assert mg.set_array(gap_cd, 0xE3B6584F, [])
    assert mg.set_array(gap_cd, 0x120223E1, [])

    gap_cd_p = claim_orphan(0x20E0008A, "nazgul_shared_aggro")
    mg.clone_record_from(gap_cd_p, 0x20E00041)
    assert mg.set_scalar(gap_cd_p, 0x716240D3, gap_cd)

    gap_atk = claim_orphan(0x58F000D4, "nazgul_shared_aggro")
    s_ad, s_anim, s_pred, s_post, s_ai = get_single_subs(0x58F02F8B)
    d_ad, d_anim, d_pred, d_post, d_ai = get_single_subs(gap_atk)
    mg.clone_record_from(gap_atk, 0x58F02F8B)
    mg.clone_record_from(d_ad, s_ad)
    mg.clone_record_from(d_anim, s_anim)
    mg.clone_record_from(d_pred, s_pred)
    mg.clone_record_from(d_post, s_post)
    mg.clone_record_from(d_ai, s_ai)
    assert mg.set_array(gap_atk, 0x8A2BA672, [d_ad])
    assert mg.set_array(gap_atk, 0xA7FE524E, [d_anim])
    assert mg.set_array(gap_atk, 0xF6BB663F, [d_pred])
    assert mg.set_array(gap_atk, 0xF5F56F2A, [d_post])
    assert mg.set_array(gap_atk, 0x96078A9A, [d_ai])
    if mg.has_field(gap_atk, 0x8CB0DA70):
        assert mg.set_array(gap_atk, 0x8CB0DA70, [])  # clear orphan RealHit chain
    assert mg.set_array(gap_atk, 0xBABC0C3C, [
        0x0430001C, 0x0430002B, 0x0430000D, 0x90E0000F, 0x03F00001, 0x98C00058,
        0x38000019, gap_cd_p, gap_dist_p,
    ])
    assert mg.set_scalar(d_pred, 0xFBCFE68D, u32_int(400))
    if mg.has_field(d_ad, 0x2083AC7A):
        assert mg.set_array(d_ad, 0x2083AC7A, [gap_cd])

    # Wire into ALL 5 Nazgul primary attack pools (deduplicated; Balrog untouched!)
    target_pools = (
        0x52C00035,  # WK RageAttacks
        0x52C00229,  # WK Melee_Attacks
        0x52C0013A,  # IS RapidMultiTeleport
        0x52C00029,  # IS special pool
        0x52C0013C,  # IS RecoilOnStop
        0x52C003A3,  # Sisters Twins_Melee_Attacks_Far
        0x52C0000D,  # Suladan sul_pool
        0x52C00027,  # Helm helm_pool
    )
    for pool_ref in target_pools:
        cur = [x for x in mg.get_array(pool_ref, 0xE9B632DB) if x != NONE]
        if gap_atk not in cur:
            cur.append(gap_atk)
            assert mg.set_array(pool_ref, 0xE9B632DB, cur)

    return {
        "v57_gap_closer_atk": gap_atk,
        "v57_gap_closer_pools": len(target_pools),
    }


def patch_v61_fight_pit_and_planner(mg: MutableGadb) -> dict[str, int]:
    """v61:
    1. Fight Pit (FP_ONLY, replaces blocked v60 PC_NazgulMelee clones!):
       - Clone orphan Role 0x3910005E from Biped_AttackerMelee (0x3910002E) restricted strictly to
         CharacterTypeList:Nazgul (0x571000D3) with ZERO exclusion lists (0xC2E1AEB5=None, 0xE44C8883=None).
       - Clone Biped_BaseMelee (0x315000B4) into 0x3150008F keeping original StageData Biped_Melee (0x3BF0000C),
         requiring Arena_PlaybookOverride (0xB5172D9E=0x03800456), clearing 0xBA89E60C & 0x4C9A44E3.
       - Bonus Balrog FP_ONLY clone: orphan Role 0x39100087 (CharacterTypeList:Balrog 0x571000F9, ZERO exclusions)
         + orphan RoleReq 0x8B400099 + zero-pred 0x17800030 + CirclePlay 0x315000B6 (StageData Biped_Melee 0x3BF0000C).
    2. Option (B) Plano B: insert orphan PolicyEntry 0x68100060 (cloned from 0x68100005 BipVsBip,
       0xAEFB2FF2=0x03800456 Arena_PlaybookOverride, 0xE79046C9=All_Orcs 0x571000E7) at index 0 of
       BlackHand_CirclePolicy (0x70E00000). Zero impact outside Fight Pit & zero impact on Balrog.
    3. Emboscadas: strip GoToRallyPoint (0x3DA00000) & HighPriorityPassive (0x8F500016) from
       AI.Planner.Tree:0x83100003 (exclusive to our 5 Nazgul!) and BeckonWithTalk (0x72300000) &
       AmbientAnimate (0x96600001) from 0x8F500016, preserving CaptureBattleNode (0x76900000) & ReturnToBattleNode.
    4. Keep P0017_IsNotPlayerFollower (0x90E0000F) stripped ONLY from the 53 primary Nazgul attacks.
    """
    NONE = 0xFFFFFFFF

    # --- 1A. Nazgul clean role (0x3910005E) + FP_ONLY Biped_BaseMelee clone (0x3150008F) ---
    naz_role = claim_orphan(0x3910005E, "nazgul_shared_aggro")
    mg.clone_record_from(naz_role, 0x3910002E)  # Biped_AttackerMelee
    assert mg.set_scalar(naz_role, 0xDD4EA5F7, 0x571000D3)  # CharacterTypeList:Nazgul
    assert mg.set_scalar(naz_role, 0xDE7AFE44, NONE)
    assert mg.set_scalar(naz_role, 0xF15EA6B9, NONE)
    assert mg.set_scalar(naz_role, 0xC2E1AEB5, NONE)        # ZERO exclusions!
    assert mg.set_scalar(naz_role, 0xE44C8883, NONE)        # ZERO exclusions!

    naz_role_req = claim_orphan(0x8B4000C7, "nazgul_shared_aggro")
    mg.clone_record_from(naz_role_req, 0x8B400048)
    assert mg.set_scalar(naz_role_req, 0x4179DD96, naz_role)
    assert mg.set_scalar(naz_role_req, 0xE65049AB, u32_int(1))

    naz_pred = claim_orphan(0x178000BE, "nazgul_shared_aggro")
    mg.clone_record_from(naz_pred, 0x17800058)  # Biped_BaseMelee predicate
    assert mg.set_array(naz_pred, 0xE08A351E, [naz_role_req])
    assert mg.set_array(naz_pred, 0x4C9A44E3, [])
    assert mg.set_scalar(naz_pred, 0xBA89E60C, NONE)
    assert mg.set_scalar(naz_pred, 0xB5172D9E, 0x03800456)  # Arena_PlaybookOverride (FP_ONLY!)

    naz_cp = claim_orphan(0x3150008F, "nazgul_shared_aggro")
    mg.clone_record_from(naz_cp, 0x315000B4)  # Biped_BaseMelee (keeps REAL StageData 0x3BF0000C!)
    assert mg.set_array(naz_cp, 0xF6BB663F, [naz_pred])
    assert mg.set_scalar(naz_cp, 0x5FC455ED, 0x3BF0000C)    # Biped_Melee

    # --- 1B. Balrog Bonus clean role (0x39100087) + FP_ONLY Biped_BaseMelee clone (0x315000B6) ---
    bg_role = claim_orphan(0x39100087, "nazgul_shared_aggro")
    mg.clone_record_from(bg_role, 0x3910002E)  # Biped_AttackerMelee
    assert mg.set_scalar(bg_role, 0xDD4EA5F7, 0x571000F9)  # CharacterTypeList:Balrog
    assert mg.set_scalar(bg_role, 0xDE7AFE44, NONE)
    assert mg.set_scalar(bg_role, 0xF15EA6B9, NONE)
    assert mg.set_scalar(bg_role, 0xC2E1AEB5, NONE)        # ZERO exclusions!
    assert mg.set_scalar(bg_role, 0xE44C8883, NONE)        # ZERO exclusions!

    bg_role_req = claim_orphan(0x8B400099, "nazgul_shared_aggro")  # orphan chain of zero-pred 0x17800030
    mg.clone_record_from(bg_role_req, 0x8B400048)
    assert mg.set_scalar(bg_role_req, 0x4179DD96, bg_role)
    assert mg.set_scalar(bg_role_req, 0xE65049AB, u32_int(1))

    bg_pred = claim_orphan(0x17800030, "nazgul_shared_aggro")
    mg.clone_record_from(bg_pred, 0x17800058)
    assert mg.set_array(bg_pred, 0xE08A351E, [bg_role_req])
    assert mg.set_array(bg_pred, 0x4C9A44E3, [])
    assert mg.set_scalar(bg_pred, 0xBA89E60C, NONE)
    assert mg.set_scalar(bg_pred, 0xB5172D9E, 0x03800456)  # Arena_PlaybookOverride (FP_ONLY!)

    bg_cp = claim_orphan(0x315000B6, "nazgul_shared_aggro")
    mg.clone_record_from(bg_cp, 0x315000B4)  # Biped_BaseMelee (keeps REAL StageData 0x3BF0000C!)
    assert mg.set_array(bg_cp, 0xF6BB663F, [bg_pred])
    assert mg.set_scalar(bg_cp, 0x5FC455ED, 0x3BF0000C)    # Biped_Melee

    vs_bip = 0x4A200031
    vs_plays = [x for x in mg.get_array(vs_bip, 0x5B254747) if x != NONE]
    for cp_ref in (naz_cp, bg_cp):
        if cp_ref not in vs_plays:
            vs_plays.append(cp_ref)
    assert mg.set_array(vs_bip, 0x5B254747, vs_plays)

    # --- 2. Option (B) Plano B: Arena-only BipVsBip PolicyEntry at top of BlackHand_CirclePolicy (0x70E00000) ---
    arena_entry = claim_orphan(0x68100060, "nazgul_shared_aggro")
    mg.clone_record_from(arena_entry, 0x68100005)  # BipVsBip entry template
    assert mg.set_scalar(arena_entry, 0x0DBD2D23, 0x7F200014)  # BipVsBip (weights 1.0 / 0.5)
    assert mg.set_scalar(arena_entry, 0xE79046C9, 0x571000E7)  # All_Orcs
    assert mg.set_scalar(arena_entry, 0xAEFB2FF2, 0x03800456)  # Arena_PlaybookOverride (FP_ONLY!)
    bh_pol = 0x70E00000
    bh_entries = [x for x in mg.get_array(bh_pol, 0x31775628) if x != NONE and x != arena_entry]
    bh_entries.insert(0, arena_entry)
    assert mg.set_array(bh_pol, 0x31775628, bh_entries)

    # --- 3. Strip 4 passive steps from AI.Planner.Tree:0x83100003 (exclusive to our 5 Nazgul!) ---
    pl_steps = [x for x in mg.get_array(0x83100003, 0x066F38D7) if x != NONE]
    pl_removed = [x for x in pl_steps if x in (0x3DA00000, 0x8F500016)]
    pl_new = [x for x in pl_steps if x not in (0x3DA00000, 0x8F500016)]
    assert 0x76900000 in pl_new, "CaptureBattleNode missing from 0x83100003!"
    assert mg.set_array(0x83100003, 0x066F38D7, pl_new)

    hpp_steps = [x for x in mg.get_array(0x8F500016, 0x066F38D7) if x != NONE]
    hpp_removed = [x for x in hpp_steps if x in (0x72300000, 0x96600001)]
    hpp_new = [x for x in hpp_steps if x not in (0x72300000, 0x96600001)]
    assert mg.set_array(0x8F500016, 0x066F38D7, hpp_new)

    # --- 4. Strip P0017_IsNotPlayerFollower (0x90E0000F) ONLY from the 53 primary Nazgul attacks ---
    target_pools = (
        0x52C00035, 0x52C00229, 0x52C0013A, 0x52C00029,
        0x52C0013C, 0x52C003A3, 0x52C0000D, 0x52C00027,
    )
    naz_atks: list[int] = []
    seen_a: set[int] = set()
    for pool_ref in target_pools:
        for a in mg.get_array(pool_ref, 0xE9B632DB):
            if a != NONE and a not in seen_a:
                seen_a.add(a)
                naz_atks.append(a)
    p17_stripped = 0
    for a in naz_atks:
        preds = [x for x in mg.get_array(a, 0xBABC0C3C) if x != NONE]
        if 0x90E0000F in preds:
            preds = [x for x in preds if x != 0x90E0000F]
            assert mg.set_array(a, 0xBABC0C3C, preds)
            p17_stripped += 1

    return {
        "v61_naz_fp_cp": naz_cp,
        "v61_naz_role": naz_role,
        "v61_bg_fp_cp": bg_cp,
        "v61_bg_role": bg_role,
        "v61_arena_policy_entry": arena_entry,
        "v61_planner_removed": len(pl_removed) + len(hpp_removed),
        "v61_p17_stripped": p17_stripped,
        "v61_naz_pool_atks": len(naz_atks),
    }




def patch_v62_apose_smartobjects(mg: MutableGadb) -> dict[str, int]:
    """v62: Native A-Pose fix for Nemesis pre-mission scenes (0xBABC0C3C on 87 Bip_*/Orc_*/Vig_* pickers).

    Zero overlap with Balrog frozen nodes (563). Reuses 2 zero-xref orphan AI.SmartObjectPredicates
    (0x2B800024 Sisters evaluated first, 0x2B800013 Nazgul fallback), each with its own exclusive
    entry (0x458000F5 / 0x4580005A) and orphan AI.SmartObjects (0x0F200008 / 0x0F200006) cloned from
    Nazgul_KillHostage_Single [0x0F20005A] (zero Orc Entry/Exit, empty skeleton string) pointing to
    Combat.TypeOfAttack:AI_Nazgul_Entrance_Loop [0x9DF005D7] (present in AI_Nazgul_Ambient [0x1420031D]).
    """
    NONE = 0xFFFFFFFF
    # Claim 2 zero-xref orphan predicates + 2 zero-xref orphan SmartObjects
    sis_pred = claim_orphan(0x2B800024, "nazgul_shared_aggro")
    naz_pred = claim_orphan(0x2B800013, "nazgul_shared_aggro")
    sis_so = claim_orphan(0x0F200008, "nazgul_shared_aggro")
    naz_so = claim_orphan(0x0F200006, "nazgul_shared_aggro")

    # Clone SmartObjects from Nazgul_KillHostage_Single [0x0F20005A] (zero Orc Entry/Exit, empty skel!)
    for so_ref in (sis_so, naz_so):
        mg.clone_record_from(so_ref, 0x0F20005A)
        assert mg.set_scalar(so_ref, 0x6F930222, 0x9DF005D7)  # AI_Nazgul_Entrance_Loop (Naz_Gen_Combat_Idle)
        assert mg.set_scalar(so_ref, 0x1139EB86, 1)           # Looping = True

    # Point exclusive AISmartObjectPickerSmartObjectEntry owned by each orphan predicate to our clean SO
    # 0x2B800024 owns [0x458000F5]; 0x2B800013 owns [0x4580005A]
    sis_entry = 0x458000F5
    naz_entry = 0x4580005A
    assert mg.set_scalar(sis_entry, 0xAB228970, sis_so)
    assert mg.set_scalar(sis_entry, 0x7CC003D8, f32_word(1.0))
    assert mg.set_scalar(naz_entry, 0xAB228970, naz_so)
    assert mg.set_scalar(naz_entry, 0x7CC003D8, f32_word(1.0))

    # Configure Sisters predicate (0x2B800024): Nazgul + Is_NazgulTwin_Any [0x35A001AE]
    mg.clone_record_from(sis_pred, 0x2B80005C)  # clean template Bip_Idle_Olog (no AlarmLevel/Bool restrictions)
    assert mg.set_array(sis_pred, 0x58FB6123, [sis_entry])
    assert mg.set_scalar(sis_pred, 0xD990F5E3, 0x571000D3)  # Combat.CharacterTypeList:Nazgul
    assert mg.set_scalar(sis_pred, 0x227AB13B, 0x35A001AE)  # Combat.VariablePredicate:Is_NazgulTwin_Any

    # Configure Nazgul fallback predicate (0x2B800013): Nazgul (WK / IS / SUL / HM)
    mg.clone_record_from(naz_pred, 0x2B80005C)  # clean template Bip_Idle_Olog
    assert mg.set_array(naz_pred, 0x58FB6123, [naz_entry])
    assert mg.set_scalar(naz_pred, 0xD990F5E3, 0x571000D3)  # Combat.CharacterTypeList:Nazgul
    assert mg.set_scalar(naz_pred, 0x227AB13B, NONE)

    target_pickers = (
        0x26300000, 0x26300001, 0x26300005, 0x26300006, 0x26300008, 0x26300009,
        0x2630000A, 0x26300010, 0x26300019, 0x2630001E, 0x26300020, 0x26300023,
        0x26300024, 0x26300026, 0x26300028, 0x2630002B, 0x2630002E, 0x26300032,
        0x26300033, 0x26300035, 0x26300036, 0x26300037, 0x26300038, 0x2630003A,
        0x2630003B, 0x2630003C, 0x2630003F, 0x26300040, 0x26300041, 0x26300043,
        0x26300044, 0x26300045, 0x26300046, 0x26300048, 0x2630004A, 0x2630004C,
        0x2630004D, 0x2630004E, 0x26300050, 0x26300054, 0x26300058, 0x2630005A,
        0x2630005D, 0x26300060, 0x26300064, 0x26300065, 0x26300067, 0x2630006D,
        0x2630006E, 0x26300070, 0x26300071, 0x26300072, 0x26300079, 0x2630007B,
        0x26300080, 0x26300084, 0x26300087, 0x2630008A, 0x2630008B, 0x2630008E,
        0x26300090, 0x26300091, 0x26300092, 0x26300094, 0x26300096, 0x26300099,
        0x2630009B, 0x2630009E, 0x2630009F, 0x263000A6, 0x263000A9, 0x263000AA,
        0x263000AD, 0x263000AE, 0x263000B0, 0x263000B2, 0x263000B6, 0x263000B9,
        0x263000BE, 0x263000C2, 0x263000C3, 0x263000C8, 0x263000CC, 0x263000CD,
        0x263000CF, 0x263000D6, 0x263000DA,
    )

    patched_pickers = 0
    for pk in target_pickers:
        preds = [x for x in mg.get_array(pk, 0xBABC0C3C) if x != NONE and x not in (sis_pred, naz_pred)]
        new_preds = [sis_pred, naz_pred] + preds
        assert mg.set_array(pk, 0xBABC0C3C, new_preds)
        patched_pickers += 1

    return {
        "v62_sis_pred": sis_pred,
        "v62_naz_pred": naz_pred,
        "v62_sis_so": sis_so,
        "v62_naz_so": naz_so,
        "v62_pickers_patched": patched_pickers,
    }


def patch_v63_ambush_olog_and_wk(mg: MutableGadb) -> dict[str, int]:
    """v63: Unlock BipVsBip [1.0/0.5, slots 1/3] for Orcs + OlogHai outside Arena across all 5 Nazgul.

    - ENTRY 0x68100060: ctl 0x571000E7 (All_Orcs) -> 0x571000ED (All_Orcs_OlogHai), reqItem Arena -> None.
    - AI_Spider_CirclePolicy [0x70E00004] is 100% exclusive to AI_WitchKing [0x21F00059] (0 spider/balrog xrefs):
      prepend 0x68100060 at index 0 so Witch-king also gets 1.0/0.5 vs Orcs+OlogHai outside Arena.
    - Ologs (AI_Olog_Infantry, CommanderOlog, MachineDestroyerOlog) already use Combat.CombatCircle:Biped (VS_Biped_Default),
      so NO edit is made to VS_Troll_Default. Zero Balrog overlap; Combat.Threat untouched.
    """
    NONE = 0xFFFFFFFF
    arena_entry = 0x68100060
    assert mg.set_scalar(arena_entry, 0x0DBD2D23, 0x7F200014)  # BipVsBip (1.0 / 0.5, slots 1/3)
    assert mg.set_scalar(arena_entry, 0xE79046C9, 0x571000ED)  # All_Orcs_OlogHai (Orcs + OlogHai_Infantry)
    assert mg.set_scalar(arena_entry, 0xAEFB2FF2, NONE)        # Active in Ambush, Open World, Siege, AND Arena!

    # Prepend 0x68100060 to AI_Spider_CirclePolicy [0x70E00004] (exclusive to AI_WitchKing!)
    wk_pol = 0x70E00004
    wk_entries = [x for x in mg.get_array(wk_pol, 0x31775628) if x != NONE and x != arena_entry]
    wk_entries.insert(0, arena_entry)
    assert mg.set_array(wk_pol, 0x31775628, wk_entries)

    return {
        "v63_entry_ctl": 0x571000ED,
        "v63_entry_req": NONE,
        "v63_wk_pol_updated": wk_pol,
    }


def patch_v64_wk_showdown_pilot(mg: MutableGadb) -> dict[str, int]:
    """v64: Witch-king Showdown Pilot (Campaign only, NO smoke yet).

    - Adds Server.NPCBundle:Nazgul_Generic_DCBL [0x11700034] to World_Common_Load [0x84200065]
      so #12/#15/#13 are resident in RAM on frame 1 (alongside #03/#04 in nazgul_base.bndl).
    - Isolates WK 1-actor Showdown presentation via WK-EXCLUSIVE clones of Combat.Node
      [0x142004FE -> 0x14200094] and Combat.AttackPool [0x52C0054A -> 0x52C00030] so
      Balrog + Isildur + Sisters + Suladan + Helm remain 100% LOCKED_OK.
    - Adds 5 approved WK Showdown Combat.Attack clones (model: Nazgul_Showdowns_AN [0x58F041B0],
      no P0045_PlayerCharacter / no RequireTarget) sharing orphan TypeOfAttack 0x9DF00002.
    - Guards PsychoCalm [0xA0D041B1], Fallback [0xA0D06698], and FallbackDamMed [0xA0D0061D]
      with negated !Source_IsWitchKing [0x30600000] so Orcs/Ologs/Balrog are 100% untouched.
    - Triggers WK Showdown animation hook [0xA0D000EE] in PR_Showdown_Loaded [0xA6E00E70] and
      WK Dialog.Event hook [0xA0D000EF -> 0x8EB0118D] in PR_Dialog_Showdown_Loaded [0xA6E029B5].
    - Adds 5 approved clips in QS_DualParticipant_{Idle,WalkToFaceOff}_{A,B} via orphan
      HierarchyUIAnimPredicate [0x3C500014] ahead of *_OrcPsychoStill_*.
    """
    NONE = 0xFFFFFFFF

    # 1. Bundle residency: add Nazgul_Generic_DCBL [0x11700034] to World_Common_Load [0x84200065]
    dcbl_bundle = 0x11700034
    wcl_bundles = mg.get_array(0x84200065, 0x7AB8B862)
    if dcbl_bundle not in wcl_bundles:
        wcl_bundles.append(dcbl_bundle)
        assert mg.set_array(0x84200065, 0x7AB8B862, wcl_bundles)

    # 2. Negated !Source_IsWitchKing condition (orphan 0x30600000 cloned from 0x3060043E)
    not_wk_cond = claim_orphan(0x30600000, "witchking")
    mg.clone_record_from(not_wk_cond, 0x3060043E)
    assert mg.set_scalar(not_wk_cond, 0xCADAA2A7, mg.append_string_atom("InvertPassFail"))

    # Block PsychoCalm & generic Fallback groans ONLY for Witch-king
    for hk_ref in (0xA0D041B1, 0xA0D06698, 0xA0D0061D):
        conds = [x for x in mg.get_array(hk_ref, 0x2CBF6390) if x != NONE]
        if not_wk_cond not in conds:
            conds.append(not_wk_cond)
            assert mg.set_array(hk_ref, 0x2CBF6390, conds)

    # 3. 1-actor Showdown TypeOfAttack + Predicate + 5 Combat.Attack clones (model: 0x58F041B0)
    wk_toa = claim_orphan(0x9DF00002, "witchking")
    wk_toa_pred = claim_orphan(0x9E80004D, "witchking")
    mg.clone_record_from(wk_toa_pred, 0x9E801683)  # Combat.Predicate.AttackTypeIncluded:Nazgul_Showdowns_AN
    assert mg.set_array(wk_toa_pred, 0x6F930222, [wk_toa])

    approved_clips = (
        (0x58F000B7, 0x08903CE9, 0x3EB00010, 0x0E500000, "Naz_shwdn_dx_BlS03_040_020_Nazgul"),  # #12
        (0x58F000EC, 0x0890244A, 0x3EB00024, 0x0E500001, "Nazgul_shwdn_FromKneel_3"),           # #15
        (0x58F00112, 0x089013C7, 0x3EB00030, 0x0E500004, "Nazgul_shwdn_WalkForward_1"),         # #13
        (0x58F002C8, 0x089006BA, 0x3EB0004C, 0x0E50000C, "Naz_Isildur_Taunt_Long"),             # #04
        (0x58F0034D, 0x089031B0, 0x3EB00075, 0x0E50000E, "Naz_Isildur_Taunt_Short"),            # #03
    )

    wk_atk_refs: list[int] = []
    for atk_id, anim_data_id, _hui_id, _choice_id, _clip_name in approved_clips:
        atk = claim_orphan(atk_id, "witchking")
        mg.clone_record_from(atk, 0x58F041B0)  # Nazgul_Showdowns_AN
        assert mg.set_array(atk, 0xA7FE524E, [anim_data_id])
        assert mg.set_array(atk, 0xBABC0C3C, [wk_toa_pred])
        wk_atk_refs.append(atk)

    # 4. Clone WK-exclusive Presentation Pool & Node so other 4 Nazgul stay 100% LOCKED_OK
    wk_pres_pool = claim_orphan(0x52C00030, "witchking")
    mg.clone_record_from(wk_pres_pool, 0x52C0054A)  # AI_Nazgul_Presentation pool
    pool_atks = [x for x in mg.get_array(wk_pres_pool, 0xE9B632DB) if x != NONE]
    for atk in wk_atk_refs:
        if atk not in pool_atks:
            pool_atks.append(atk)
    assert mg.set_array(wk_pres_pool, 0xE9B632DB, pool_atks)

    wk_pres_node = claim_orphan(0x14200094, "witchking")
    mg.clone_record_from(wk_pres_node, 0x142004FE)  # AI_Nazgul_Presentation node
    assert mg.set_array(wk_pres_node, 0xE6A2E99F, [wk_pres_pool])

    # Point ONLY AI_WitchKing [0x21F00059] presentation node (0xB73057C2) to WK-exclusive node
    assert mg.set_scalar(0x21F00059, 0xB73057C2, wk_pres_node)

    # 5. WK Showdown animation AudioHook in PR_Showdown_Loaded [0xA6E00E70]
    wk_anim_act = claim_orphan(0x8490021C, "witchking")
    mg.clone_record_from(wk_anim_act, 0x849041F7)  # dis_shwdn_SAT_Deranged_PsychoCalm
    assert mg.set_scalar(wk_anim_act, 0x40DB2C2A, wk_toa)

    wk_anim_hook = claim_orphan(0xA0D000EE, "witchking")
    mg.clone_record_from(wk_anim_hook, 0xA0D041B1)
    assert mg.set_array(wk_anim_hook, 0x2CBF6390, [0x3060043E])  # Source_IsWitchKing
    assert mg.set_scalar(wk_anim_hook, 0x0B1D03BD, wk_anim_act)

    pr_loaded_hooks = [x for x in mg.get_array(0xA6E00E70, 0x4EA9AD00) if x != NONE]
    if wk_anim_hook not in pr_loaded_hooks:
        pr_loaded_hooks.append(wk_anim_hook)
        assert mg.set_array(0xA6E00E70, 0x4EA9AD00, pr_loaded_hooks)

    # 6. WK Showdown dialog AudioHook in PR_Dialog_Showdown_Loaded [0xA6E029B5]
    wk_dlg_act = claim_orphan(0x84900245, "witchking")
    mg.clone_record_from(wk_dlg_act, 0x84904184)  # dx_Fi01_190b_WitchKingCombat
    assert mg.set_scalar(wk_dlg_act, 0x55D509E8, 0x8EB0118D)  # dx_Sh03_060b_010_WitchKing

    wk_dlg_hook = claim_orphan(0xA0D000EF, "witchking")
    mg.clone_record_from(wk_dlg_hook, 0xA0D041B1)
    assert mg.set_array(wk_dlg_hook, 0x2CBF6390, [0x3060043E])  # Source_IsWitchKing
    assert mg.set_scalar(wk_dlg_hook, 0x0B1D03BD, wk_dlg_act)

    pr_dlg_hooks = [x for x in mg.get_array(0xA6E029B5, 0x4EA9AD00) if x != NONE]
    if wk_dlg_hook not in pr_dlg_hooks:
        pr_dlg_hooks.append(wk_dlg_hook)
        assert mg.set_array(0xA6E029B5, 0x4EA9AD00, pr_dlg_hooks)

    # 7. 2-actor / Fight Pit / Preview: QS_DualParticipant_{Idle,WalkToFaceOff}_{A,B}
    # NOTE: HierarchyUIAnimPredicate only supports CTL/Role/Personality/Bool (no Model filter),
    # so 0x3C500014 uses Combat.CharacterTypeList:Nazgul [0x571000D3] ahead of *_OrcPsychoStill_*.
    wk_ui_pred = claim_orphan(0x3C500014, "witchking")
    assert mg.set_array(wk_ui_pred, 0x64303510, [0x571000D3])

    wk_choice_refs: list[int] = []
    for _atk_id, _anim_data_id, hui_id, choice_id, clip_name in approved_clips:
        hui = claim_orphan(hui_id, "witchking")
        mg.clone_record_from(hui, 0x3EB00256)  # QS_DualParticipant_OrcPsycho_WalkToFaceOff_A
        assert mg.set_scalar(hui, 0x2EF7AD51, mg.append_string_atom(clip_name))

        ch = claim_orphan(choice_id, "witchking")
        mg.clone_record_from(ch, 0x0E50023A)  # QS_DualParticipant_WalkToFaceOff_OrcPsychoS_A
        assert mg.set_scalar(ch, 0xF6BB663F, wk_ui_pred)
        assert mg.set_scalar(ch, 0x06E938D4, hui)
        assert mg.set_scalar(ch, 0x5A50498D, NONE)  # clear Face_Orc_Psycho
        wk_choice_refs.append(ch)

    for grp_ref in (0x9BD0003D, 0x9BD0003E, 0x9BD00088, 0x9BD00089):
        cur = [x for x in mg.get_array(grp_ref, 0xA1894FC9) if x != NONE and x not in wk_choice_refs]
        new_list = list(wk_choice_refs) + cur
        assert mg.set_array(grp_ref, 0xA1894FC9, new_list)

    return {
        "v64_dcbl_bundle": dcbl_bundle,
        "v64_wk_pres_node": wk_pres_node,
        "v64_wk_pres_pool": wk_pres_pool,
        "v64_wk_toa": wk_toa,
        "v64_wk_atks": len(wk_atk_refs),
        "v64_wk_ui_choices": len(wk_choice_refs),
    }


def patch_v65_wk_showdown_all_pr_keys(mg: MutableGadb) -> dict[str, int]:
    """v65: Expand WK Showdown pilot hooks to ALL 29 PR_* anim keys + 29 PR_Dialog_* keys,
    and guard all 6 Damaged901 Moaner groan hooks with negated !Source_IsWitchKing [0x30600000].

    Zero changes to Balrog, Isildur, Sisters, Suladan, Helm, or vanilla Orcs.
    """
    NONE = 0xFFFFFFFF
    not_wk_cond = 0x30600000
    wk_anim_hook = 0xA0D000EE
    wk_dlg_hook = 0xA0D000EF

    # 1. All 29 PR_* presentation keys that trigger dis_shwdn_SAT_Deranged_PsychoCalm [0xA0D041B1]
    pr_anim_keys = (
        0xA6E014E4, 0xA6E01C98,  # PR_Ambush_FollowerCheatDeath_{Bundled,Loaded}
        0xA6E013E1, 0xA6E0304A,  # PR_MultiCapper_{Bundled,Loaded}
        0xA6E002C3, 0xA6E0038B,  # PR_MultiStandard_{Bundled,Loaded}
        0xA6E0432C, 0xA6E00F89,  # PR_MultiThreat_{Bundled,Loaded}
        0xA6E0079F, 0xA6E02663,  # PR_PS_ArenaResp_{Bundled,Loaded}
        0xA6E00996, 0xA6E04817,  # PR_PS_Arena_{Bundled,Loaded}
        0xA6E00BA8, 0xA6E01242,  # PR_PS_DuelResp_{Bundled,Loaded}
        0xA6E0165B, 0xA6E015E6,  # PR_PS_Duel_{Bundled,Loaded}
        0xA6E01422, 0xA6E02887,  # PR_Savior_{Bundled,Loaded}
        0xA6E00FFC, 0xA6E02AE2,  # PR_Short_{Bundled,Loaded}
        0xA6E002AA, 0xA6E00E70,  # PR_Showdown_{Bundled,Loaded}
        0xA6E042D5, 0xA6E021CB, 0xA6E01F81,  # FalseRetreatFlee, FalseRetreatStay, FollwerBetrayalRescue
        0xA6E03A11, 0xA6E03D90,  # PR_Showdown_bodyOnly_{Bundled,Loaded}
        0xA6E041E5, 0xA6E00693,  # PR_ThreatRe_{Bundled,Loaded}
    )
    anim_added = 0
    for kref in pr_anim_keys:
        hooks = [x for x in mg.get_array(kref, 0x4EA9AD00) if x != NONE]
        if wk_anim_hook not in hooks:
            hooks.append(wk_anim_hook)
            assert mg.set_array(kref, 0x4EA9AD00, hooks)
            anim_added += 1

    # 2. All 29 non-Forthog, non-Outro PR_Dialog_* sister keys (buckets are invoked by these!)
    pr_dlg_keys = (
        0xA6E02C3C, 0xA6E00FE0,  # PR_Dialog_MultiCapper_{Bundled,Loaded}
        0xA6E032D8, 0xA6E03F11,  # PR_Dialog_MultiShort_{Bundled,Loaded}
        0xA6E04249, 0xA6E02517,  # PR_Dialog_MultiThreatRe_{Bundled,Loaded}
        0xA6E01358, 0xA6E036AB,  # PR_Dialog_MultiThreat_{Bundled,Loaded}
        0xA6E00933, 0xA6E00915,  # PR_Dialog_PS_AmbushIntro_Bundled, PR_Dialog_PS_Ambush_Bundled
        0xA6E0031D, 0xA6E03A58,  # PR_Dialog_PS_ArenaResp_Bundled, PR_Dialog_PS_Arena_Bundled
        0xA6E02413, 0xA6E03159,  # PR_Dialog_PS_DuelResp_Bundled, PR_Dialog_PS_Duel_Bundled
        0xA6E046E5,              # PR_Dialog_PS_Loaded
        0xA6E02A7E, 0xA6E020A4, 0xA6E020A5, 0xA6E030EC,  # PR_Dialog_Savior_*
        0xA6E03C30, 0xA6E01112, 0xA6E01113,              # PR_Dialog_Savior_Ranged_*
        0xA6E03A53, 0xA6E041A5,  # PR_Dialog_ShowdownIntro_{Bundled,Loaded}
        0xA6E03344, 0xA6E028D3,  # PR_Dialog_Showdown_Bundled, TribeFight
        0xA6E03A98, 0xA6E01A02,  # PR_Dialog_Showdown_FalseRetreat{Flee,Stay}_Bundled
        0xA6E029B5,              # PR_Dialog_Showdown_Loaded
    )
    dlg_added = 0
    for kref in pr_dlg_keys:
        hooks = [x for x in mg.get_array(kref, 0x4EA9AD00) if x != NONE]
        if wk_dlg_hook not in hooks:
            hooks.append(wk_dlg_hook)
            assert mg.set_array(kref, 0x4EA9AD00, hooks)
            dlg_added += 1

    # 3. Guard all 6 Damaged901 Moaner groan hooks with !Source_IsWitchKing [0x30600000]
    d901_hooks = (
        0xA0D007DB,  # dx_pr_gn_Damaged901Long
        0xA0D02AFE,  # dx_pr_gn_Damaged901Med
        0xA0D07243,  # dx_pr_gn_Damaged901Short
        0xA0D03F8B,  # dx_pr_gn_Damaged901Short_intro
        0xA0D031DC,  # dx_n_cbt_Damaged901
        0xA0D03EF0,  # dx_n_1ln_Damaged901
    )
    d901_guarded = 0
    for href in d901_hooks:
        conds = [x for x in mg.get_array(href, 0x2CBF6390) if x != NONE]
        if not_wk_cond not in conds:
            conds.append(not_wk_cond)
            assert mg.set_array(href, 0x2CBF6390, conds)
            d901_guarded += 1

    return {
        "v65_pr_anim_total": len(pr_anim_keys),
        "v65_pr_anim_added": anim_added,
        "v65_pr_dlg_total": len(pr_dlg_keys),
        "v65_pr_dlg_added": dlg_added,
        "v65_d901_guarded": d901_guarded,
    }


def patch_v66_wk_showdown_fix(mg: MutableGadb) -> dict[str, int]:
    """v66: Fix WK Showdown animation fields, add cloned ADs with Presentation tag,
    expand PR_* keys (+13 = 42 total), promote 0xA0D000EE right after PR_Dialog_*,
    promote 0xA0D000EF to index 0 on all 29 PR_Dialog_* keys, and guard all 31
    competing Arena/Ambush/Showdown dialog hooks with !Source_IsWitchKing [0x30600000].

    Zero changes to Balrog, Isildur, Sisters, Suladan, Helm, or vanilla Orcs.
    """
    NONE = 0xFFFFFFFF
    not_wk_cond = 0x30600000
    wk_anim_hook = 0xA0D000EE
    wk_dlg_hook = 0xA0D000EF

    # 1. Clone 5 approved CombatAttackAnimationData into zero-xref dc=54 orphans & set 0xF304610B=Presentation
    pres_atom = mg.append_string_atom("Presentation")
    atk_ad_pairs = (
        (0x58F000B7, 0x08903CE9, 0x0890035D),  # #12 Naz_shwdn_dx_BlS03_040_020_Nazgul
        (0x58F000EC, 0x0890244A, 0x08900A38),  # #15 Nazgul_shwdn_FromKneel_3
        (0x58F00112, 0x089013C7, 0x08901ACA),  # #13 Nazgul_shwdn_WalkForward_1
        (0x58F002C8, 0x089006BA, 0x0890219B),  # #04 Naz_Isildur_Taunt_Long
        (0x58F0034D, 0x089031B0, 0x08903710),  # #03 Naz_Isildur_Taunt_Short
    )
    ad_cloned = 0
    for atk_ref, src_ad, dst_ad in atk_ad_pairs:
        claim_orphan(dst_ad, "witchking")
        mg.clone_record_from(dst_ad, src_ad)
        assert mg.set_scalar(dst_ad, 0xF304610B, pres_atom)
        # Copy the 4 mandatory fields from dis_shwdn_Deranged_PsychoCalm_AN [0x58F00ACD]
        # (use set_array because 0x58F041B0 has count=0 for these 4 fields!)
        assert mg.set_array(atk_ref, 0x9E5ECDBE, [0x0C90030D])  # Combat.Category:AI_Bip_Presentation
        assert mg.set_array(atk_ref, 0x02A91C5B, [0x9D400014])  # ActiveShowdownGiven_Distance
        assert mg.set_array(atk_ref, 0xCB52D163, [0x68300000])  # CanBeHitByProjectiles:No
        assert mg.set_array(atk_ref, 0x019C59D3, [0x74700000])  # ClearAllDOTBuffs:Clear
        assert mg.set_array(atk_ref, 0xA7FE524E, [dst_ad])
        ad_cloned += 1

    # 2. All 42 PR_* animation keys (29 v65 + 13 MultiInterject / ShowdownIntro / TraitShowdown / TribeFight / RangedImmune)
    #    Move 0xA0D000EE right after any leading PR_Dialog_* hook(s) (never ahead of PR_Dialog_Showdown*).
    pr_anim_keys_all = (
        0xA6E014E4, 0xA6E01C98,  # PR_Ambush_FollowerCheatDeath_{Bundled,Loaded}
        0xA6E013E1, 0xA6E0304A,  # PR_MultiCapper_{Bundled,Loaded}
        0xA6E002C3, 0xA6E0038B,  # PR_MultiStandard_{Bundled,Loaded}
        0xA6E0432C, 0xA6E00F89,  # PR_MultiThreat_{Bundled,Loaded}
        0xA6E0079F, 0xA6E02663,  # PR_PS_ArenaResp_{Bundled,Loaded}
        0xA6E00996, 0xA6E04817,  # PR_PS_Arena_{Bundled,Loaded}
        0xA6E00BA8, 0xA6E01242,  # PR_PS_DuelResp_{Bundled,Loaded}
        0xA6E0165B, 0xA6E015E6,  # PR_PS_Duel_{Bundled,Loaded}
        0xA6E01422, 0xA6E02887,  # PR_Savior_{Bundled,Loaded}
        0xA6E00FFC, 0xA6E02AE2,  # PR_Short_{Bundled,Loaded}
        0xA6E002AA, 0xA6E00E70,  # PR_Showdown_{Bundled,Loaded}
        0xA6E042D5, 0xA6E021CB, 0xA6E01F81,
        0xA6E03A11, 0xA6E03D90,  # PR_Showdown_bodyOnly_{Bundled,Loaded}
        0xA6E041E5, 0xA6E00693,  # PR_ThreatRe_{Bundled,Loaded}
        # 13 new v66 keys (NO PR_OverlordShowdown_*, NO PR_Doppel_*)
        0xA6E037E5, 0xA6E02174,  # PR_MultiInterject_{Loaded,Bundled}
        0xA6E045FB, 0xA6E000DA,  # PR_ShowdownIntro_{Loaded,Bundled}
        0xA6E01526, 0xA6E042FD,  # PR_ShowdownIntro_bodyOnly_{Loaded,Bundled}
        0xA6E02274, 0xA6E03B81,  # PR_TraitShowdownLoop_body_{Loaded,Bundled}
        0xA6E0277C, 0xA6E03D32,  # PR_TraitShowdownExit_{Loaded,Bundled}
        0xA6E02FC2,              # PR_Showdown_VOonly_TribeFight_Bundled
        0xA6E02286, 0xA6E03A22,  # PR_RangedImmune_Showdown_{Loaded,Bundled}
    )
    pr_dlg_dispatch_hooks = {
        0xA0D03E6B, 0xA0D004B9, 0xA0D0695F,  # PR_Dialog_Showdown_Loaded / PS_ArenaResp / ShowdownIntro
    }
    pr_anim_promoted = 0
    for kref in pr_anim_keys_all:
        hooks = [x for x in mg.get_array(kref, 0x4EA9AD00) if x != NONE and x != wk_anim_hook]
        ins_idx = 0
        while ins_idx < len(hooks) and hooks[ins_idx] in pr_dlg_dispatch_hooks:
            ins_idx += 1
        hooks.insert(ins_idx, wk_anim_hook)
        assert mg.set_array(kref, 0x4EA9AD00, hooks)
        pr_anim_promoted += 1

    # 3. Promote 0xA0D000EF to INDEX 0 on all 29 PR_Dialog_* keys
    pr_dlg_keys = (
        0xA6E02C3C, 0xA6E00FE0, 0xA6E032D8, 0xA6E03F11,
        0xA6E04249, 0xA6E02517, 0xA6E01358, 0xA6E036AB,
        0xA6E00933, 0xA6E00915, 0xA6E0031D, 0xA6E03A58,
        0xA6E02413, 0xA6E03159, 0xA6E046E5,
        0xA6E02A7E, 0xA6E020A4, 0xA6E020A5, 0xA6E030EC,
        0xA6E03C30, 0xA6E01112, 0xA6E01113,
        0xA6E03A53, 0xA6E041A5, 0xA6E03344, 0xA6E028D3,
        0xA6E03A98, 0xA6E01A02, 0xA6E029B5,
    )
    pr_dlg_promoted = 0
    for kref in pr_dlg_keys:
        hooks = [x for x in mg.get_array(kref, 0x4EA9AD00) if x != NONE and x != wk_dlg_hook]
        hooks.insert(0, wk_dlg_hook)
        assert mg.set_array(kref, 0x4EA9AD00, hooks)
        pr_dlg_promoted += 1

    # 4. Guard all 31 competing Arena / Ambush / Showdown dialog hooks with !Source_IsWitchKing [0x30600000]
    competing_dlg_hooks = (
        0xA0D0212A, 0xA0D00217, 0xA0D04F0B, 0xA0D0124B,
        0xA0D06698, 0xA0D0061D, 0xA0D04F54, 0xA0D0063B,
        0xA0D066D9, 0xA0D054BC, 0xA0D01EDB, 0xA0D044B0,
        0xA0D037FC, 0xA0D02EC6, 0xA0D0064B, 0xA0D0449F,
        0xA0D0223F, 0xA0D059C8, 0xA0D06EBC, 0xA0D0526C,
        0xA0D01F68, 0xA0D040D6, 0xA0D05270, 0xA0D04008,
        0xA0D04E3A, 0xA0D00E06, 0xA0D0562A, 0xA0D00B54,
        0xA0D01AFD, 0xA0D03B02, 0xA0D03883,
    )
    comp_guarded = 0
    for href in competing_dlg_hooks:
        conds = [x for x in mg.get_array(href, 0x2CBF6390) if x != NONE]
        if not_wk_cond not in conds:
            conds.append(not_wk_cond)
            assert mg.set_array(href, 0x2CBF6390, conds)
            comp_guarded += 1

    return {
        "v66_ad_cloned": ad_cloned,
        "v66_pr_anim_promoted": pr_anim_promoted,
        "v66_pr_dlg_promoted": pr_dlg_promoted,
        "v66_comp_guarded": comp_guarded,
    }


def patch_v67_wk_pres_node_and_hygiene(mg: MutableGadb) -> dict[str, int]:
    """v67:
    1. Hygiene: point 0x30600000 (!Source_IsWitchKing) 0xCADAA2A7 to exact vanilla
       'InvertPassFail' string offset (2794504) instead of appended duplicate (10414332).
    2. Option (a) on WK-exclusive Presentation Node 0x14200094 (ONLY referenced by
       AI_WitchKing.0xB73057C2; normal WK combat attacks live in 0xC016C081):
       enable 0x2306F985 = True (matching all Orc/Olog Showdown Presentation nodes!).
    Zero changes to Balrog, Isildur, Sisters, Suladan, Helm, or 0x0BA039ED (shared).
    """
    assert mg.set_scalar(0x30600000, 0xCADAA2A7, 2794504)
    assert mg.set_scalar(0x14200094, 0x2306F985, 1)
    return {
        "v67_invert_str_off": 2794504,
        "v67_wk_pres_node_2306f985": 1,
    }


def patch_v68_wk_showdown_polish(mg: MutableGadb) -> dict[str, int]:
    """v68: WK-only Showdown animation unlock (NO DLL edits, NO global ELM timer edits).

    1. Clone CombatAttackPostData 0x0BA039ED -> zero-xref orphan 0x0BA00987 (ci=186, dc=55,
       flags=0x00000071), set 0x42C9D8AF=True and 0xFD71EF03=AudioHook.Key:imp_slice [0xA6E02814]
       (matching PsychoCalm 0x0BA010BE), and repoint ONLY the 5 WK Showdown attacks'
       0xF5F56F2A -> [0x0BA00987]. Leaves 0x0BA039ED 100% untouched for the other 4 Nazgul!
    2. Match blend floats on the 5 WK AD clones (0x0890035D/0A38/1ACA/219B/3710) to
       AD:PsychoCalm [0x08903E47]: 0x3B8F5733=0.4, 0x41EE9F8B=0.0.
       NOTE: Do NOT overwrite record header `flags` (0x000005FA/05FB vs 0x00000064):
       in GADB17, `flags & 0xFFFF` stores `descriptor_start >> 8` (table pointer), NOT flags!
    3. Clean WK-exclusive pool Combat.AttackPool:0x52C00030:
       Remove all 4 TOA=0 hijack candidates:
         - 0x58F03600 (AI_WitchKing_Summon_NazGen_Idle_AN / TauntAddBuff_Idle)
         - 0x58F00309 (AI_WitchKing_Summon_NazGen_End_Ph1_AN / TauntAddBuff_End)
         - 0x58F00ED8 (AI_WitchKing_Summon_NazGen_End_Ph2_AN / TauntAddBuff_End)
         - 0x58F03FFD (D3FIN10_15_DomFail_IronWill_TG_AN / preds=[])
       Preserve all 15 TOA=1 vanilla entries + our 5 WK Showdown clones.
       (0x58F025EE AI_Nazgul_Entrance_Loop is not inside 0x52C00030; stays untouched.)
    """
    NONE = 0xFFFFFFFF
    wk_atks = (0x58F000B7, 0x58F000EC, 0x58F00112, 0x58F002C8, 0x58F0034D)
    wk_ads = (0x0890035D, 0x08900A38, 0x08901ACA, 0x0890219B, 0x08903710)

    # 1. Clone WK.f5f5 [0x0BA039ED] -> orphan 0x0BA00987 & add 0x42C9D8AF=1 + 0xFD71EF03=imp_slice
    wk_f5 = claim_orphan(0x0BA00987, "witchking")
    mg.clone_record_from(wk_f5, 0x0BA039ED)
    assert mg.set_scalar(wk_f5, 0x42C9D8AF, 1)           # True (matches PSY 0x0BA010BE)
    assert mg.set_scalar(wk_f5, 0xFD71EF03, 0xA6E02814)  # AudioHook.Key:imp_slice (matches PSY)
    for atk_ref in wk_atks:
        assert mg.set_array(atk_ref, 0xF5F56F2A, [wk_f5])

    # 2. Match 0x3B8F5733=0.4 and 0x41EE9F8B=0.0 on the 5 WK AD clones (preserve descriptor_start!)
    b_04 = f32_word(0.4)
    b_00 = f32_word(0.0)
    for ad_ref in wk_ads:
        assert mg.set_scalar(ad_ref, 0x3B8F5733, b_04)
        assert mg.set_scalar(ad_ref, 0x41EE9F8B, b_00)

    # 3. Clean WK-exclusive Combat.AttackPool:0x52C00030 (remove 4 TOA=0 hijack entries)
    remove_from_pool = {0x58F03600, 0x58F00309, 0x58F00ED8, 0x58F03FFD}
    cur_pool = [x for x in mg.get_array(0x52C00030, 0xE9B632DB) if x != NONE]
    new_pool = [x for x in cur_pool if x not in remove_from_pool]
    removed = [x for x in cur_pool if x in remove_from_pool]
    assert len(removed) == 4, f"Expected 4 removals from 0x52C00030, got {[hex(x) for x in removed]}"
    for atk_ref in wk_atks:
        assert atk_ref in new_pool, f"Missing WK atk 0x{atk_ref:08X} in cleaned 0x52C00030"
    assert mg.set_array(0x52C00030, 0xE9B632DB, new_pool)

    return {
        "v68_wk_f5f5_orphan": wk_f5,
        "v68_ad_blends_updated": len(wk_ads),
        "v68_pool_before": len(cur_pool),
        "v68_pool_after": len(new_pool),
        "v68_pool_removed": len(removed),
    }


def patch_v69_wk_dialogend_and_sync(mg: MutableGadb) -> dict[str, int]:
    """v69: WK Showdown dynamic DialogEnd cut + animation/voice launch sync.

    1. Enable 0x867E6D63=True (bit 2, matching 203/203 dx_pr_ps_* Presentation Dialog.Events
       and trigger dx_Sh03_060b_010_WitchKing [0x8EB0118D]) EXCLUSIVELY on the 9 selected
       Fight Pit / Showdown Dialog.Event records. Leaves combat events (0x8EB028B3 / 0x8EB01A76)
       and all other Dialog.Events untouched.
    2. Move WK animation hook 0xA0D000EE immediately AFTER any leading PR_Dialog_* hook(s)
       on ALL 28 PR_* keys where 0xA0D000EE was at index 0 (including PR_PS_ArenaResp_Loaded
       [0xA6E02663]), matching PR_PS_ArenaResp_Bundled and vanilla Orcs.
    Zero changes to Balrog, Isildur, Sisters, Suladan, Helm, or global Presentation timers.
    """
    NONE = 0xFFFFFFFF
    wk_9_dlgs = (
        0x8EB03FB3,  # dx_Fi01_190b_020_WitchKing
        0x8EB02BD3,  # dx_Fi01_190b_040_WitchKing
        0x8EB00009,  # dx_Fi01_190b_050_WitchKing
        0x8EB0176B,  # dx_Fi01_190b_060_WitchKing
        0x8EB02EFE,  # dx_Fi01_190b_070_WitchKing
        0x8EB02781,  # dx_Fi01_190c_040_WitchKing
        0x8EB03847,  # dx_sbx_FortDefFail_Y3_IL_Witchking
        0x8EB027B5,  # dx_sbx_FortDefFail_Y2_IL_Witchking
        0x8EB02EDA,  # dx_sbx_FortDefFail_Y3_VO_Witchking
    )
    for dref in wk_9_dlgs:
        assert mg.set_scalar(dref, 0x867E6D63, 1), f"Failed 0x867E6D63=1 on 0x{dref:08X}"

    wk_anim_hook = 0xA0D000EE
    pr_keys_all = (
        0xA6E014E4, 0xA6E01C98, 0xA6E013E1, 0xA6E0304A,
        0xA6E002C3, 0xA6E0038B, 0xA6E0432C, 0xA6E00F89,
        0xA6E0079F, 0xA6E02663, 0xA6E00996, 0xA6E04817,
        0xA6E00BA8, 0xA6E01242, 0xA6E0165B, 0xA6E015E6,
        0xA6E01422, 0xA6E02887, 0xA6E00FFC, 0xA6E02AE2,
        0xA6E002AA, 0xA6E00E70, 0xA6E042D5, 0xA6E021CB,
        0xA6E01F81, 0xA6E03A11, 0xA6E03D90, 0xA6E041E5,
        0xA6E00693, 0xA6E037E5, 0xA6E02174, 0xA6E045FB,
        0xA6E000DA, 0xA6E01526, 0xA6E042FD, 0xA6E02274,
        0xA6E03B81, 0xA6E0277C, 0xA6E03D32, 0xA6E02FC2,
        0xA6E02286, 0xA6E03A22,
    )

    def hook_is_pr_dialog(href: int) -> bool:
        row = mg.fg.conn.execute("SELECT COALESCE(name, '') FROM records WHERE ref=?", (href,)).fetchone()
        return bool(row and row[0].startswith("PR_Dialog_"))

    reordered = 0
    for kref in pr_keys_all:
        hooks = [x for x in mg.get_array(kref, 0x4EA9AD00) if x != NONE]
        if wk_anim_hook not in hooks:
            continue
        cur_idx = hooks.index(wk_anim_hook)
        dlg_idxs = [i for i, h in enumerate(hooks) if hook_is_pr_dialog(h)]
        if dlg_idxs and cur_idx < dlg_idxs[0]:
            hooks.pop(cur_idx)
            # Re-find first PR_Dialog_* after removal and insert right after it
            first_dlg = next(i for i, h in enumerate(hooks) if hook_is_pr_dialog(h))
            hooks.insert(first_dlg + 1, wk_anim_hook)
            assert mg.set_array(kref, 0x4EA9AD00, hooks)
            reordered += 1

    return {
        "v69_dlgend_flagged": len(wk_9_dlgs),
        "v69_pr_keys_reordered": reordered,
    }


def patch_v70_wk_dialogend_and_remove_13(mg: MutableGadb) -> dict[str, int]:
    """v70: Dynamic Combatant2_DialogEnd alignment + remove #13 (WalkForward_1).

    1. AudioHook.Action:0x84900245 (WK Showdown dialog action, cloned from combat 0x84904184):
       set 0x6E80C73A=0.0 and 0xB6EEBB3C=0.0 (matching 5/5 vanilla Showdown/Arena actions).
    2. Align all 10 WK Showdown Dialog.Events (trigger 0x8EB0118D + 9 curated lines) to
       vanilla Presentation/Showdown fields:
         0x867E6D63 = True  (bit 2)
         0x96D5312C = True  (bit 3, matches 203/203 dx_pr_ps_* and BlS04/05)
         0x77495903 = 1     (dw 6, matches 203/203 dx_pr_ps_*)
         0x4712593B = 1100.0 / 0xC927856F = 1100.0 (matches 201/203 dx_pr_ps_* and BlS04/05)
       Leaves 0x5338B2FB empty (matches BlS04/05) and combat events (0x8EB028B3 / 0x8EB01A76) untouched.
    3. Remove #13 (Nazgul_shwdn_WalkForward_1, ATK 0x58F00112, choice 0x0E500004) from
       Combat.AttackPool:0x52C00030 and all 4 QS_DualParticipant_* choice groups.
       Leaves #03 (0x58F0034D), #04 (0x58F002C8), #12 (0x58F000B7), #15 (0x58F000EC) intact.
    """
    NONE = 0xFFFFFFFF

    # 1. Reset combat-inherited floats on WK Showdown AudioHook.Action 0x84900245
    assert mg.set_scalar(0x84900245, 0x6E80C73A, f32_word(0.0))
    assert mg.set_scalar(0x84900245, 0xB6EEBB3C, f32_word(0.0))

    # 2. Align all 10 WK Showdown Dialog.Events (trigger + 9 curated lines)
    wk_10_dlgs = (
        0x8EB0118D,  # trigger: dx_Sh03_060b_010_WitchKing
        0x8EB03FB3,  # dx_Fi01_190b_020_WitchKing
        0x8EB02BD3,  # dx_Fi01_190b_040_WitchKing
        0x8EB00009,  # dx_Fi01_190b_050_WitchKing
        0x8EB0176B,  # dx_Fi01_190b_060_WitchKing
        0x8EB02EFE,  # dx_Fi01_190b_070_WitchKing
        0x8EB02781,  # dx_Fi01_190c_040_WitchKing
        0x8EB03847,  # dx_sbx_FortDefFail_Y3_IL_Witchking
        0x8EB027B5,  # dx_sbx_FortDefFail_Y2_IL_Witchking
        0x8EB02EDA,  # dx_sbx_FortDefFail_Y3_VO_Witchking
    )
    f1100 = f32_word(1100.0)
    for dref in wk_10_dlgs:
        assert mg.set_scalar(dref, 0x867E6D63, 1), f"0x867E6D63 failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0x96D5312C, 1), f"0x96D5312C failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0x77495903, 1), f"0x77495903 failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0x4712593B, f1100), f"0x4712593B failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0xC927856F, f1100), f"0xC927856F failed on 0x{dref:08X}"

    # 3. Remove #13 (0x58F00112) from WK-exclusive pool 0x52C00030
    pool = [x for x in mg.get_array(0x52C00030, 0xE9B632DB) if x != NONE]
    assert 0x58F00112 in pool
    new_pool = [x for x in pool if x != 0x58F00112]
    assert mg.set_array(0x52C00030, 0xE9B632DB, new_pool)

    # 4. Remove #13 choice (0x0E500004) from all 4 QS_DualParticipant_* choice groups
    groups_cleaned = 0
    for grp_ref in (0x9BD0003D, 0x9BD0003E, 0x9BD00088, 0x9BD00089):
        cur = [x for x in mg.get_array(grp_ref, 0xA1894FC9) if x != NONE]
        assert 0x0E500004 in cur, f"0x0E500004 missing from 0x{grp_ref:08X}"
        nxt = [x for x in cur if x != 0x0E500004]
        assert mg.set_array(grp_ref, 0xA1894FC9, nxt)
        groups_cleaned += 1

    return {
        "v70_action_zeroed": 0x84900245,
        "v70_dlgs_aligned": len(wk_10_dlgs),
        "v70_pool_size": len(new_pool),
        "v70_qs_groups_cleaned": groups_cleaned,
    }


def patch_v71_isildur_showdown(mg: MutableGadb) -> dict[str, int]:
    """v71: Isildur Showdown / Fight Pit (Campaign only, Option B: 7 anims + 12 curated PT-BR lines).

    Safety note:
    - Does NOT append to ci=137 because named record 0x08904250 is actively referenced by
      Sisters' Teleport_AOE (0x58F00105.0xA7FE524E, inside sisters/suladan/helm lock closures).
      Appending 2 anon records to ci=137 would shift 0x08904250 -> 0x08904252 and break LOCKED_OK
      on 3 locked bosses.
    - Instead, reuses the exact 3 dc=54 AD records freed exclusively by our 3 claimed zero-xref
      orphan Combat.Attack records:
        0x58F002D1 -> 0x0890167A (#14 Naz_shwdn_dx_Bl04_047_010_Isildur, cloned from 0x08900056)
        0x58F004B7 -> 0x08901659 (#18 Nazgul_Isildur_Enraged_Enter,      cloned from 0x08900A24)
        0x58F005AF -> 0x089011BA (#20 dx_BlS04_030_010_Nazgul1,           cloned from 0x08903CE9)
      Zero ci=137 ordinal shift, zero shared AD edits, zero touch to 0x58F00105!
    - Keeps balrog, witchking, suladan, helm, sisters 100% LOCKED_OK.
    - Keeps Isildur normal combat buckets (0x8EB0016A, 0x8EB021FA) untouched.
    - Keeps PR_OverlordShowdown_* and PR_Doppel_* untouched.
    """
    NONE = 0xFFFFFFFF

    # 1. Exclusive Isildur CombatAttackAnimationData clones (3 freed dc=54 ADs, preserve header flags!)
    pres_atom = mg.append_string_atom("Presentation")
    b_04 = f32_word(0.4)
    b_00 = f32_word(0.0)
    is_new_specs = (
        (0x58F002D1, 0x0890167A, 0x08900056, None),                        # #14 Naz_shwdn_dx_Bl04_047_010_Isildur
        (0x58F004B7, 0x08901659, 0x08900A24, None),                        # #18 Nazgul_Isildur_Enraged_Enter
        (0x58F005AF, 0x089011BA, 0x08903CE9, "dx_BlS04_030_010_Nazgul1"),  # #20 dx_BlS04_030_010_Nazgul1
    )
    for _atk_id, dst_ad, src_ad, clip_override in is_new_specs:
        claim_orphan(dst_ad, "isildur")
        mg.clone_record_from(dst_ad, src_ad)
        if clip_override is not None:
            assert mg.set_scalar(dst_ad, 0x87B8EE23, mg.append_string_atom(clip_override))
        assert mg.set_scalar(dst_ad, 0xF304610B, pres_atom)
        assert mg.set_scalar(dst_ad, 0x3B8F5733, b_04)
        assert mg.set_scalar(dst_ad, 0x41EE9F8B, b_00)

    # 2. Exclusive Isildur CombatAttackPostData (f5f5), 3 Combat.Attacks, AttackPool, and Node
    is_f5 = claim_orphan(0x0BA00A3C, "isildur")
    mg.clone_record_from(is_f5, 0x0BA039ED)
    assert mg.set_scalar(is_f5, 0x42C9D8AF, 1)           # True (matches WK 0x0BA00987 & PSY 0x0BA010BE)
    assert mg.set_scalar(is_f5, 0xFD71EF03, 0xA6E02814)  # AudioHook.Key:imp_slice

    wk_toa = 0x9DF00002       # read-only reuse (shared Showdown TOA)
    wk_toa_pred = 0x9E80004D  # read-only reuse (TOA == 0x9DF00002)
    is_new_atks: list[int] = []
    for atk_id, dst_ad, _src_ad, _clip_override in is_new_specs:
        atk = claim_orphan(atk_id, "isildur")
        mg.clone_record_from(atk, 0x58F041B0)  # Nazgul_Showdowns_AN
        assert mg.set_array(atk, 0xA7FE524E, [dst_ad])
        assert mg.set_array(atk, 0xBABC0C3C, [wk_toa_pred])
        # 4 mandatory fields from PsychoCalm_AN [0x58F00ACD] via set_array!
        assert mg.set_array(atk, 0x9E5ECDBE, [0x0C90030D])  # AI_Bip_Presentation
        assert mg.set_array(atk, 0x02A91C5B, [0x9D400014])  # ActiveShowdownGiven_Distance
        assert mg.set_array(atk, 0xCB52D163, [0x68300000])  # CanBeHitByProjectiles:No
        assert mg.set_array(atk, 0x019C59D3, [0x74700000])  # ClearAllDOTBuffs:Clear
        assert mg.set_array(atk, 0xF5F56F2A, [is_f5])
        is_new_atks.append(atk)

    # Clean private AttackPool: 15 TOA=1 vanilla entries from 0x52C0054A + 4 read-only WK + 3 new Isildur = 22
    remove_toa0 = {0x58F03600, 0x58F00309, 0x58F00ED8, 0x58F03FFD}
    wk_reused_atks = [0x58F0034D, 0x58F002C8, 0x58F000B7, 0x58F000EC]  # #03, #04, #12, #15 (read-only)
    is_pres_pool = claim_orphan(0x52C00037, "isildur")
    mg.clone_record_from(is_pres_pool, 0x52C0054A)
    base_pool = [x for x in mg.get_array(is_pres_pool, 0xE9B632DB) if x != NONE and x not in remove_toa0]
    assert len(base_pool) == 15, f"Expected 15 clean TOA=1 entries, got {len(base_pool)}"
    for a in wk_reused_atks + is_new_atks:
        if a not in base_pool:
            base_pool.append(a)
    assert len(base_pool) == 22, f"Expected 22 entries in Isildur pool, got {len(base_pool)}"
    assert mg.set_array(is_pres_pool, 0xE9B632DB, base_pool)

    # Exclusive Presentation Node linked ONLY on AI_Nazgul_Isildur [0x21F00092].0xB73057C2
    is_pres_node = claim_orphan(0x14200081, "isildur")
    mg.clone_record_from(is_pres_node, 0x142004FE)
    assert mg.set_scalar(is_pres_node, 0x2306F985, 1)
    assert mg.set_array(is_pres_node, 0xE6A2E99F, [is_pres_pool])
    assert mg.set_scalar(0x21F00092, 0xB73057C2, is_pres_node)

    # 3. Conditions: Source_IsIsildur + unified !Source_IsShowdownNazgul (WK + Isildur only)
    # Reuse exact vanilla string pool offsets: Nazgul_Isildur=501020, WitchKing=1819756, InvertPassFail=2794504
    STR_ISILDUR = 501020
    STR_WITCHKING = 1819756
    STR_INVERT_PASS_FAIL = 2794504

    gc_isildur = claim_orphan(0x2780002A, "isildur")
    mg.clone_record_from(gc_isildur, 0x2780086F)  # CharModel_Nazgul_WitchKing (dc=7)
    assert mg.set_array(gc_isildur, 0x94E7CD80, [STR_ISILDUR])

    cond_isildur = claim_orphan(0x30600005, "isildur")
    mg.clone_record_from(cond_isildur, 0x3060043E)  # Source_IsWitchKing (dc=4, Normal)
    assert mg.set_scalar(cond_isildur, 0xF9408122, gc_isildur)

    gc_shwdn_naz = claim_orphan(0x27800051, "isildur")
    mg.clone_record_from(gc_shwdn_naz, 0x2780068B)  # CharModel_NazgulNamedAndGen (dc=7)
    assert mg.set_array(gc_shwdn_naz, 0x94E7CD80, [STR_WITCHKING, STR_ISILDUR])

    cond_not_shwdn_naz = claim_orphan(0x30600008, "isildur")
    mg.clone_record_from(cond_not_shwdn_naz, 0x3060043E)
    assert mg.set_scalar(cond_not_shwdn_naz, 0xF9408122, gc_shwdn_naz)
    assert mg.set_scalar(cond_not_shwdn_naz, 0xCADAA2A7, STR_INVERT_PASS_FAIL)

    # Replace !Source_IsWitchKing [0x30600000] -> !Source_IsShowdownNazgul [0x30600008]
    # on all 31 competing Orc dialog hooks + PsychoCalm anim hook [0xA0D041B1] + 6 Damaged901 groan hooks
    hooks_replace = (
        # PsychoCalm animation hook (v64)
        0xA0D041B1,
        # 6 Damaged901 Moaner groan hooks (v65)
        0xA0D007DB, 0xA0D02AFE, 0xA0D07243, 0xA0D03F8B, 0xA0D031DC, 0xA0D03EF0,
        # 31 competing Arena / Ambush / Showdown dialog hooks (v66; 0xA0D06698 & 0xA0D0061D overlap PsychoCalm)
        0xA0D0212A, 0xA0D00217, 0xA0D04F0B, 0xA0D0124B,
        0xA0D06698, 0xA0D0061D, 0xA0D04F54, 0xA0D0063B,
        0xA0D066D9, 0xA0D054BC, 0xA0D01EDB, 0xA0D044B0,
        0xA0D037FC, 0xA0D02EC6, 0xA0D0064B, 0xA0D0449F,
        0xA0D0223F, 0xA0D059C8, 0xA0D06EBC, 0xA0D0526C,
        0xA0D01F68, 0xA0D040D6, 0xA0D05270, 0xA0D04008,
        0xA0D04E3A, 0xA0D00E06, 0xA0D0562A, 0xA0D00B54,
        0xA0D01AFD, 0xA0D03B02, 0xA0D03883,
    )
    replaced_hooks = 0
    for href in hooks_replace:
        conds = [x for x in mg.get_array(href, 0x2CBF6390) if x != NONE]
        assert 0x30600000 in conds, f"Expected 0x30600000 on hook 0x{href:08X}"
        new_conds = [cond_not_shwdn_naz if x == 0x30600000 else x for x in conds]
        assert mg.set_array(href, 0x2CBF6390, new_conds)
        replaced_hooks += 1

    # 4. Isildur dedicated Showdown dialog AudioHook.Action + 2 AudioHook.Hooks (Anim + Dlg)
    is_dlg_act = claim_orphan(0x84900264, "isildur")
    mg.clone_record_from(is_dlg_act, 0x84904184)
    assert mg.set_scalar(is_dlg_act, 0x55D509E8, 0x8EB0339A)  # dx_Fi01_050_010_Isildur (dedicated trigger)
    assert mg.set_scalar(is_dlg_act, 0x6E80C73A, b_00)
    assert mg.set_scalar(is_dlg_act, 0xB6EEBB3C, b_00)

    is_anim_hook = claim_orphan(0xA0D000F0, "isildur")
    mg.clone_record_from(is_anim_hook, 0xA0D041B1)
    assert mg.set_array(is_anim_hook, 0x2CBF6390, [cond_isildur])
    assert mg.set_scalar(is_anim_hook, 0x0B1D03BD, 0x8490021C)  # read-only reuse of TOA=0x9DF00002 action

    is_dlg_hook = claim_orphan(0xA0D000F1, "isildur")
    mg.clone_record_from(is_dlg_hook, 0xA0D041B1)
    assert mg.set_array(is_dlg_hook, 0x2CBF6390, [cond_isildur])
    assert mg.set_scalar(is_dlg_hook, 0x0B1D03BD, is_dlg_act)

    # Insert 0xA0D000F0 right after 0xA0D000EE (and after any PR_Dialog_*) in all 42 Campaign PR_* keys
    pr_anim_keys_all = (
        0xA6E014E4, 0xA6E01C98, 0xA6E013E1, 0xA6E0304A,
        0xA6E002C3, 0xA6E0038B, 0xA6E0432C, 0xA6E00F89,
        0xA6E0079F, 0xA6E02663, 0xA6E00996, 0xA6E04817,
        0xA6E00BA8, 0xA6E01242, 0xA6E0165B, 0xA6E015E6,
        0xA6E01422, 0xA6E02887, 0xA6E00FFC, 0xA6E02AE2,
        0xA6E002AA, 0xA6E00E70, 0xA6E042D5, 0xA6E021CB,
        0xA6E01F81, 0xA6E03A11, 0xA6E03D90, 0xA6E041E5,
        0xA6E00693, 0xA6E037E5, 0xA6E02174, 0xA6E045FB,
        0xA6E000DA, 0xA6E01526, 0xA6E042FD, 0xA6E02274,
        0xA6E03B81, 0xA6E0277C, 0xA6E03D32, 0xA6E02FC2,
        0xA6E02286, 0xA6E03A22,
    )
    pr_anim_added = 0
    for kref in pr_anim_keys_all:
        hooks = [x for x in mg.get_array(kref, 0x4EA9AD00) if x != NONE and x != is_anim_hook]
        assert 0xA0D000EE in hooks, f"Missing 0xA0D000EE on PR key 0x{kref:08X}"
        ins_idx = hooks.index(0xA0D000EE) + 1
        hooks.insert(ins_idx, is_anim_hook)
        assert mg.set_array(kref, 0x4EA9AD00, hooks)
        pr_anim_added += 1

    # Insert 0xA0D000F1 at index 1 (right after 0xA0D000EF, before all Orc hooks) in all 29 Campaign PR_Dialog_* keys
    pr_dlg_keys = (
        0xA6E02C3C, 0xA6E00FE0, 0xA6E032D8, 0xA6E03F11,
        0xA6E04249, 0xA6E02517, 0xA6E01358, 0xA6E036AB,
        0xA6E00933, 0xA6E00915, 0xA6E0031D, 0xA6E03A58,
        0xA6E02413, 0xA6E03159, 0xA6E046E5,
        0xA6E02A7E, 0xA6E020A4, 0xA6E020A5, 0xA6E030EC,
        0xA6E03C30, 0xA6E01112, 0xA6E01113,
        0xA6E03A53, 0xA6E041A5, 0xA6E03344, 0xA6E028D3,
        0xA6E03A98, 0xA6E01A02, 0xA6E029B5,
    )
    pr_dlg_added = 0
    for kref in pr_dlg_keys:
        hooks = [x for x in mg.get_array(kref, 0x4EA9AD00) if x != NONE and x != is_dlg_hook]
        assert hooks and hooks[0] == 0xA0D000EF, f"Expected 0xA0D000EF at index 0 on 0x{kref:08X}"
        hooks.insert(1, is_dlg_hook)
        assert mg.set_array(kref, 0x4EA9AD00, hooks)
        pr_dlg_added += 1

    # 5. Dynamic Combatant2_DialogEnd cut on all 13 Isildur Dialog.Events (trigger + 12 curated lines)
    is_13_dlgs = (
        0x8EB0339A,  # trigger: dx_Fi01_050_010_Isildur
        0x8EB003EB,  # dx_Fi01_060a_020_Isildur
        0x8EB01141,  # dx_Fi01_060a_030_Isildur
        0x8EB01D7C,  # dx_Fi01_060a_040_Isildur
        0x8EB0319A,  # dx_Bl04_040_010_Isildur
        0x8EB03F94,  # dx_Bl04_040_020_Isildur
        0x8EB00A4F,  # dx_Bl04_040_030_Isildur
        0x8EB02F19,  # dx_Bl04_047_010_Isildur
        0x8EB01DB2,  # dx_Bl04_049_020_Isildur
        0x8EB02C44,  # dx_Bl04_049_030_Isildur
        0x8EB0003C,  # dx_Bl04_050_010_Isildur
        0x8EB0297C,  # dx_Bl04_050_011_Isildur
        0x8EB00D78,  # dx_Bl04_050_020_Isildur
    )
    f1100 = f32_word(1100.0)
    for dref in is_13_dlgs:
        assert mg.set_scalar(dref, 0x867E6D63, 1), f"0x867E6D63 failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0x96D5312C, 1), f"0x96D5312C failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0x77495903, 1), f"0x77495903 failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0x4712593B, f1100), f"0x4712593B failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0xC927856F, f1100), f"0xC927856F failed on 0x{dref:08X}"

    return {
        "v71_is_pres_node": is_pres_node,
        "v71_is_pres_pool": is_pres_pool,
        "v71_is_pool_size": len(base_pool),
        "v71_is_f5f5": is_f5,
        "v71_is_ads": [0x0890167A, 0x08901659, 0x089011BA],
        "v71_is_atks": is_new_atks,
        "v71_cond_isildur": cond_isildur,
        "v71_cond_not_shwdn": cond_not_shwdn_naz,
        "v71_hooks_replaced": replaced_hooks,
        "v71_dlg_act": is_dlg_act,
        "v71_pr_anim_added": pr_anim_added,
        "v71_pr_dlg_added": pr_dlg_added,
        "v71_dlgs_aligned": len(is_13_dlgs),
    }


def patch_v72_suladan_showdown(mg: MutableGadb) -> dict[str, int]:
    """v72: Suladan / Ar-Pharazon Showdown / Fight Pit (Campaign only, 10 anims + 8 curated PT-BR lines).

    - ZERO append in ci=137; ZERO touch to 0x08904250 (0x58F00105 Sisters Teleport_AOE).
    - Reuses 3 zero-xref orphan Combat.Attack + paired dc=54 AD pairs:
        S01 (Nazgul_ArPharazon_Curse_AoE_Decimate_Faster, from 0x08901812) -> ATK 0x58F000C8 / AD 0x08901FBA
        S03 (Nazgul_ArPharazon_PlaceCurseTraps,           from 0x08903EBD) -> ATK 0x58F000C9 / AD 0x08901346
        S04 (NazGen_KneelRise_Entrance_01,                from 0x089000F1) -> ATK 0x58F002E7 / AD 0x0890068B
      NOTE: Model ATK 0x58F041B0 -> CombatAttackData 0x93201CAD already has NONE for
      collider (0x60588577), AOE (0x000D18EF), launcher (0xB1B44A0F), cluster (0xB66BE779),
      damage (0x363AEA4F), and alignment override (0x5921EC7F), neutralizing SHOOT/APPLYDAMAGE
      in Presentation mode without repacking .anix files.
    - Reuses 7 read-only Showdown attacks (WK #03/#04/#12/#15 + Isildur #14/#18/#20).
    - Keeps balrog, witchking, isildur, sisters, helm 100% LOCKED_OK.
    - Keeps combat buckets 0x8EB02D53 & 0x8EB0026C and PR_OverlordShowdown_* / PR_Doppel_* untouched.
    """
    NONE = 0xFFFFFFFF

    # 1. Exclusive Suladan CombatAttackAnimationData clones (3 freed dc=54 ADs, preserve header flags!)
    pres_atom = mg.append_string_atom("Presentation")
    b_04 = f32_word(0.4)
    b_00 = f32_word(0.0)
    sul_new_specs = (
        (0x58F000C8, 0x08901FBA, 0x08901812),  # S01 Nazgul_ArPharazon_Curse_AoE_Decimate_Faster
        (0x58F000C9, 0x08901346, 0x08903EBD),  # S03 Nazgul_ArPharazon_PlaceCurseTraps
        (0x58F002E7, 0x0890068B, 0x089000F1),  # S04 NazGen_KneelRise_Entrance_01
    )
    for _atk_id, dst_ad, src_ad in sul_new_specs:
        claim_orphan(dst_ad, "suladan")
        mg.clone_record_from(dst_ad, src_ad)
        assert mg.set_scalar(dst_ad, 0xF304610B, pres_atom)
        assert mg.set_scalar(dst_ad, 0x3B8F5733, b_04)
        assert mg.set_scalar(dst_ad, 0x41EE9F8B, b_00)

    # 2. Exclusive Suladan CombatAttackPostData (f5f5), 3 Combat.Attacks, AttackPool (25), and Node
    sul_f5 = claim_orphan(0x0BA01824, "suladan")
    mg.clone_record_from(sul_f5, 0x0BA039ED)
    assert mg.set_scalar(sul_f5, 0x42C9D8AF, 1)           # True (matches WK/IS/PSY)
    assert mg.set_scalar(sul_f5, 0xFD71EF03, 0xA6E02814)  # AudioHook.Key:imp_slice

    wk_toa_pred = 0x9E80004D  # read-only reuse (TOA == 0x9DF00002)
    sul_new_atks: list[int] = []
    for atk_id, dst_ad, _src_ad in sul_new_specs:
        atk = claim_orphan(atk_id, "suladan")
        mg.clone_record_from(atk, 0x58F041B0)  # Nazgul_Showdowns_AN (CombatAttackData 0x93201CAD = all NONE)
        assert mg.set_array(atk, 0xA7FE524E, [dst_ad])
        assert mg.set_array(atk, 0xBABC0C3C, [wk_toa_pred])
        assert mg.set_array(atk, 0x9E5ECDBE, [0x0C90030D])  # AI_Bip_Presentation
        assert mg.set_array(atk, 0x02A91C5B, [0x9D400014])  # ActiveShowdownGiven_Distance
        assert mg.set_array(atk, 0xCB52D163, [0x68300000])  # CanBeHitByProjectiles:No
        assert mg.set_array(atk, 0x019C59D3, [0x74700000])  # ClearAllDOTBuffs:Clear
        assert mg.set_array(atk, 0xF5F56F2A, [sul_f5])
        sul_new_atks.append(atk)

    # Clean private AttackPool: 15 TOA=1 vanilla entries + 7 read-only WK/IS + 3 new Suladan = 25
    remove_toa0 = {0x58F03600, 0x58F00309, 0x58F00ED8, 0x58F03FFD}
    reused_atks = [
        0x58F0034D, 0x58F002C8, 0x58F000B7, 0x58F000EC,  # WK #03, #04, #12, #15 (read-only)
        0x58F002D1, 0x58F004B7, 0x58F005AF,              # IS #14, #18, #20 (read-only)
    ]
    sul_pres_pool = claim_orphan(0x52C00038, "suladan")
    mg.clone_record_from(sul_pres_pool, 0x52C0054A)
    base_pool = [x for x in mg.get_array(sul_pres_pool, 0xE9B632DB) if x != NONE and x not in remove_toa0]
    assert len(base_pool) == 15, f"Expected 15 clean TOA=1 entries, got {len(base_pool)}"
    for a in reused_atks + sul_new_atks:
        if a not in base_pool:
            base_pool.append(a)
    assert len(base_pool) == 25, f"Expected 25 entries in Suladan pool, got {len(base_pool)}"
    assert mg.set_array(sul_pres_pool, 0xE9B632DB, base_pool)

    # Exclusive Presentation Node linked ONLY on AI_Nazgul_ArPharazon [0x21F0009E].0xB73057C2
    sul_pres_node = claim_orphan(0x142000D5, "suladan")
    mg.clone_record_from(sul_pres_node, 0x142004FE)
    assert mg.set_scalar(sul_pres_node, 0x2306F985, 1)
    assert mg.set_array(sul_pres_node, 0xE6A2E99F, [sul_pres_pool])
    assert mg.set_scalar(0x21F0009E, 0xB73057C2, sul_pres_node)

    # 3. Conditions: Source_IsSuladan + expand !Source_IsShowdownNazgul [0x27800051] -> WK + Isildur + Suladan
    STR_WITCHKING = 1819756
    STR_ISILDUR = 501020
    STR_SULADAN = 504024

    gc_suladan = claim_orphan(0x278000B4, "suladan")
    mg.clone_record_from(gc_suladan, 0x2780086F)  # CharModel_Nazgul_WitchKing (dc=7)
    assert mg.set_array(gc_suladan, 0x94E7CD80, [STR_SULADAN])

    cond_suladan = claim_orphan(0x3060000C, "suladan")
    mg.clone_record_from(cond_suladan, 0x3060043E)  # Source_IsWitchKing (dc=4, Normal)
    assert mg.set_scalar(cond_suladan, 0xF9408122, gc_suladan)

    # Expand existing 0x27800051 (!Source_IsShowdownNazgul, 0 lock overlaps across all 6 bosses)
    assert mg.set_array(0x27800051, 0x94E7CD80, [STR_WITCHKING, STR_ISILDUR, STR_SULADAN])

    # 4. Suladan dedicated silent Showdown AudioHook.Action + 2 AudioHook.Hooks (Anim + Dlg)
    sul_dlg_act = claim_orphan(0x84900317, "suladan")
    mg.clone_record_from(sul_dlg_act, 0x84904184)
    assert mg.set_scalar(sul_dlg_act, 0x55D509E8, 0x8EB01BBD)  # dx_Bl015_030_320_Suladan (silent trigger)
    assert mg.set_scalar(sul_dlg_act, 0x6E80C73A, b_00)
    assert mg.set_scalar(sul_dlg_act, 0xB6EEBB3C, b_00)

    sul_anim_hook = claim_orphan(0xA0D000F2, "suladan")
    mg.clone_record_from(sul_anim_hook, 0xA0D041B1)
    assert mg.set_array(sul_anim_hook, 0x2CBF6390, [cond_suladan])
    assert mg.set_scalar(sul_anim_hook, 0x0B1D03BD, 0x8490021C)  # read-only reuse of TOA=0x9DF00002 action

    sul_dlg_hook = claim_orphan(0xA0D000F3, "suladan")
    mg.clone_record_from(sul_dlg_hook, 0xA0D041B1)
    assert mg.set_array(sul_dlg_hook, 0x2CBF6390, [cond_suladan])
    assert mg.set_scalar(sul_dlg_hook, 0x0B1D03BD, sul_dlg_act)

    # Insert 0xA0D000F2 right after 0xA0D000F0 (and after any PR_Dialog_*) in all 42 Campaign PR_* keys
    pr_anim_keys_all = (
        0xA6E014E4, 0xA6E01C98, 0xA6E013E1, 0xA6E0304A,
        0xA6E002C3, 0xA6E0038B, 0xA6E0432C, 0xA6E00F89,
        0xA6E0079F, 0xA6E02663, 0xA6E00996, 0xA6E04817,
        0xA6E00BA8, 0xA6E01242, 0xA6E0165B, 0xA6E015E6,
        0xA6E01422, 0xA6E02887, 0xA6E00FFC, 0xA6E02AE2,
        0xA6E002AA, 0xA6E00E70, 0xA6E042D5, 0xA6E021CB,
        0xA6E01F81, 0xA6E03A11, 0xA6E03D90, 0xA6E041E5,
        0xA6E00693, 0xA6E037E5, 0xA6E02174, 0xA6E045FB,
        0xA6E000DA, 0xA6E01526, 0xA6E042FD, 0xA6E02274,
        0xA6E03B81, 0xA6E0277C, 0xA6E03D32, 0xA6E02FC2,
        0xA6E02286, 0xA6E03A22,
    )
    pr_anim_added = 0
    for kref in pr_anim_keys_all:
        hooks = [x for x in mg.get_array(kref, 0x4EA9AD00) if x != NONE and x != sul_anim_hook]
        assert 0xA0D000F0 in hooks, f"Missing 0xA0D000F0 on PR key 0x{kref:08X}"
        ins_idx = hooks.index(0xA0D000F0) + 1
        hooks.insert(ins_idx, sul_anim_hook)
        assert mg.set_array(kref, 0x4EA9AD00, hooks)
        pr_anim_added += 1

    # Insert 0xA0D000F3 at index 2 (right after 0xA0D000F1, before all Orc hooks) in all 29 Campaign PR_Dialog_* keys
    pr_dlg_keys = (
        0xA6E02C3C, 0xA6E00FE0, 0xA6E032D8, 0xA6E03F11,
        0xA6E04249, 0xA6E02517, 0xA6E01358, 0xA6E036AB,
        0xA6E00933, 0xA6E00915, 0xA6E0031D, 0xA6E03A58,
        0xA6E02413, 0xA6E03159, 0xA6E046E5,
        0xA6E02A7E, 0xA6E020A4, 0xA6E020A5, 0xA6E030EC,
        0xA6E03C30, 0xA6E01112, 0xA6E01113,
        0xA6E03A53, 0xA6E041A5, 0xA6E03344, 0xA6E028D3,
        0xA6E03A98, 0xA6E01A02, 0xA6E029B5,
    )
    pr_dlg_added = 0
    for kref in pr_dlg_keys:
        hooks = [x for x in mg.get_array(kref, 0x4EA9AD00) if x != NONE and x != sul_dlg_hook]
        assert len(hooks) >= 2 and hooks[1] == 0xA0D000F1, f"Expected 0xA0D000F1 at index 1 on 0x{kref:08X}"
        hooks.insert(2, sul_dlg_hook)
        assert mg.set_array(kref, 0x4EA9AD00, hooks)
        pr_dlg_added += 1

    # 5. Dynamic Combatant2_DialogEnd cut on all 9 Suladan Dialog.Events (silent trigger + 8 curated lines)
    sul_9_dlgs = (
        0x8EB01BBD,  # silent trigger: dx_Bl015_030_320_Suladan
        0x8EB03D82,  # dx_Bl015_030_010_Suladan
        0x8EB00CB5,  # dx_Bl015_030_280_Suladan
        0x8EB019EB,  # dx_Bl015_030_290_Suladan
        0x8EB00164,  # dx_Bl015_030_300_Suladan
        0x8EB02978,  # dx_Bl015_030_330_Suladan
        0x8EB019D7,  # dx_Bl015_030_240_Suladan
        0x8EB0420E,  # dx_Bl015_030_270_Suladan
        0x8EB00E57,  # dx_Bl015_030_310_Suladan
    )
    f1100 = f32_word(1100.0)
    for dref in sul_9_dlgs:
        assert mg.set_scalar(dref, 0x867E6D63, 1), f"0x867E6D63 failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0x96D5312C, 1), f"0x96D5312C failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0x77495903, 1), f"0x77495903 failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0x4712593B, f1100), f"0x4712593B failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0xC927856F, f1100), f"0xC927856F failed on 0x{dref:08X}"

    return {
        "v72_sul_pres_node": sul_pres_node,
        "v72_sul_pres_pool": sul_pres_pool,
        "v72_sul_pool_size": len(base_pool),
        "v72_sul_f5f5": sul_f5,
        "v72_sul_ads": [0x08901FBA, 0x08901346, 0x0890068B],
        "v72_sul_atks": sul_new_atks,
        "v72_cond_suladan": cond_suladan,
        "v72_dlg_act": sul_dlg_act,
        "v72_pr_anim_added": pr_anim_added,
        "v72_pr_dlg_added": pr_dlg_added,
        "v72_dlgs_aligned": len(sul_9_dlgs),
    }


def patch_v73_helm_showdown(mg: MutableGadb) -> dict[str, int]:
    """v73: Helm Hammerhand Showdown / Fight Pit (Campaign only, 12 anims + 15 curated PT-BR lines).

    - ZERO append in ci=137; ZERO touch to 0x08904250 (0x58F00105 Sisters Teleport_AOE).
    - Reuses 4 zero-xref orphan Combat.Attack + paired dc=54 AD pairs:
        H01 (NazHam_SummonGhul,         from 0x089032C0) -> ATK 0x58F002E8 / AD 0x089032D2
        H02 (NazHam_Ranged_SummonGhuls, from 0x089032C0) -> ATK 0x58F00318 / AD 0x089017D2
        H04 (NazHam_Ranged_PullPlayer,  from 0x089005C2) -> ATK 0x58F005C6 / AD 0x0890381A
        H05 (Naz_Ham_Combat_Walk2Idle,  from 0x089032C0) -> ATK 0x58F005F1 / AD 0x08903B3A
    - Reuses 8 read-only Showdown attacks:
        WK #03/#04/#12/#15 (0x58F0034D/02C8/00B7/00EC)
        IS #18 (0x58F004B7) -- #14 & #20 excluded (21s-28s)
        SUL S01/S03/S04 (0x58F000C8/00C9/02E7)
    - Inherits CombatAttackData 0x932035ed (100% NONE for collider/AOE/launcher/damage) from 0x58F041B0.
    - Keeps balrog, witchking, isildur, sisters, suladan 100% LOCKED_OK.
    - Keeps [DRAKE-FIX] (0x54D00038 / 0x09B00000), Ghuls (0x54D0006F), and combat buckets untouched.
    """
    NONE = 0xFFFFFFFF

    # 1. Exclusive Helm CombatAttackAnimationData clones (4 freed dc=54 ADs, preserve header flags!)
    pres_atom = mg.append_string_atom("Presentation")
    b_04 = f32_word(0.4)
    b_00 = f32_word(0.0)
    helm_new_specs = (
        (0x58F002E8, 0x089032D2, 0x089032C0, None),                         # H01 NazHam_SummonGhul
        (0x58F00318, 0x089017D2, 0x089032C0, "NazHam_Ranged_SummonGhuls"),  # H02 NazHam_Ranged_SummonGhuls
        (0x58F005C6, 0x0890381A, 0x089005C2, None),                         # H04 NazHam_Ranged_PullPlayer
        (0x58F005F1, 0x08903B3A, 0x089032C0, "Naz_Ham_Combat_Walk2Idle"),   # H05 Naz_Ham_Combat_Walk2Idle
    )
    for _atk_id, dst_ad, src_ad, clip_override in helm_new_specs:
        claim_orphan(dst_ad, "helm")
        mg.clone_record_from(dst_ad, src_ad)
        if clip_override is not None:
            assert mg.set_scalar(dst_ad, 0x87B8EE23, mg.append_string_atom(clip_override))
        assert mg.set_scalar(dst_ad, 0xF304610B, pres_atom)
        assert mg.set_scalar(dst_ad, 0x3B8F5733, b_04)
        assert mg.set_scalar(dst_ad, 0x41EE9F8B, b_00)

    # 2. Exclusive Helm CombatAttackPostData (f5f5), 4 Combat.Attacks, AttackPool (27), and Node
    helm_f5 = claim_orphan(0x0BA01B52, "helm")
    mg.clone_record_from(helm_f5, 0x0BA039ED)
    assert mg.set_scalar(helm_f5, 0x42C9D8AF, 1)           # True (matches WK/IS/SUL/PSY)
    assert mg.set_scalar(helm_f5, 0xFD71EF03, 0xA6E02814)  # AudioHook.Key:imp_slice

    wk_toa_pred = 0x9E80004D  # read-only reuse (TOA == 0x9DF00002)
    helm_new_atks: list[int] = []
    for atk_id, dst_ad, _src_ad, _clip_override in helm_new_specs:
        atk = claim_orphan(atk_id, "helm")
        mg.clone_record_from(atk, 0x58F041B0)  # Nazgul_Showdowns_AN (cad 0x932035ed = all NONE)
        assert mg.set_array(atk, 0xA7FE524E, [dst_ad])
        assert mg.set_array(atk, 0xBABC0C3C, [wk_toa_pred])
        assert mg.set_array(atk, 0x9E5ECDBE, [0x0C90030D])  # AI_Bip_Presentation
        assert mg.set_array(atk, 0x02A91C5B, [0x9D400014])  # ActiveShowdownGiven_Distance
        assert mg.set_array(atk, 0xCB52D163, [0x68300000])  # CanBeHitByProjectiles:No
        assert mg.set_array(atk, 0x019C59D3, [0x74700000])  # ClearAllDOTBuffs:Clear
        assert mg.set_array(atk, 0xF5F56F2A, [helm_f5])
        helm_new_atks.append(atk)

    # Clean private AttackPool: 15 TOA=1 vanilla + 8 read-only WK/IS/SUL + 4 new Helm = 27
    remove_toa0 = {0x58F03600, 0x58F00309, 0x58F00ED8, 0x58F03FFD}
    reused_atks = [
        0x58F0034D, 0x58F002C8, 0x58F000B7, 0x58F000EC,  # WK #03, #04, #12, #15 (read-only)
        0x58F004B7,                                      # IS #18 (read-only; #14/#20 excluded)
        0x58F000C8, 0x58F000C9, 0x58F002E7,              # SUL S01, S03, S04 (read-only)
    ]
    helm_pres_pool = claim_orphan(0x52C00062, "helm")
    mg.clone_record_from(helm_pres_pool, 0x52C0054A)
    base_pool = [x for x in mg.get_array(helm_pres_pool, 0xE9B632DB) if x != NONE and x not in remove_toa0]
    assert len(base_pool) == 15, f"Expected 15 clean TOA=1 entries, got {len(base_pool)}"
    for a in reused_atks + helm_new_atks:
        if a not in base_pool:
            base_pool.append(a)
    assert len(base_pool) == 27, f"Expected 27 entries in Helm pool, got {len(base_pool)}"
    assert mg.set_array(helm_pres_pool, 0xE9B632DB, base_pool)

    # Exclusive Presentation Node linked ONLY on AI_Nazgul_Hammerhand [0x21F00090].0xB73057C2
    helm_pres_node = claim_orphan(0x14200107, "helm")
    mg.clone_record_from(helm_pres_node, 0x142004FE)
    assert mg.set_scalar(helm_pres_node, 0x2306F985, 1)
    assert mg.set_array(helm_pres_node, 0xE6A2E99F, [helm_pres_pool])
    assert mg.set_scalar(0x21F00090, 0xB73057C2, helm_pres_node)

    # 3. Conditions: Source_IsHelm + expand !Source_IsShowdownNazgul [0x27800051] -> WK+IS+SUL+HM
    STR_WITCHKING = 1819756
    STR_ISILDUR = 501020
    STR_SULADAN = 504024
    STR_HELM = 503816

    gc_helm = claim_orphan(0x278000F4, "helm")
    mg.clone_record_from(gc_helm, 0x2780086F)  # CharModel_Nazgul_WitchKing (dc=7)
    assert mg.set_array(gc_helm, 0x94E7CD80, [STR_HELM])

    cond_helm = claim_orphan(0x30600014, "helm")
    mg.clone_record_from(cond_helm, 0x3060043E)  # Source_IsWitchKing (dc=4, Normal)
    assert mg.set_scalar(cond_helm, 0xF9408122, gc_helm)

    # Expand existing 0x27800051 (!Source_IsShowdownNazgul, 0 lock overlaps across all 6 bosses)
    assert mg.set_array(0x27800051, 0x94E7CD80, [STR_WITCHKING, STR_ISILDUR, STR_SULADAN, STR_HELM])

    # 4. Helm dedicated silent Showdown AudioHook.Action + 2 AudioHook.Hooks (Anim + Dlg)
    helm_dlg_act = claim_orphan(0x84900326, "helm")
    mg.clone_record_from(helm_dlg_act, 0x84904184)
    assert mg.set_scalar(helm_dlg_act, 0x55D509E8, 0x8EB02B27)  # dx_Bl02_070_010_Helm (silent trigger)
    assert mg.set_scalar(helm_dlg_act, 0x6E80C73A, b_00)
    assert mg.set_scalar(helm_dlg_act, 0xB6EEBB3C, b_00)

    helm_anim_hook = claim_orphan(0xA0D000F4, "helm")
    mg.clone_record_from(helm_anim_hook, 0xA0D041B1)
    assert mg.set_array(helm_anim_hook, 0x2CBF6390, [cond_helm])
    assert mg.set_scalar(helm_anim_hook, 0x0B1D03BD, 0x8490021C)  # read-only reuse of TOA=0x9DF00002 action

    helm_dlg_hook = claim_orphan(0xA0D000F5, "helm")
    mg.clone_record_from(helm_dlg_hook, 0xA0D041B1)
    assert mg.set_array(helm_dlg_hook, 0x2CBF6390, [cond_helm])
    assert mg.set_scalar(helm_dlg_hook, 0x0B1D03BD, helm_dlg_act)

    # Insert 0xA0D000F4 right after 0xA0D000F2 (and after any PR_Dialog_*) in all 42 Campaign PR_* keys
    pr_anim_keys_all = (
        0xA6E014E4, 0xA6E01C98, 0xA6E013E1, 0xA6E0304A,
        0xA6E002C3, 0xA6E0038B, 0xA6E0432C, 0xA6E00F89,
        0xA6E0079F, 0xA6E02663, 0xA6E00996, 0xA6E04817,
        0xA6E00BA8, 0xA6E01242, 0xA6E0165B, 0xA6E015E6,
        0xA6E01422, 0xA6E02887, 0xA6E00FFC, 0xA6E02AE2,
        0xA6E002AA, 0xA6E00E70, 0xA6E042D5, 0xA6E021CB,
        0xA6E01F81, 0xA6E03A11, 0xA6E03D90, 0xA6E041E5,
        0xA6E00693, 0xA6E037E5, 0xA6E02174, 0xA6E045FB,
        0xA6E000DA, 0xA6E01526, 0xA6E042FD, 0xA6E02274,
        0xA6E03B81, 0xA6E0277C, 0xA6E03D32, 0xA6E02FC2,
        0xA6E02286, 0xA6E03A22,
    )
    pr_anim_added = 0
    for kref in pr_anim_keys_all:
        hooks = [x for x in mg.get_array(kref, 0x4EA9AD00) if x != NONE and x != helm_anim_hook]
        assert 0xA0D000F2 in hooks, f"Missing 0xA0D000F2 on PR key 0x{kref:08X}"
        ins_idx = hooks.index(0xA0D000F2) + 1
        hooks.insert(ins_idx, helm_anim_hook)
        assert mg.set_array(kref, 0x4EA9AD00, hooks)
        pr_anim_added += 1

    # Insert 0xA0D000F5 at index 3 (right after 0xA0D000F3, before all Orc hooks) in all 29 Campaign PR_Dialog_* keys
    pr_dlg_keys = (
        0xA6E02C3C, 0xA6E00FE0, 0xA6E032D8, 0xA6E03F11,
        0xA6E04249, 0xA6E02517, 0xA6E01358, 0xA6E036AB,
        0xA6E00933, 0xA6E00915, 0xA6E0031D, 0xA6E03A58,
        0xA6E02413, 0xA6E03159, 0xA6E046E5,
        0xA6E02A7E, 0xA6E020A4, 0xA6E020A5, 0xA6E030EC,
        0xA6E03C30, 0xA6E01112, 0xA6E01113,
        0xA6E03A53, 0xA6E041A5, 0xA6E03344, 0xA6E028D3,
        0xA6E03A98, 0xA6E01A02, 0xA6E029B5,
    )
    pr_dlg_added = 0
    for kref in pr_dlg_keys:
        hooks = [x for x in mg.get_array(kref, 0x4EA9AD00) if x != NONE and x != helm_dlg_hook]
        assert len(hooks) >= 3 and hooks[2] == 0xA0D000F3, f"Expected 0xA0D000F3 at index 2 on 0x{kref:08X}"
        hooks.insert(3, helm_dlg_hook)
        assert mg.set_array(kref, 0x4EA9AD00, hooks)
        pr_dlg_added += 1

    # 5. Dynamic Combatant2_DialogEnd cut on all 16 Helm Dialog.Events (silent trigger + 15 curated lines)
    helm_16_dlgs = (
        0x8EB02B27,  # silent trigger: dx_Bl02_070_010_Helm
        0x8EB0330B,  # dx_Bl02_050_010_Helm
        0x8EB005CE,  # dx_Bl02_080_010_Helm
        0x8EB022C3,  # dx_Bl02_090_010_Helm
        0x8EB01DAB,  # dx_Bl03_057a_040_Helm
        0x8EB027D5,  # dx_Bl03_040_010_Helm
        0x8EB03EBD,  # dx_Bl03_040_020_Helm
        0x8EB01373,  # dx_Bl03_040_030_Helm
        0x8EB001F4,  # dx_Bl03_050_010_Helm
        0x8EB01887,  # dx_Bl03_050_020_Helm
        0x8EB02DDA,  # dx_Bl03_053a_010_Helm
        0x8EB001FD,  # dx_Bl03_053a_020_Helm
        0x8EB0188D,  # dx_Bl03_053a_030_Helm
        0x8EB01BEE,  # dx_Bl03_057a_010_Helm
        0x8EB03304,  # dx_Bl03_057a_020_Helm
        0x8EB00852,  # dx_Bl03_057a_030_Helm
    )
    f1100 = f32_word(1100.0)
    for dref in helm_16_dlgs:
        assert mg.set_scalar(dref, 0x867E6D63, 1), f"0x867E6D63 failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0x96D5312C, 1), f"0x96D5312C failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0x77495903, 1), f"0x77495903 failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0x4712593B, f1100), f"0x4712593B failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0xC927856F, f1100), f"0xC927856F failed on 0x{dref:08X}"

    return {
        "v73_helm_pres_node": helm_pres_node,
        "v73_helm_pres_pool": helm_pres_pool,
        "v73_helm_pool_size": len(base_pool),
        "v73_helm_f5f5": helm_f5,
        "v73_helm_ads": [0x089032D2, 0x089017D2, 0x0890381A, 0x08903B3A],
        "v73_helm_atks": helm_new_atks,
        "v73_cond_helm": cond_helm,
        "v73_dlg_act": helm_dlg_act,
        "v73_pr_anim_added": pr_anim_added,
        "v73_pr_dlg_added": pr_dlg_added,
        "v73_dlgs_aligned": len(helm_16_dlgs),
    }


def patch_v74_sisters_and_shared_nazgul_showdown(mg: MutableGadb) -> dict[str, int]:
    """v74: Nazgul Sisters Showdown / Fight Pit (Campaign only) + Unified 16-anim Showdown pool across the 5 Nazgul ONLY.

    - ZERO append in ci=137; ZERO touch to 0x08904250 (0x58F00105 Sisters Teleport_AOE).
    - ZERO touch to Balrog (stays 100% LOCKED_OK), [DRAKE-FIX], Helm Ghuls, Sisters ground-only/5-orb/A-Pose 0x2B800024,
      Garrison Trait-Lock, or Online Siege / Throne Room hooks.
    - Reuses 4 zero-xref orphan Combat.Attack + paired dc=54 AD pairs (T11 discarded — 0x58F0071D/0x089024C5 unallocated):
        T01 (NazSis_Ranged_Curse_Quick_Ground,       from 0x08903325 + clip override!) -> ATK 0x58F00140 / AD 0x089031B6
        T03 (NazSis_Ranged_Curse_Hover_ChargeUp,     from 0x08903325)                   -> ATK 0x58F005F3 / AD 0x08901AB9
        T04 (NazSis_Ranged_ChainAttack_Sever_Remote, from 0x0890094C)                   -> ATK 0x58F006CD / AD 0x08902623
        T07 (NazSis_Quick_HeavyAttack,               from 0x089039D8)                   -> ATK 0x58F006EC / AD 0x08903450
      (Note: 0x089000AE in V48C_DB is 'Troll_Grab_Attempt', so T01 clones clean Sisters AD 0x08903325 + overrides clip!)
    - Unifies all 5 Nazgul private Showdown pools (WK 0x52C00030, IS 0x52C00037, SUL 0x52C00038, HM 0x52C00062, SIS 0x52C00075)
      to EXACTLY 31 entries = 15 clean TOA=1 vanilla + 16 NAZGUL_SHARED_SHOWDOWN_ATKS (no #14/#20/T11, no TauntAddBuff).
    - Adds Sisters Source_IsSisters [0x278000FA/0x30600016], expands !Source_IsShowdownNazgul [0x27800051] to all 6 Nazgul models,
      adds AudioHook.Action [0x84900410 -> 0x8EB03467], Hooks [0xA0D000F6 Anim / 0xA0D000F7 Dlg], and aligns 13 Sisters Dialog.Events.
    """
    NONE = 0xFFFFFFFF

    # 1. Exclusive Sisters CombatAttackAnimationData clones (4 freed dc=54 ADs, preserve header flags!)
    pres_atom = mg.append_string_atom("Presentation")
    b_04 = f32_word(0.4)
    b_00 = f32_word(0.0)
    sis_new_specs = (
        (0x58F00140, 0x089031B6, 0x08903325, "NazSis_Ranged_Curse_Quick_Ground"),  # T01
        (0x58F005F3, 0x08901AB9, 0x08903325, None),                                # T03
        (0x58F006CD, 0x08902623, 0x0890094C, None),                                # T04
        (0x58F006EC, 0x08903450, 0x089039D8, None),                                # T07
    )
    for _atk_id, dst_ad, src_ad, clip_override in sis_new_specs:
        claim_orphan(dst_ad, "sisters")
        mg.clone_record_from(dst_ad, src_ad)
        if clip_override is not None:
            assert mg.set_scalar(dst_ad, 0x87B8EE23, mg.append_string_atom(clip_override))
        assert mg.set_scalar(dst_ad, 0xF304610B, pres_atom)
        assert mg.set_scalar(dst_ad, 0x3B8F5733, b_04)
        assert mg.set_scalar(dst_ad, 0x41EE9F8B, b_00)

    # 2. Exclusive Sisters CombatAttackPostData (f5f5), 4 Combat.Attacks, AttackPool (31), and Node
    sis_f5 = claim_orphan(0x0BA00549, "sisters")
    mg.clone_record_from(sis_f5, 0x0BA039ED)
    assert mg.set_scalar(sis_f5, 0x42C9D8AF, 1)           # True (matches WK/IS/SUL/HM/PSY)
    assert mg.set_scalar(sis_f5, 0xFD71EF03, 0xA6E02814)  # AudioHook.Key:imp_slice

    wk_toa_pred = 0x9E80004D  # read-only reuse (TOA == 0x9DF00002)
    sis_new_atks: list[int] = []
    for atk_id, dst_ad, _src_ad, _clip_override in sis_new_specs:
        atk = claim_orphan(atk_id, "sisters")
        mg.clone_record_from(atk, 0x58F041B0)  # Nazgul_Showdowns_AN (cad 0x932035ed = all NONE)
        assert mg.set_array(atk, 0xA7FE524E, [dst_ad])
        assert mg.set_array(atk, 0xBABC0C3C, [wk_toa_pred])
        assert mg.set_array(atk, 0x9E5ECDBE, [0x0C90030D])  # AI_Bip_Presentation
        assert mg.set_array(atk, 0x02A91C5B, [0x9D400014])  # ActiveShowdownGiven_Distance
        assert mg.set_array(atk, 0xCB52D163, [0x68300000])  # CanBeHitByProjectiles:No
        assert mg.set_array(atk, 0x019C59D3, [0x74700000])  # ClearAllDOTBuffs:Clear
        assert mg.set_array(atk, 0xF5F56F2A, [sis_f5])
        sis_new_atks.append(atk)

    # 3. Unified 16-anim Showdown pool shared ONLY among the 5 Nazgul (no #14/#20/T11, no Balrog!)
    remove_toa0 = {0x58F03600, 0x58F00309, 0x58F00ED8, 0x58F03FFD}
    NAZGUL_SHARED_SHOWDOWN_ATKS = [
        0x58F0034D, 0x58F002C8, 0x58F000B7, 0x58F000EC,  # WK #03, #04, #12, #15
        0x58F004B7,                                      # IS #18 (#14/#20 excluded!)
        0x58F000C8, 0x58F000C9, 0x58F002E7,              # SUL S01, S03, S04
        0x58F002E8, 0x58F00318, 0x58F005C6, 0x58F005F1,  # HM H01, H02, H04, H05
        0x58F00140, 0x58F005F3, 0x58F006CD, 0x58F006EC,  # SIS T01, T03, T04, T07
    ]
    assert len(NAZGUL_SHARED_SHOWDOWN_ATKS) == 16

    sis_pres_pool = claim_orphan(0x52C00075, "sisters")
    mg.clone_record_from(sis_pres_pool, 0x52C0054A)
    clean_base_15 = [x for x in mg.get_array(sis_pres_pool, 0xE9B632DB) if x != NONE and x not in remove_toa0]
    assert len(clean_base_15) == 15, f"Expected 15 clean TOA=1 entries, got {len(clean_base_15)}"
    unified_31 = list(clean_base_15) + list(NAZGUL_SHARED_SHOWDOWN_ATKS)
    assert len(unified_31) == 31, f"Expected 31 unified Showdown entries, got {len(unified_31)}"
    assert len(set(unified_31)) == 31, "Duplicate entries in unified_31!"

    # Update ALL 5 Nazgul private Showdown AttackPools (WK, IS, SUL, HM, SIS) to the exact same 31 entries
    nazgul_5_pools = (
        0x52C00030,  # WK
        0x52C00037,  # Isildur
        0x52C00038,  # Suladan
        0x52C00062,  # Helm
        sis_pres_pool,  # Sisters (0x52C00075)
    )
    for p_ref in nazgul_5_pools:
        assert mg.set_array(p_ref, 0xE9B632DB, list(unified_31))

    # Exclusive Presentation Node linked ONLY on AI_Nazgul_Twin [0x21F00073].0xB73057C2
    sis_pres_node = claim_orphan(0x142000B4, "sisters")
    mg.clone_record_from(sis_pres_node, 0x142004FE)
    assert mg.set_scalar(sis_pres_node, 0x2306F985, 1)
    assert mg.set_array(sis_pres_node, 0xE6A2E99F, [sis_pres_pool])
    assert mg.set_scalar(0x21F00073, 0xB73057C2, sis_pres_node)

    # 4. Conditions: Source_IsSisters + expand !Source_IsShowdownNazgul [0x27800051] -> all 6 Nazgul models
    STR_WITCHKING = 1819756
    STR_ISILDUR = 501020
    STR_SULADAN = 504024
    STR_HELM = 503816
    STR_TWIN_1 = 503840
    STR_TWIN_2 = 503860

    gc_sis = claim_orphan(0x278000FA, "sisters")
    mg.clone_record_from(gc_sis, 0x2780086F)  # CharModel_Nazgul_WitchKing (dc=7)
    assert mg.set_array(gc_sis, 0x94E7CD80, [STR_TWIN_1, STR_TWIN_2])

    cond_sis = claim_orphan(0x30600016, "sisters")
    mg.clone_record_from(cond_sis, 0x3060043E)  # Source_IsWitchKing (dc=4, Normal)
    assert mg.set_scalar(cond_sis, 0xF9408122, gc_sis)

    # Expand existing 0x27800051 (!Source_IsShowdownNazgul, 0 lock overlaps across all 6 bosses)
    assert mg.set_array(0x27800051, 0x94E7CD80, [STR_WITCHKING, STR_ISILDUR, STR_SULADAN, STR_HELM, STR_TWIN_1, STR_TWIN_2])

    # 5. Sisters dedicated silent Showdown AudioHook.Action + 2 AudioHook.Hooks (Anim + Dlg)
    sis_dlg_act = claim_orphan(0x84900410, "sisters")
    mg.clone_record_from(sis_dlg_act, 0x84904184)
    assert mg.set_scalar(sis_dlg_act, 0x55D509E8, 0x8EB03467)  # dx_D3FVO_010_010_Nazgul5_RZ (silent trigger)
    assert mg.set_scalar(sis_dlg_act, 0x6E80C73A, b_00)
    assert mg.set_scalar(sis_dlg_act, 0xB6EEBB3C, b_00)

    sis_anim_hook = claim_orphan(0xA0D000F6, "sisters")
    mg.clone_record_from(sis_anim_hook, 0xA0D041B1)
    assert mg.set_array(sis_anim_hook, 0x2CBF6390, [cond_sis])
    assert mg.set_scalar(sis_anim_hook, 0x0B1D03BD, 0x8490021C)  # read-only reuse of TOA=0x9DF00002 action

    sis_dlg_hook = claim_orphan(0xA0D000F7, "sisters")
    mg.clone_record_from(sis_dlg_hook, 0xA0D041B1)
    assert mg.set_array(sis_dlg_hook, 0x2CBF6390, [cond_sis])
    assert mg.set_scalar(sis_dlg_hook, 0x0B1D03BD, sis_dlg_act)

    # Insert 0xA0D000F6 right after 0xA0D000F4 in all 42 Campaign PR_* keys
    pr_anim_keys_all = (
        0xA6E014E4, 0xA6E01C98, 0xA6E013E1, 0xA6E0304A,
        0xA6E002C3, 0xA6E0038B, 0xA6E0432C, 0xA6E00F89,
        0xA6E0079F, 0xA6E02663, 0xA6E00996, 0xA6E04817,
        0xA6E00BA8, 0xA6E01242, 0xA6E0165B, 0xA6E015E6,
        0xA6E01422, 0xA6E02887, 0xA6E00FFC, 0xA6E02AE2,
        0xA6E002AA, 0xA6E00E70, 0xA6E042D5, 0xA6E021CB,
        0xA6E01F81, 0xA6E03A11, 0xA6E03D90, 0xA6E041E5,
        0xA6E00693, 0xA6E037E5, 0xA6E02174, 0xA6E045FB,
        0xA6E000DA, 0xA6E01526, 0xA6E042FD, 0xA6E02274,
        0xA6E03B81, 0xA6E0277C, 0xA6E03D32, 0xA6E02FC2,
        0xA6E02286, 0xA6E03A22,
    )
    pr_anim_added = 0
    for kref in pr_anim_keys_all:
        hooks = [x for x in mg.get_array(kref, 0x4EA9AD00) if x != NONE and x != sis_anim_hook]
        assert 0xA0D000F4 in hooks, f"Missing 0xA0D000F4 on PR key 0x{kref:08X}"
        ins_idx = hooks.index(0xA0D000F4) + 1
        hooks.insert(ins_idx, sis_anim_hook)
        assert mg.set_array(kref, 0x4EA9AD00, hooks)
        pr_anim_added += 1

    # Insert 0xA0D000F7 at index 4 (right after 0xA0D000F5, before all Orc hooks) in all 29 Campaign PR_Dialog_* keys
    pr_dlg_keys = (
        0xA6E02C3C, 0xA6E00FE0, 0xA6E032D8, 0xA6E03F11,
        0xA6E04249, 0xA6E02517, 0xA6E01358, 0xA6E036AB,
        0xA6E00933, 0xA6E00915, 0xA6E0031D, 0xA6E03A58,
        0xA6E02413, 0xA6E03159, 0xA6E046E5,
        0xA6E02A7E, 0xA6E020A4, 0xA6E020A5, 0xA6E030EC,
        0xA6E03C30, 0xA6E01112, 0xA6E01113,
        0xA6E03A53, 0xA6E041A5, 0xA6E03344, 0xA6E028D3,
        0xA6E03A98, 0xA6E01A02, 0xA6E029B5,
    )
    pr_dlg_added = 0
    for kref in pr_dlg_keys:
        hooks = [x for x in mg.get_array(kref, 0x4EA9AD00) if x != NONE and x != sis_dlg_hook]
        assert len(hooks) >= 4 and hooks[3] == 0xA0D000F5, f"Expected 0xA0D000F5 at index 3 on 0x{kref:08X}"
        hooks.insert(4, sis_dlg_hook)
        assert mg.set_array(kref, 0x4EA9AD00, hooks)
        pr_dlg_added += 1

    # 6. Dynamic Combatant2_DialogEnd cut on all 13 Sisters Dialog.Events (silent trigger + 12 curated lines)
    sis_13_dlgs = (
        0x8EB03467,  # silent trigger: dx_D3FVO_010_010_Nazgul5_RZ
        0x8EB0415E,  # dx_Bl01_060_605_Nazgul4
        0x8EB0285E,  # dx_Bl01_060_606_Nazgul4
        0x8EB0150E,  # dx_Bl01_060_670_Nazgul4
        0x8EB03142,  # dx_Bl01_060_720_Nazgul5
        0x8EB03F03,  # dx_Bl01_060_730_Nazgul5
        0x8EB03161,  # dx_Bl01_060_770_Nazgul5
        0x8EB03F3C,  # dx_Bl01_060_780_Nazgul5
        0x8EB009FC,  # dx_Bl01_060_790_Nazgul5
        0x8EB03343,  # dx_Bl01_060_800_Nazgul5
        0x8EB023D9,  # dx_D3FVO_040a_040_Nazgul4
        0x8EB0329D,  # dx_D3FVO_040a_130_Nazgul5
        0x8EB04228,  # dx_Fi01_190a_100_Nazgul5
    )
    f1100 = f32_word(1100.0)
    empty_atom = 76  # verified empty string '' in V48C_DB pool
    for dref in sis_13_dlgs:
        assert mg.set_scalar(dref, 0x867E6D63, 1), f"0x867E6D63 failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0x96D5312C, 1), f"0x96D5312C failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0x77495903, 1), f"0x77495903 failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0x4712593B, f1100), f"0x4712593B failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0xC927856F, f1100), f"0xC927856F failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0x5338B2FB, empty_atom), f"0x5338B2FB failed on 0x{dref:08X}"

    return {
        "v74_sis_pres_node": sis_pres_node,
        "v74_sis_pres_pool": sis_pres_pool,
        "v74_unified_pool_size": len(unified_31),
        "v74_shared_showdowns": len(NAZGUL_SHARED_SHOWDOWN_ATKS),
        "v74_sis_f5f5": sis_f5,
        "v74_sis_ads": [0x089031B6, 0x08901AB9, 0x08902623, 0x08903450],
        "v74_sis_atks": sis_new_atks,
        "v74_cond_sis": cond_sis,
        "v74_dlg_act": sis_dlg_act,
        "v74_pr_anim_added": pr_anim_added,
        "v74_pr_dlg_added": pr_dlg_added,
        "v74_dlgs_aligned": len(sis_13_dlgs),
    }


def patch_v75_balrog_showdown(mg: MutableGadb) -> dict[str, int]:
    """v75: Tar-Goroth / Balrog Showdown / Fight Pit (Campaign only, 100% isolated from the 5 Nazgul!).

    - ZERO append in ci=137; ZERO touch to 0x58F00105 -> 0x08904250 (Sisters Teleport_AOE).
    - ZERO touch to the 5 Nazgul (all stay 100% LOCKED_OK; Sisters subtitle 0xC0EFBE12 stays for post-Balrog polish).
    - ZERO touch to Balrog combat buckets (0x8EB03EDE, 0x8EB005D6, 0x8EB00022), [DRAKE-FIX], Garrison Trait-Lock,
      or Online Siege / Throne Room hooks.
    - Reuses 4 zero-xref orphan Combat.Attack + paired dc=54 AD pairs:
        S01 (Blrg_Shwdwn_Yelling,            from 0x08900EFC)                   -> ATK 0x58F0071D / AD 0x089024C5
        S03 (Blrg_Cmbt_Taunt_F_Long,         from 0x08900EFC + clip override!) -> ATK 0x58F007DE / AD 0x08903B49
        B01 (Blrg_C3_JumpDown_EntranceTaunt, from 0x089015C0)                   -> ATK 0x58F0081D / AD 0x08902C19
        B05 (Blrg_C3_Drake_Stun_Exit,        from native 0x089012EA)            -> ATK 0x58F00829 / AD 0x08901E73
    - Isolated Presentation Node 0x1420010C (cloned from 0x142002A0 preserving 0x9E810EAA=5, 0x9863B9D7=1, 0x190951BF=1;
      setting 0x2306F985=1) -> private AttackPool 0x52C00077 containing ONLY the 4 Balrog attacks.
    - Source_IsBalrog [0x27800107 ('Balrog', off=123388) / 0x3060001A], expands !Source_IsShowdownNazgul [0x27800051]
      to all 7 boss models (0 lock overlap with the 5 Nazgul!), adds Action 0x8490045D -> 0x8EB00042 (0.0/0.0),
      Anim Hook 0xA0D000F8 (42 PR_* keys after 0xA0D000F6), Dlg Hook 0xA0D00132 (29 PR_Dialog_* keys at index 5),
      and aligns all 14 TarGoroth Dialog.Events for Combatant2_DialogEnd dynamic cut.
    """
    NONE = 0xFFFFFFFF

    # 1. 4 Balrog CombatAttackAnimationData clones (dc=54, preserve header flags!)
    pres_atom = mg.append_string_atom("Presentation")
    b_04 = f32_word(0.4)
    b_00 = f32_word(0.0)
    bg_new_specs = (
        (0x58F0071D, 0x089024C5, 0x08900EFC, None),                     # S01 Blrg_Shwdwn_Yelling
        (0x58F007DE, 0x08903B49, 0x08900EFC, "Blrg_Cmbt_Taunt_F_Long"), # S03 Blrg_Cmbt_Taunt_F_Long
        (0x58F0081D, 0x08902C19, 0x089015C0, None),                     # B01 Blrg_C3_JumpDown_EntranceTaunt
        (0x58F00829, 0x08901E73, 0x089012EA, None),                     # B05 Blrg_C3_Drake_Stun_Exit (native AD!)
    )
    for _atk_id, dst_ad, src_ad, clip_override in bg_new_specs:
        claim_orphan(dst_ad, "balrog")
        mg.clone_record_from(dst_ad, src_ad)
        if clip_override is not None:
            assert mg.set_scalar(dst_ad, 0x87B8EE23, mg.append_string_atom(clip_override))
        assert mg.set_scalar(dst_ad, 0xF304610B, pres_atom)
        assert mg.set_scalar(dst_ad, 0x3B8F5733, b_04)
        assert mg.set_scalar(dst_ad, 0x41EE9F8B, b_00)

    # 2. Exclusive Balrog CombatAttackPostData (f5f5), 4 Combat.Attacks, isolated Pool (4), and Node
    bg_f5 = claim_orphan(0x0BA00A91, "balrog")
    mg.clone_record_from(bg_f5, 0x0BA039ED)
    assert mg.set_scalar(bg_f5, 0x42C9D8AF, 1)           # True (matches Nazgul/PSY)
    assert mg.set_scalar(bg_f5, 0xFD71EF03, 0xA6E02814)  # AudioHook.Key:imp_slice

    wk_toa_pred = 0x9E80004D  # read-only reuse (TOA == 0x9DF00002)
    bg_new_atks: list[int] = []
    for atk_id, dst_ad, _src_ad, _clip_override in bg_new_specs:
        atk = claim_orphan(atk_id, "balrog")
        mg.clone_record_from(atk, 0x58F041B0)  # Nazgul_Showdowns_AN (cad 0x932035ed = all NONE)
        assert mg.set_array(atk, 0xA7FE524E, [dst_ad])
        assert mg.set_array(atk, 0xBABC0C3C, [wk_toa_pred])
        assert mg.set_array(atk, 0x9E5ECDBE, [0x0C90030D])  # AI_Bip_Presentation
        assert mg.set_array(atk, 0x02A91C5B, [0x9D400014])  # ActiveShowdownGiven_Distance
        assert mg.set_array(atk, 0xCB52D163, [0x68300000])  # CanBeHitByProjectiles:No
        assert mg.set_array(atk, 0x019C59D3, [0x74700000])  # ClearAllDOTBuffs:Clear
        assert mg.set_array(atk, 0xF5F56F2A, [bg_f5])
        bg_new_atks.append(atk)

    bg_pres_pool = claim_orphan(0x52C00077, "balrog")
    mg.clone_record_from(bg_pres_pool, 0x52C0054A)
    assert mg.set_array(bg_pres_pool, 0xE9B632DB, list(bg_new_atks))

    # Clone from AI_Balrog_Presentations [0x142002A0] preserving 0x9E810EAA=5, 0x9863B9D7=1, 0x190951BF=1
    bg_pres_node = claim_orphan(0x1420010C, "balrog")
    mg.clone_record_from(bg_pres_node, 0x142002A0)
    assert mg.set_scalar(bg_pres_node, 0x2306F985, 1)
    assert mg.set_scalar(bg_pres_node, 0x190951BF, 1)
    assert mg.set_array(bg_pres_node, 0xE6A2E99F, [bg_pres_pool])
    assert mg.set_scalar(0x21F00094, 0xB73057C2, bg_pres_node)

    # 3. Conditions: Source_IsBalrog + expand !Source_IsShowdownNazgul [0x27800051] -> all 7 boss models
    STR_WITCHKING = 1819756
    STR_ISILDUR = 501020
    STR_SULADAN = 504024
    STR_HELM = 503816
    STR_TWIN_1 = 503840
    STR_TWIN_2 = 503860
    STR_BALROG = 123388

    gc_bg = claim_orphan(0x27800107, "balrog")
    mg.clone_record_from(gc_bg, 0x2780086F)  # CharModel_Nazgul_WitchKing (dc=7)
    assert mg.set_array(gc_bg, 0x94E7CD80, [STR_BALROG])

    cond_bg = claim_orphan(0x3060001A, "balrog")
    mg.clone_record_from(cond_bg, 0x3060043E)  # Source_IsWitchKing (dc=4, Normal)
    assert mg.set_scalar(cond_bg, 0xF9408122, gc_bg)

    # Expand 0x27800051 (!Source_IsShowdownNazgul — 0 lock overlaps with all 5 Nazgul!)
    assert mg.set_array(0x27800051, 0x94E7CD80, [STR_WITCHKING, STR_ISILDUR, STR_SULADAN, STR_HELM, STR_TWIN_1, STR_TWIN_2, STR_BALROG])

    # 4. Balrog dedicated silent Showdown AudioHook.Action + 2 AudioHook.Hooks (Anim + Dlg)
    bg_dlg_act = claim_orphan(0x8490045D, "balrog")
    mg.clone_record_from(bg_dlg_act, 0x84904184)
    assert mg.set_scalar(bg_dlg_act, 0x55D509E8, 0x8EB00042)  # dx_Ca02_080b_010_TarGoroth (trigger)
    assert mg.set_scalar(bg_dlg_act, 0x6E80C73A, b_00)
    assert mg.set_scalar(bg_dlg_act, 0xB6EEBB3C, b_00)

    bg_anim_hook = claim_orphan(0xA0D000F8, "balrog")
    mg.clone_record_from(bg_anim_hook, 0xA0D041B1)
    assert mg.set_array(bg_anim_hook, 0x2CBF6390, [cond_bg])
    assert mg.set_scalar(bg_anim_hook, 0x0B1D03BD, 0x8490021C)  # read-only reuse of TOA=0x9DF00002 action

    bg_dlg_hook = claim_orphan(0xA0D00132, "balrog")
    mg.clone_record_from(bg_dlg_hook, 0xA0D041B1)
    assert mg.set_array(bg_dlg_hook, 0x2CBF6390, [cond_bg])
    assert mg.set_scalar(bg_dlg_hook, 0x0B1D03BD, bg_dlg_act)

    # Insert 0xA0D000F8 right after 0xA0D000F6 in all 42 Campaign PR_* keys
    pr_anim_keys_all = (
        0xA6E014E4, 0xA6E01C98, 0xA6E013E1, 0xA6E0304A,
        0xA6E002C3, 0xA6E0038B, 0xA6E0432C, 0xA6E00F89,
        0xA6E0079F, 0xA6E02663, 0xA6E00996, 0xA6E04817,
        0xA6E00BA8, 0xA6E01242, 0xA6E0165B, 0xA6E015E6,
        0xA6E01422, 0xA6E02887, 0xA6E00FFC, 0xA6E02AE2,
        0xA6E002AA, 0xA6E00E70, 0xA6E042D5, 0xA6E021CB,
        0xA6E01F81, 0xA6E03A11, 0xA6E03D90, 0xA6E041E5,
        0xA6E00693, 0xA6E037E5, 0xA6E02174, 0xA6E045FB,
        0xA6E000DA, 0xA6E01526, 0xA6E042FD, 0xA6E02274,
        0xA6E03B81, 0xA6E0277C, 0xA6E03D32, 0xA6E02FC2,
        0xA6E02286, 0xA6E03A22,
    )
    pr_anim_added = 0
    for kref in pr_anim_keys_all:
        hooks = [x for x in mg.get_array(kref, 0x4EA9AD00) if x != NONE and x != bg_anim_hook]
        assert 0xA0D000F6 in hooks, f"Missing 0xA0D000F6 on PR key 0x{kref:08X}"
        ins_idx = hooks.index(0xA0D000F6) + 1
        hooks.insert(ins_idx, bg_anim_hook)
        assert mg.set_array(kref, 0x4EA9AD00, hooks)
        pr_anim_added += 1

    # Insert 0xA0D00132 at index 5 (right after 0xA0D000F7, before all Orc hooks) in all 29 Campaign PR_Dialog_* keys
    pr_dlg_keys = (
        0xA6E02C3C, 0xA6E00FE0, 0xA6E032D8, 0xA6E03F11,
        0xA6E04249, 0xA6E02517, 0xA6E01358, 0xA6E036AB,
        0xA6E00933, 0xA6E00915, 0xA6E0031D, 0xA6E03A58,
        0xA6E02413, 0xA6E03159, 0xA6E046E5,
        0xA6E02A7E, 0xA6E020A4, 0xA6E020A5, 0xA6E030EC,
        0xA6E03C30, 0xA6E01112, 0xA6E01113,
        0xA6E03A53, 0xA6E041A5, 0xA6E03344, 0xA6E028D3,
        0xA6E03A98, 0xA6E01A02, 0xA6E029B5,
    )
    pr_dlg_added = 0
    for kref in pr_dlg_keys:
        hooks = [x for x in mg.get_array(kref, 0x4EA9AD00) if x != NONE and x != bg_dlg_hook]
        assert len(hooks) >= 5 and hooks[4] == 0xA0D000F7, f"Expected 0xA0D000F7 at index 4 on 0x{kref:08X}"
        hooks.insert(5, bg_dlg_hook)
        assert mg.set_array(kref, 0x4EA9AD00, hooks)
        pr_dlg_added += 1

    # 5. Dynamic Combatant2_DialogEnd cut on all 14 TarGoroth Dialog.Events (trigger + 13 roars)
    bg_14_dlgs = (
        0x8EB00042,  # trigger: dx_Ca02_080b_010_TarGoroth
        0x8EB017A1,  # dx_Ca02_080b_020_TarGoroth
        0x8EB02F42,  # dx_Ca02_080b_030_TarGoroth
        0x8EB00409,  # dx_Ca02_080b_040_TarGoroth
        0x8EB01A88,  # dx_Ca02_080b_050_TarGoroth
        0x8EB02D2B,  # dx_Ca03_065a_010_TarGoroth
        0x8EB02BE5,  # dx_Ca03_065b_040_TarGoroth
        0x8EB02CCD,  # dx_Ca03_040b_010_TarGoroth
        0x8EB000B1,  # dx_Ca03_040b_020_TarGoroth
        0x8EB03A1B,  # dx_Ca03_070d_010_TarGoroth
        0x8EB00E25,  # dx_Ca03_070d_020_TarGoroth
        0x8EB02619,  # dx_Ca03_070d_030_TarGoroth
        0x8EB03DB1,  # dx_Ca03_070d_040_TarGoroth
        0x8EB01288,  # dx_Ca03_070d_050_TarGoroth
    )
    f1100 = f32_word(1100.0)
    empty_atom = 76
    for dref in bg_14_dlgs:
        assert mg.set_scalar(dref, 0x867E6D63, 1), f"0x867E6D63 failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0x96D5312C, 1), f"0x96D5312C failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0x77495903, 1), f"0x77495903 failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0x4712593B, f1100), f"0x4712593B failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0xC927856F, f1100), f"0xC927856F failed on 0x{dref:08X}"
        assert mg.set_scalar(dref, 0x5338B2FB, empty_atom), f"0x5338B2FB failed on 0x{dref:08X}"

    return {
        "v75_bg_pres_node": bg_pres_node,
        "v75_bg_pres_pool": bg_pres_pool,
        "v75_bg_pool_size": len(bg_new_atks),
        "v75_bg_f5f5": bg_f5,
        "v75_bg_ads": [0x089024C5, 0x08903B49, 0x08902C19, 0x08901E73],
        "v75_bg_atks": bg_new_atks,
        "v75_cond_bg": cond_bg,
        "v75_dlg_act": bg_dlg_act,
        "v75_pr_anim_added": pr_anim_added,
        "v75_pr_dlg_added": pr_dlg_added,
        "v75_dlgs_aligned": len(bg_14_dlgs),
    }


def patch_v76_sisters_subtitle_polish(mg: MutableGadb) -> dict[str, int]:
    """v76: Minimal 1-field polish — enable subtitle display flag 0xC0EFBE12=1 on Sisters trigger 0x8EB03467.

    ALL other 5 bosses (balrog, witchking, isildur, suladan, helm) remain 100% LOCKED_OK and untouched!
    """
    assert mg.set_scalar(0x8EB03467, 0xC0EFBE12, 1), "Failed to set 0xC0EFBE12=1 on 0x8EB03467"
    return {"v76_sisters_trigger_c0efbe12": 1}


def build_unified(unlocked_bosses: set[str] | None = None, update_locks: set[str] | None = None) -> None:
    t0 = time.perf_counter()
    reset_orphan_claims()
    fg = FastGadb(V48C_DB, V47_IDX)
    mg = MutableGadb(fg)
    stats = patch_witchking(mg)
    stats.update(patch_balrog_boss_stats(mg))
    stats.update(patch_isildur(mg))
    stats.update(patch_sisters(mg))
    stats.update(patch_suladan(mg))
    stats.update(patch_sisters_v49_ccp(mg))
    stats.update(patch_v50_isildur_2pulse_and_nazgul_ccp(mg))
    stats.update(patch_boss_voices_and_sfx(mg))
    stats.update(patch_nazgul_proactive_aggro(mg))
    stats.update(patch_helm_hammerhand(mg))
    stats.update(patch_v57_nazgul_gap_closer(mg))
    stats.update(patch_v61_fight_pit_and_planner(mg))
    stats.update(patch_v62_apose_smartobjects(mg))
    stats.update(patch_v63_ambush_olog_and_wk(mg))
    stats.update(patch_v64_wk_showdown_pilot(mg))
    stats.update(patch_v65_wk_showdown_all_pr_keys(mg))
    stats.update(patch_v66_wk_showdown_fix(mg))
    stats.update(patch_v67_wk_pres_node_and_hygiene(mg))
    stats.update(patch_v68_wk_showdown_polish(mg))
    stats.update(patch_v69_wk_dialogend_and_sync(mg))
    stats.update(patch_v70_wk_dialogend_and_remove_13(mg))
    stats.update(patch_v71_isildur_showdown(mg))
    stats.update(patch_v72_suladan_showdown(mg))
    stats.update(patch_v73_helm_showdown(mg))
    stats.update(patch_v74_sisters_and_shared_nazgul_showdown(mg))
    stats.update(patch_v75_balrog_showdown(mg))
    stats.update(patch_v76_sisters_subtitle_polish(mg))
    flushed = mg.flush()
    out_bytes = fg.build_bytes()

    # Blindagem Criptografica 2.0 gate: abort BEFORE writing any .arch06 if a LOCKED boss changed!
    lock_statuses = verify_frozen_bosses(out_bytes, LOCK_JSON, unlocked_bosses)
    print("PASS [Blindagem Criptografica 2.0]:")
    for bname, bmsg in lock_statuses.items():
        print(f"  {bname:10s}: {bmsg}")

    if update_locks:
        update_lock_file(out_bytes, LOCK_JSON, update_locks, "build_v76_final")
        print(f"UPDATED LOCKFILE {LOCK_JSON} for {sorted(update_locks)}")

    out_db = BUILD_ROOT / "unified" / "database" / "game" / "game.gamedb"
    out_arch = BUILD_ROOT / "BossCaptains_Unified.arch06"
    out_db.parent.mkdir(parents=True, exist_ok=True)
    out_db.write_bytes(out_bytes)
    pack_uncompressed_gamedb_arch06(out_bytes, out_arch)

    dt = time.perf_counter() - t0
    arch_sha = hashlib.sha256(out_arch.read_bytes()).hexdigest().upper()
    print(f"[UNIFIED] Built {out_arch} ({out_arch.stat().st_size} bytes, SHA256={arch_sha}) in {dt:.3f}s")
    print(f"  Records patched={flushed}, stats={stats}")
    print(" ", verify_gadb_fast(out_bytes))


def build_witchking_standalone() -> None:
    t0 = time.perf_counter()
    assert VANILLA_DB.is_file() and VANILLA_IDX.is_file(), "Missing vanilla DB/index cache!"
    fg = FastGadb(VANILLA_DB, VANILLA_IDX)
    mg = MutableGadb(fg)
    patch_ai_count_limits(mg)
    stats = patch_witchking(mg)
    flushed = mg.flush()
    out_bytes = fg.build_bytes()

    out_db = BUILD_ROOT / "witchking_standalone" / "database" / "game" / "game.gamedb"
    out_arch = BUILD_ROOT / "WitchKing_Standalone.arch06"
    out_db.parent.mkdir(parents=True, exist_ok=True)
    out_db.write_bytes(out_bytes)
    pack_uncompressed_gamedb_arch06(out_bytes, out_arch)

    dt = time.perf_counter() - t0
    arch_sha = hashlib.sha256(out_arch.read_bytes()).hexdigest().upper()
    print(f"[STANDALONE WITCHKING] Built {out_arch} ({out_arch.stat().st_size} bytes, SHA256={arch_sha}) in {dt:.3f}s")
    print(f"  Records patched={flushed}, stats={stats}")
    print(" ", verify_gadb_fast(out_bytes))


def build_balrog_standalone() -> None:
    out_arch = BUILD_ROOT / "TarGoroth_Standalone.arch06"
    out_arch.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(V48C_ARCH, out_arch)
    arch_sha = hashlib.sha256(out_arch.read_bytes()).hexdigest().upper()
    print(f"[STANDALONE BALROG] Copied validated v4.8c -> {out_arch} ({out_arch.stat().st_size} bytes, SHA256={arch_sha})")


def main() -> int:
    ap = argparse.ArgumentParser(description="Build Boss Captains .arch06 packages.")
    ap.add_argument("--mode", choices=("all", "unified", "witchking", "balrog"), default="all")
    ap.add_argument("--only", choices=("witchking", "balrog"), default=None, help="Shortcut alias for --mode")
    ap.add_argument("--unlock-boss", action="append", choices=ALL_BOSSES, default=[], help="Unlock named boss for authorized maintenance (repeatable)")
    ap.add_argument("--update-lock", action="append", choices=ALL_BOSSES, default=[], help="Update frozen_bosses_hashes.json for named boss after maintenance")
    args = ap.parse_args()
    mode = args.only or args.mode
    unlocked = set(args.unlock_boss)
    update_locks = set(args.update_lock)

    if mode in ("all", "unified"):
        build_unified(unlocked_bosses=unlocked, update_locks=update_locks)
    if mode in ("all", "witchking"):
        build_witchking_standalone()
    if mode in ("all", "balrog"):
        build_balrog_standalone()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
