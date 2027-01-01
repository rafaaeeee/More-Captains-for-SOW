"""Bisection build: v87 + v88 BLOCK 1 ONLY (Combat 50/50 + Cleave), ZERO Block 2 (no voices/showdown/0x27800051/PR_Dialog)."""
from __future__ import annotations

import hashlib
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_boss_captains as bbc


def patch_v88_block1_only(mg: bbc.MutableGadb) -> dict[str, object]:
    NONE = 0xFFFFFFFF
    assert mg.set_scalar(0xA660009E, 0xC90B117D, mg.append_vec2_atom(0.0, 220.0))
    assert mg.set_scalar(0xA660011B, 0xC90B117D, mg.append_vec2_atom(200.0, 650.0))
    assert mg.set_scalar(0xA660000F, 0xC90B117D, mg.append_vec2_atom(0.0, 3500.0))
    assert mg.set_scalar(0xA660026C, 0xC90B117D, mg.append_vec2_atom(450.0, 3500.0))

    ann_sc = bbc.claim_orphan(0x59000051, "annatar")
    mg.clone_record_from(ann_sc, 0x5900004A)
    assert mg.set_scalar(ann_sc, 0x4FC25CAA, bbc.f32_word(260.0))

    ann_col_aoe = bbc.claim_orphan(0x4F30001C, "annatar")
    mg.clone_record_from(ann_col_aoe, 0x4F300015)
    assert mg.set_scalar(ann_col_aoe, 0x4FC25CAA, bbc.f32_word(260.0))
    assert mg.set_scalar(ann_col_aoe, 0x9B056413, bbc.f32_word(180.0))

    ann_col = bbc.claim_orphan(0x23100010, "annatar")
    mg.clone_record_from(ann_col, 0x23100016)
    assert mg.set_scalar(ann_col, 0xEAD37544, 1)
    assert mg.set_array(ann_col, 0xD04E69BA, [ann_sc])
    assert mg.set_array(ann_col, 0x5DA752C9, [ann_col_aoe])
    assert mg.set_scalar(ann_col, 0x8586E6CE, 1)
    assert mg.set_scalar(ann_col, 0x6C1EDF28, 1)
    assert mg.set_scalar(ann_col, 0xBDB708AD, bbc.f32_word(5.0))
    assert mg.set_scalar(ann_col, 0x655B8285, 1)

    for cad in (0x93200405, 0x9320245F, 0x9320063C):
        assert mg.set_array(cad, 0x60588577, [ann_col])
        assert mg.set_scalar(cad, 0xE1F66389, bbc.f32_word(180.0))
        assert mg.set_scalar(cad, 0x0CB7F208, mg.append_vec2_atom(0.0, 260.0))
        if mg.has_field(cad, 0xBA508A9B):
            assert mg.set_scalar(cad, 0xBA508A9B, 3)

    assert mg.set_scalar(0x99600022, 0x31B676AF, mg.append_vec2_atom(4.5, 6.0))
    assert mg.set_scalar(0x9960007E, 0x31B676AF, mg.append_vec2_atom(7.0, 9.5))
    assert mg.set_scalar(0x99600077, 0x31B676AF, mg.append_vec2_atom(4.0, 6.0))

    for pr in (0x52C00221, 0x52C0042E, 0x52C005F4):
        atks = [x for x in mg.get_array(pr, 0xE9B632DB) if x != NONE]
        new_atks = [x for x in atks if x != 0x58F01D72]
        assert len(new_atks) == len(atks) - 1 and len(new_atks) >= 1
        assert mg.set_array(pr, 0xE9B632DB, new_atks)

    nodes = [x for x in mg.get_array(0x21F00077, 0xC016C081) if x != NONE]
    reordered = [n for n in nodes if n not in (0x142000A4, 0x14200110)]
    close_idx = reordered.index(0x14200189)
    reordered[close_idx:close_idx] = [0x142000A4, 0x14200110]
    assert mg.set_array(0x21F00077, 0xC016C081, reordered)
    return {"bisect": "B1_ONLY", "cleave_col": hex(ann_col)}


