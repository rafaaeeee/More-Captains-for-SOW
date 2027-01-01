"""Bisection build: v87 + Block 1 + Voices PT-BR + GROUP A ONLY (Showdown anims/attacks/pool, ZERO Group B)."""
from __future__ import annotations

import hashlib
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_boss_captains as bbc
from build_v88_bisect_b1 import patch_v88_block1_only
from build_v88_bisect_b2_voices import patch_v88_b2_voices_only


def patch_v88_shwdn_group_a_only(mg: bbc.MutableGadb) -> dict[str, object]:
    pres_atom = mg.append_string_atom("Presentation")
    b_04 = bbc.f32_word(0.4)
    b_00 = bbc.f32_word(0.0)
    ann_showdown_specs = (
        (0x58F00950, 0x08900884, "Naz_Isildur_Taunt_Long"),
        (0x58F0095F, 0x08900E95, "Naz_Isildur_Taunt_Short"),
        (0x58F009CE, 0x089015BD, "Naz_Gen_Ranged_Attack_F_12_SwordCast"),
        (0x58F009CF, 0x08901E05, "Nazgul_ArPharazon_Curse_AoE_Decimate_Faster"),
        (0x58F00A1A, 0x08901FEA, "Naz_SaurFair_RangedThrow"),
    )
    for _atk_id, dst_ad, clip_name in ann_showdown_specs:
        bbc.claim_orphan(dst_ad, "annatar")
        mg.clone_record_from(dst_ad, 0x08900EFC)
        assert mg.set_scalar(dst_ad, 0x87B8EE23, mg.append_string_atom(clip_name))
        assert mg.set_scalar(dst_ad, 0xF304610B, pres_atom)
        assert mg.set_scalar(dst_ad, 0x3B8F5733, b_04)
        assert mg.set_scalar(dst_ad, 0x41EE9F8B, b_00)

    ann_f5 = bbc.claim_orphan(0x0BA006C7, "annatar")
    mg.clone_record_from(ann_f5, 0x0BA039ED)
    assert mg.set_scalar(ann_f5, 0x42C9D8AF, 1)
    assert mg.set_scalar(ann_f5, 0xFD71EF03, 0xA6E02814)

    wk_toa_pred = 0x9E80004D
    ann_new_atks: list[int] = []
    for atk_id, dst_ad, _clip_name in ann_showdown_specs:
        atk = bbc.claim_orphan(atk_id, "annatar")
        mg.clone_record_from(atk, 0x58F041B0)
        assert mg.set_array(atk, 0xA7FE524E, [dst_ad])
        assert mg.set_array(atk, 0xBABC0C3C, [wk_toa_pred])
        assert mg.set_array(atk, 0x9E5ECDBE, [0x0C90030D])
        assert mg.set_array(atk, 0x02A91C5B, [0x9D400014])
        assert mg.set_array(atk, 0xCB52D163, [0x68300000])
        assert mg.set_array(atk, 0x019C59D3, [0x74700000])
        assert mg.set_array(atk, 0xF5F56F2A, [ann_f5])
        ann_new_atks.append(atk)

    mg.clone_record_from(0x52C00378, 0x52C0054A)
    assert mg.set_array(0x52C00378, 0xE9B632DB, list(ann_new_atks))
    assert mg.set_scalar(0x1420041E, 0x2306F985, 1)
    assert mg.set_scalar(0x1420041E, 0x190951BF, 1)
    assert mg.set_array(0x1420041E, 0xE6A2E99F, [0x52C00378])
    return {"bisect": "B1_PLUS_VOICES_PLUS_GROUP_A", "pool_size": len(ann_new_atks)}


def main() -> int:
    t0 = time.perf_counter()
    out_root = bbc.PROJECT_ROOT / "build_v88_bisect_b2_shwdn_anims"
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
    print(f"[BISECT GROUP A] Built {out_arch} ({out_arch.stat().st_size} bytes, SHA256={arch_sha}) in {time.perf_counter()-t0:.2f}s")
    print(f"  Records patched={flushed}, stats={stats}")
    print(" ", bbc.verify_gadb_fast(out_bytes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
