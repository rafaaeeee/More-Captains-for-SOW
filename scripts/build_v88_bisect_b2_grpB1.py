"""Bisection build: v87 + Block 1 + Voices + Group A + SUBGROUP B1 ONLY (ZERO B2: no 0xA0D00229/22A, no 42 PR_* / 29 PR_Dialog_*)."""
from __future__ import annotations

import hashlib
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_boss_captains as bbc
from build_v88_bisect_b1 import patch_v88_block1_only
from build_v88_bisect_b2_voices import patch_v88_b2_voices_only
from build_v88_bisect_b2_shwdn_anims import patch_v88_shwdn_group_a_only


def patch_v88_shwdn_subgroup_b1_only(mg: bbc.MutableGadb) -> dict[str, object]:
    b_00 = bbc.f32_word(0.0)
    STR_WITCHKING = 1819756
    STR_ISILDUR = 501020
    STR_SULADAN = 504024
    STR_HELM = 503816
    STR_TWIN_1 = 503840
    STR_TWIN_2 = 503860
    STR_BALROG = 123388
    STR_SAURON_WF = 735156
    STR_SAURON_FF = 738684

    gc_ann = bbc.claim_orphan(0x27800001, "annatar")
    mg.clone_record_from(gc_ann, 0x2780086F)
    assert mg.set_array(gc_ann, 0x94E7CD80, [STR_SAURON_FF])

    cond_ann = bbc.claim_orphan(0x30600025, "annatar")
    mg.clone_record_from(cond_ann, 0x3060043E)
    assert mg.set_scalar(cond_ann, 0xF9408122, gc_ann)

    assert mg.set_array(0x27800051, 0x94E7CD80, [
        STR_WITCHKING, STR_ISILDUR, STR_SULADAN, STR_HELM,
        STR_TWIN_1, STR_TWIN_2, STR_BALROG, STR_SAURON_WF, STR_SAURON_FF,
    ])

    ann_dlg_act = bbc.claim_orphan(0x84900690, "annatar")
    mg.clone_record_from(ann_dlg_act, 0x84904184)
    assert mg.set_scalar(ann_dlg_act, 0x55D509E8, 0x8EB0360D)
    assert mg.set_scalar(ann_dlg_act, 0x6E80C73A, b_00)
    assert mg.set_scalar(ann_dlg_act, 0xB6EEBB3C, b_00)

    ann_extra_dlgs = (0x8EB0360D, 0x8EB01C1C, 0x8EB01328, 0x8EB03C00)
    f1100 = bbc.f32_word(1100.0)
    empty_atom = 76
    for dref in ann_extra_dlgs:
        assert mg.set_scalar(dref, 0x867E6D63, 1)
        assert mg.set_scalar(dref, 0x96D5312C, 1)
        assert mg.set_scalar(dref, 0x77495903, 1)
        assert mg.set_scalar(dref, 0x4712593B, f1100)
        assert mg.set_scalar(dref, 0xC927856F, f1100)
        assert mg.set_scalar(dref, 0x5338B2FB, empty_atom)

    return {"bisect": "B1_PLUS_VOICES_PLUS_GRPA_PLUS_GRPB1", "b1_models": 9}


def main() -> int:
    t0 = time.perf_counter()
    out_root = bbc.PROJECT_ROOT / "build_v88_bisect_b2_grpB1"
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
    stats.update(patch_v88_b2_voices_only(mg))
    stats.update(patch_v88_shwdn_group_a_only(mg))
    stats.update(patch_v88_shwdn_subgroup_b1_only(mg))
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
    print(f"[BISECT GRP B1] Built {out_arch} ({out_arch.stat().st_size} bytes, SHA256={arch_sha}) in {time.perf_counter()-t0:.2f}s")
    print(f"  Records patched={flushed}, stats={stats}")
    print(" ", bbc.verify_gadb_fast(out_bytes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