def main() -> int:
    t0 = time.perf_counter()
    out_root = bbc.PROJECT_ROOT / "build_v88_bisect_b1"
    bbc.reset_orphan_claims()
    fg = bbc.FastGadb(bbc.V48C_DB, bbc.V47_IDX)
    mg = bbc.MutableGadb(fg)
    bbc.patch_witchking(mg)
    bbc.patch_balrog_boss_stats(mg)
    bbc.patch_isildur(mg)
    bbc.patch_sisters(mg)
    bbc.patch_suladan(mg)
    bbc.patch_sisters_v49_ccp(mg)
    bbc.patch_v50_isildur_2pulse_and_nazgul_ccp(mg)
    bbc.patch_boss_voices_and_sfx(mg)
    bbc.patch_nazgul_proactive_aggro(mg)
    bbc.patch_helm_hammerhand(mg)
    bbc.patch_v57_nazgul_gap_closer(mg)
    bbc.patch_v61_fight_pit_and_planner(mg)
    bbc.patch_v62_apose_smartobjects(mg)
    bbc.patch_v63_ambush_olog_and_wk(mg)
    bbc.patch_v64_wk_showdown_pilot(mg)
    bbc.patch_v65_wk_showdown_all_pr_keys(mg)
    bbc.patch_v66_wk_showdown_fix(mg)
    bbc.patch_v67_wk_pres_node_and_hygiene(mg)
    bbc.patch_v68_wk_showdown_polish(mg)
    bbc.patch_v69_wk_dialogend_and_sync(mg)
    bbc.patch_v70_wk_dialogend_and_remove_13(mg)
    bbc.patch_v71_isildur_showdown(mg)
    bbc.patch_v72_suladan_showdown(mg)
    bbc.patch_v73_helm_showdown(mg)
    bbc.patch_v74_sisters_and_shared_nazgul_showdown(mg)
    bbc.patch_v75_balrog_showdown(mg)
    bbc.patch_v76_sisters_subtitle_polish(mg)
    bbc.patch_v77_sauron_warform_stage1(mg)
    bbc.patch_v78_sauron_warform_stage1b(mg)
    bbc.patch_v79_sauron_warform_stage2(mg)
    bbc.patch_v80_sauron_warform_stage3(mg)
    bbc.patch_v81_sauron_warform_combat_polish(mg)
    bbc.patch_v82_sauron_warform_persist_voices_showdown(mg)
    bbc.patch_v83_sauron_warform_siege_engagement(mg)
    bbc.patch_v84_sauron_warform_anti_apose(mg)
    bbc.patch_v85_annatar_fairform_etapa1(mg)
    bbc.patch_v86_annatar_fixes(mg)
    bbc.patch_v87_annatar_fairform_rig_safe_fix(mg)
    stats = patch_v88_block1_only(mg)
    flushed = mg.flush()
    out_bytes = fg.build_bytes()

    lock_statuses = bbc.verify_frozen_bosses(out_bytes, bbc.LOCK_JSON, set())
    for bn, bm in lock_statuses.items():
        print(f"  LOCK {bn:15s}: {bm}")

    out_db = out_root / "unified" / "database" / "game" / "game.gamedb"
    out_arch = out_root / "BossCaptains_Unified.arch06"
    out_db.parent.mkdir(parents=True, exist_ok=True)
    out_db.write_bytes(out_bytes)
    bbc.pack_uncompressed_gamedb_arch06(out_bytes, out_arch)
    arch_sha = hashlib.sha256(out_arch.read_bytes()).hexdigest().upper()
    print(f"[BISECT B1] Built {out_arch} ({out_arch.stat().st_size} bytes, SHA256={arch_sha}) in {time.perf_counter()-t0:.2f}s")
    print(f"  Records patched={flushed}, stats={stats}")
    print(" ", bbc.verify_gadb_fast(out_bytes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
