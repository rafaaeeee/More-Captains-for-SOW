"""Bisection build: v87 + v88 BLOCK 1 + ONLY the 13 PT-BR combat voices (ZERO Showdown / 0x27800051 / PR_Dialog)."""
from __future__ import annotations

import hashlib
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_boss_captains as bbc
from build_v88_bisect_b1 import patch_v88_block1_only


def patch_v88_b2_voices_only(mg: bbc.MutableGadb) -> dict[str, object]:
    NONE = 0xFFFFFFFF
    ann_vo_atoms_13 = [
        8396840, 8136304, 7879924, 8298156, 8041084, 8456208, 8196216,
        7993740, 8407980, 8144516, 7972824, 8358612, 8103280,
    ]
    base_conds = [
        0x306007B2, 0x306008D7, 0x3060033B, 0x30600018,
        0x3060089D, 0x306006ED, 0x306005AA, 0x30600991,
    ]
    ann_vo_act006 = 0x00600055
    ann_vo_key    = bbc.claim_orphan(0xA6E00008, "annatar")
    ann_vo_on_hk  = bbc.claim_orphan(0xA0D00227, "annatar")
    ann_vo_on_act = bbc.claim_orphan(0x849001F7, "annatar")
    ann_vo_on_dlg = bbc.claim_orphan(0x8EB00A7D, "annatar")
    ann_vo_c_hk   = bbc.claim_orphan(0xA0D00228, "annatar")
    ann_vo_c_act  = bbc.claim_orphan(0x84900678, "annatar")
    ann_vo_c_dlg  = bbc.claim_orphan(0x8EB00C57, "annatar")

    # Online bucket
    mg.clone_record_from(ann_vo_on_dlg, 0x8EB00A63)
    assert mg.set_array(ann_vo_on_dlg, 0x320EF441, list(ann_vo_atoms_13))
    assert mg.set_scalar(ann_vo_on_dlg, 0x4CED6E3A, bbc.f32_word(14.0))
    assert mg.set_scalar(ann_vo_on_dlg, 0x4712593B, bbc.f32_word(45.0))
    assert mg.set_scalar(ann_vo_on_dlg, 0xC927856F, bbc.f32_word(45.0))
    assert mg.set_scalar(ann_vo_on_dlg, 0xC0EFBE12, 1)

    mg.clone_record_from(ann_vo_on_act, 0x849010A7)
    assert mg.set_scalar(ann_vo_on_act, 0x55D509E8, ann_vo_on_dlg)

    mg.clone_record_from(ann_vo_on_hk, 0xA0D0011C)
    assert mg.set_scalar(ann_vo_on_hk, 0x0B1D03BD, ann_vo_on_act)
    assert mg.set_array(ann_vo_on_hk, 0x2CBF6390, base_conds + [0x306006DA, 0x306003E8])

    # Campaign bucket
    mg.clone_record_from(ann_vo_c_dlg, 0x8EB00A63)
    assert mg.set_array(ann_vo_c_dlg, 0x320EF441, list(ann_vo_atoms_13))
    assert mg.set_scalar(ann_vo_c_dlg, 0x4CED6E3A, bbc.f32_word(5.0))
    assert mg.set_scalar(ann_vo_c_dlg, 0x4712593B, bbc.f32_word(45.0))
    assert mg.set_scalar(ann_vo_c_dlg, 0xC927856F, bbc.f32_word(45.0))
    assert mg.set_scalar(ann_vo_c_dlg, 0xC0EFBE12, 1)
    if mg.has_field(ann_vo_c_dlg, 0x587ADED5):
        assert mg.set_scalar(ann_vo_c_dlg, 0x587ADED5, NONE)

    mg.clone_record_from(ann_vo_c_act, 0x849010A7)
    assert mg.set_scalar(ann_vo_c_act, 0x55D509E8, ann_vo_c_dlg)

    mg.clone_record_from(ann_vo_c_hk, 0xA0D00339)
    assert mg.set_scalar(ann_vo_c_hk, 0x0B1D03BD, ann_vo_c_act)
    assert mg.set_array(ann_vo_c_hk, 0x2CBF6390, base_conds + [0x30600B74])

    mg.clone_record_from(ann_vo_key, 0xA6E00B57)
    assert mg.set_array(ann_vo_key, 0x4EA9AD00, [ann_vo_on_hk, ann_vo_c_hk])
    assert mg.set_scalar(ann_vo_act006, 0x6FEC1731, ann_vo_key)

    ann_vo_atks = (0x58F0385C, 0x58F0006D, 0x58F0306E, 0x58F005F4, 0x58F037EC, 0x58F035AA, 0x58F02984)
    wired = 0
    for atk_r in ann_vo_atks:
        cur_a = [x for x in mg.get_array(atk_r, 0x019C59D3) if x != NONE]
        if ann_vo_act006 not in cur_a:
            cur_a.append(ann_vo_act006)
            assert mg.set_array(atk_r, 0x019C59D3, cur_a)
            wired += 1
    return {"bisect": "B1_PLUS_VOICES_ONLY", "vo_atks_wired": wired, "vo_key": hex(ann_vo_key)}


def main() -> int:
    t0 = time.perf_counter()
    out_root = bbc.PROJECT_ROOT / "build_v88_bisect_b2_voices"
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
    print(f"[BISECT B2 VOICES] Built {out_arch} ({out_arch.stat().st_size} bytes, SHA256={arch_sha}) in {time.perf_counter()-t0:.2f}s")
    print(f"  Records patched={flushed}, stats={stats}")
    print(" ", bbc.verify_gadb_fast(out_bytes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
