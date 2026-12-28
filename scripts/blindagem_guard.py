"""Blindagem Criptografica 2.0: Deep transitive SHA-256 lock & central orphan registry.

Default policy: ALL 5 bosses (balrog, witchking, isildur, sisters, suladan) are LOCKED.
Any 1-byte / 1-field mutation inside any locked boss's full transitive closure raises
RuntimeError("FATAL OVERLAP: ...") and aborts build/verify before writing any .arch06.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import struct
import sys
from collections import deque
from pathlib import Path
from typing import Any

sys.path.insert(0, r"C:\Users\Rafael\.gemini\config\skills\shadow-of-war-modding\references\lordmonstey\sow-weapon-modding-guide\tools")
import gadb_read

SCHEMA = Path(r"C:\Users\Rafael\.gemini\config\skills\shadow-of-war-modding\references\lordmonstey\sow-weapon-modding-guide\schema\field_names.json")
V47_IDX = Path(r"C:\Users\Rafael\.gemini\antigravity\scratch\balrog-mod\cache\sow_index_v4_7.sqlite")

ALL_BOSSES = ("balrog", "witchking", "isildur", "sisters", "suladan", "helm")

# Full transitive closure seeds (SQLite-verified: combat + models + inv + stats + AI/perception/alertness/threat + audio keys!)
BOSS_SEEDS: dict[str, list[int]] = {
    "balrog": [
        0x851000BD, 0x21F00094, 0x48D00035, 0x92B0002D, 0x40200038,
        0x006000B0, 0xA6E005AC, 0xA0D00914, 0xA0D00143,
    ],
    "witchking": [
        0x8510007C, 0x21F00059, 0x48D0001E, 0x92B0003C, 0x40200025,
        0x00600008, 0xA6E0484A, 0xA0D0001C, 0xA0D001C6,
    ],
    "isildur": [
        0x8510003A, 0x21F00092, 0x48D00034, 0x92B0000F, 0x40200013,
        0x006000B8, 0xA6E034B7, 0xA0D00026, 0xA0D0020D,
    ],
    "sisters": [
        0x85100034, 0x85100035, 0x21F00073, 0x48D00027, 0x92B0000C, 0x40200022,
        0x006000BA, 0xA6E04842, 0xA0D000E5, 0xA0D00259,
    ],
    "suladan": [
        0x851000DB, 0x21F0009E, 0x48D00037, 0x92B00039, 0x4020003E,
        0x00600036, 0xA6E04848, 0xA0D0011C, 0xA0D00339,
    ],
    "helm": [
        0x851000CD, 0x21F00090, 0x48D00032, 0x92B00034, 0x4020003B,
        0x00600028, 0xA6E00003, 0xA0D000E2, 0xA0D000ED,
        0x85100000, 0x21F00008, 0x53000014, 0x5300000E,
    ],
}

# Verified v48 exclusive orphan registry (prevents cross-boss collisions like v47 0x57100005!)
DEFAULT_ORPHAN_REGISTRY: dict[str, str] = {
    # Balrog private voice/campaign orphans
    "0xa0d00914": "balrog",
    "0xa0d00143": "balrog",
    "0x8490001a": "balrog",
    "0x8eb00022": "balrog",
    # Witch-king exclusive CTL + CCP + voice/campaign orphans
    "0x57100015": "witchking",
    "0x7f20002d": "witchking",
    "0xa0d0001c": "witchking",
    "0xa0d001c6": "witchking",
    "0x84900023": "witchking",
    "0x8eb00078": "witchking",
    # Isildur exclusive CTL + RaiseSlam dmg + voice/campaign orphans (reads 0x7f20000f read-only; 0x7f200011 untouched!)
    "0x5710000f": "isildur",
    "0x6ac0004c": "isildur",
    "0xa0d00026": "isildur",
    "0xa0d0020d": "isildur",
    "0x849000de": "isildur",
    "0x8eb00089": "isildur",
    # Sisters exclusive CCP/RingWeights + voice/campaign orphans
    "0x7f20000f": "sisters",
    "0x3f70003b": "sisters",
    "0xa0d000e5": "sisters",
    "0xa0d00259": "sisters",
    "0x84900107": "sisters",
    "0x8eb001bb": "sisters",
    # Suladan exclusive CCP/RingWeights/CTLs/Pool/Node + voice/campaign orphans
    "0x7f200015": "suladan",
    "0x3f700003": "suladan",
    "0x57100005": "suladan",
    "0x57100008": "suladan",
    "0x5710000e": "suladan",
    "0x52c0000d": "suladan",
    "0x1420002e": "suladan",
    "0xa0d0011c": "suladan",
    "0xa0d00339": "suladan",
    "0x84900294": "suladan",
    "0x8eb0026c": "suladan",
    # Shared Nazgul proactive aggro orphans (owned by nazgul_shared_aggro)
    "0x62d00003": "nazgul_shared_aggro",
    "0x5a400013": "nazgul_shared_aggro",
    "0x49c00037": "nazgul_shared_aggro",
    "0x41b00011": "nazgul_shared_aggro",
    "0x8c4001cd": "nazgul_shared_aggro",
    # Helm Hammerhand (v52) exclusive orphans (Drake clone + Ghuls + 5 NazHam moves + Voices)
    "0x57100013": "helm", "0x57100014": "helm",
    "0x6ac00000": "helm", "0x6ac00044": "helm", "0x6ac0004d": "helm", "0x6ac00058": "helm",
    "0x6d200137": "helm", "0x6d20073b": "helm", "0x6d200866": "helm", "0x6d20098a": "helm", "0x6d20126f": "helm", "0x6d201289": "helm",
    "0x9960003e": "helm", "0x99600042": "helm", "0x99600046": "helm", "0x9960004a": "helm", "0x9960004d": "helm", "0x99600053": "helm", "0x99600056": "helm",
    "0x20e00075": "helm", "0x20e00078": "helm", "0x20e0007c": "helm", "0x20e0007f": "helm", "0x20e00080": "helm",
    "0x58f005f0": "helm", "0x70700127": "helm", "0x1330001d": "helm", "0x1860003b": "helm", "0x6e40000f": "helm",
    "0x58f0034b": "helm", "0x58f003ac": "helm", "0x58f00454": "helm", "0x58f004d2": "helm", "0x58f004df": "helm",
    "0x52c0003a": "helm", "0x1420003f": "helm",
    "0x58f00516": "helm", "0x58f0059b": "helm", "0x58f0059c": "helm", "0x58f005b0": "helm",
    "0x52c00040": "helm", "0x14200040": "helm",
    "0x58f005b6": "helm", "0x58f005c8": "helm",
    "0x52c00042": "helm", "0x14200071": "helm",
    "0x21f00008": "helm", "0x85100000": "helm", "0x64800001": "helm", "0x61d0017d": "helm", "0x09b00000": "helm",
    "0x58f005ef": "helm", "0x707000c6": "helm", "0x1330001f": "helm", "0xa8e00007": "helm", "0x6e40000a": "helm", "0x48a00006": "helm", "0x53000014": "helm",
    "0xa8e00008": "helm", "0x6e40000e": "helm", "0x48a00004": "helm", "0x5300000e": "helm",
    "0x1360001d": "helm", "0x1360001e": "helm", "0x1360002b": "helm", "0x13600036": "helm",
    "0x70700092": "helm", "0x1330001c": "helm", "0x70700088": "helm", "0x13300012": "helm",
    "0x52c00027": "helm", "0x14200038": "helm",
    "0x00600028": "helm", "0xa6e00003": "helm", "0xa0d000e2": "helm", "0x8490012f": "helm", "0x8eb0009c": "helm",
    "0xa0d000ed": "helm", "0x849001f9": "helm", "0x8eb002b7": "helm",
    # Helm Hammerhand (v53) exclusive orphans (Ghul ground TP w/o ambush + Drake fireball cooldown)
    "0x54d0006f": "helm",
    "0x9960005b": "helm", "0x20e00083": "helm",
    "0x6d200181": "helm", "0x6d2001fd": "helm",
}

# Broad closure categories covering combat, AOE, CTL, AI/perception/alertness/threat, circle, audio/dialog
CLOSURE_CATS = {
    "Combat.Tree", "Combat.Node", "Combat.AttackPool", "Combat.Attack",
    "CombatAttackData", "CombatAttackPredicate", "Combat.AOE", "Combat.AOETick",
    "Combat.ResurrectionData", "Combat.TeleportOffset",
    "Combat.CombatCirclePolicy", "CombatCirclePolicyEntry",
    "Combat.CombatCircleParticipant", "Combat.CircleRingSettings",
    "CombatCircleRingSettingsEntry", "Combat.CircleRing", "CombatCircleRingWeights",
    "Combat.InventorySetup", "Combat.Stats", "AI.CharacterTypes", "Character.Models",
    "Combat.FormulaDamage", "Combat.Cooldown", "Combat.VariableFloatIndex",
    "Combat.Buff", "AI.SpawnAmbientAIType", "Combat.CharacterTypeList",
    "AI.Perception", "AI.Perception.Set", "AI.Perception.Type",
    "AI.Alertness.Profile", "AI.SensorSets",
    "AI.CombatThreatPicker", "AI.CombatThreatPicker.Entry",
    "AI.CombatThreatPicker.Config", "AI.CombatThreatPicker.Rule",
    "Audio.Action", "AudioHook.Key", "AudioHook.Hook",
    "AudioHook.Action", "Dialog.Event", "Combat.PostData",
}

# Categories hashed as leaves (prevents pulling in global predicate/buff/ring subgraphs)
LEAF_CATS = {"Combat.Buff", "Combat.AttackPredicate"}

_RUNTIME_CLAIMS: dict[str, str] = dict(DEFAULT_ORPHAN_REGISTRY)
_INDEX_CACHE: tuple[dict[tuple[int, int], tuple[int, str, str]], dict[int, tuple[str, str]]] | None = None


def reset_orphan_claims(initial: dict[str, str] | None = None) -> None:
    _RUNTIME_CLAIMS.clear()
    _RUNTIME_CLAIMS.update(DEFAULT_ORPHAN_REGISTRY if initial is None else initial)


def claim_orphan(rec_id: int, owner_boss: str) -> int:
    """Central orphan registry. Raises FATAL ORPHAN COLLISION if two owners claim the same record."""
    key = f"0x{rec_id:08x}"
    owner = owner_boss.lower().strip()
    prev = _RUNTIME_CLAIMS.get(key)
    if prev is not None and prev != owner:
        raise RuntimeError(
            f"FATAL ORPHAN COLLISION: {key} already owned by '{prev}', cannot be claimed by '{owner}'!"
        )
    _RUNTIME_CLAIMS[key] = owner
    return rec_id


def _load_index() -> tuple[dict[tuple[int, int], tuple[int, str, str]], dict[int, tuple[str, str]]]:
    global _INDEX_CACHE
    if _INDEX_CACHE is not None:
        return _INDEX_CACHE
    conn = sqlite3.connect(str(V47_IDX))
    cat_names = {ci: nm for ci, nm in conn.execute("SELECT ci, name FROM categories").fetchall()}
    ord_to_ref: dict[tuple[int, int], tuple[int, str, str]] = {}
    ref_info: dict[int, tuple[str, str]] = {}
    for ref, ci, ord_, nm in conn.execute("SELECT ref, ci, ordinal, name FROM records").fetchall():
        cname = cat_names[ci]
        ord_to_ref[(ci, ord_)] = (ref, cname, nm or "")
        ref_info[ref] = (cname, nm or "")
    conn.close()
    _INDEX_CACHE = (ord_to_ref, ref_info)
    return _INDEX_CACHE


def _canonical_value(v: Any) -> Any:
    if isinstance(v, dict):
        if "reference" in v:
            return {"ref": v["reference"]}
        if "components" in v:
            return {"vec": [round(float(x), 6) if isinstance(x, float) else x for x in v["components"]]}
        return {k: _canonical_value(val) for k, val in sorted(v.items())}
    if isinstance(v, list):
        return [_canonical_value(x) for x in v]
    if isinstance(v, float):
        # Use exact IEEE-754 bit pattern so even a 1-ULP float change breaks SHA-256!
        return {"f32": struct.pack("<f", v).hex()} if (-3.41e38 <= v <= 3.41e38) else repr(v)
    return v


def _hash_record_canonical(db, raw_db: bytes, rec) -> str:
    """Hash canonical field semantics (exact descriptor hashes + typed values + resolved string/vec atoms)."""
    fields = []
    for f in db.fields(rec):
        val = f["value"]
        # For exact binary integrity on strings/floats/refs, resolve string offsets via gadb_read value
        if isinstance(val, float):
            # Hash raw uint32 word(s) so IEEE-754 precision matches byte-for-byte
            rw = f.get("raw_words")
            cval = {"rw": list(rw)} if rw is not None else _canonical_value(val)
        elif isinstance(val, dict) and "components" in val:
            cval = {"vec_hex": [struct.pack("<f", float(x)).hex() for x in val["components"]]}
        else:
            cval = _canonical_value(val)
        fields.append((f["hash"], f.get("type", ""), cval))
    payload = json.dumps(
        {"flags": rec.flags, "vcount": rec.value_count, "fields": fields},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest().upper()


def compute_all_boss_closures(db_bytes: bytes) -> dict[str, dict[str, Any]]:
    db = gadb_read.Gadb.from_bytes(db_bytes, SCHEMA)
    ord_to_ref, ref_info = _load_index()

    # Build adjacency from raw words (fast!) across all records in CLOSURE_CATS
    ref_words: dict[int, tuple[int, ...]] = {}
    ref_rec_obj: dict[int, Any] = {}
    for ci in range(len(db.categories)):
        cat = db.categories[ci]
        for ri in range(len(cat.records)):
            meta = ord_to_ref.get((ci, ri))
            if not meta:
                continue
            ref, cname, _nm = meta
            if cname not in CLOSURE_CATS:
                continue
            r = cat.records[ri]
            ref_rec_obj[ref] = r
            if r.value_count > 0:
                ref_words[ref] = struct.unpack_from(f"<{r.value_count}I", db_bytes, r.values_offset)

    # Memoize per-record canonical hashes across bosses
    rec_hash_cache: dict[int, str] = {}

    def get_rec_hash(ref: int) -> str:
        h = rec_hash_cache.get(ref)
        if h is None:
            h = _hash_record_canonical(db, db_bytes, ref_rec_obj[ref])
            rec_hash_cache[ref] = h
        return h

    results: dict[str, dict[str, Any]] = {}
    for boss, seeds in BOSS_SEEDS.items():
        valid_seeds = [s for s in seeds if s in ref_rec_obj]
        visited = set(valid_seeds)
        q = deque(valid_seeds)
        while q:
            cur = q.popleft()
            cname = ref_info.get(cur, ("", ""))[0]
            if cname in LEAF_CATS:
                continue
            for w in ref_words.get(cur, ()):
                if w not in visited and w in ref_rec_obj:
                    visited.add(w)
                    q.append(w)
        rec_hashes = {f"0x{r:08x}": get_rec_hash(r) for r in sorted(visited)}
        digest_input = json.dumps(rec_hashes, sort_keys=True, separators=(",", ":")).encode("utf-8")
        deep_sha = hashlib.sha256(digest_input).hexdigest().upper()
        results[boss] = {
            "default_state": "LOCKED",
            "seeds": [f"0x{s:08x}" for s in valid_seeds],
            "closure_count": len(visited),
            "deep_sha256": deep_sha,
            "record_hashes": rec_hashes,
        }
    return results


def write_lock_file(db_bytes: bytes, lock_path: Path, source_label: str) -> dict[str, Any]:
    closures = compute_all_boss_closures(db_bytes)
    doc = {
        "schema_version": 2,
        "source": source_label,
        "source_db_sha256": hashlib.sha256(db_bytes).hexdigest().upper(),
        "default_state": "LOCKED",
        "claimed_orphans": dict(sorted(DEFAULT_ORPHAN_REGISTRY.items())),
        "bosses": closures,
    }
    lock_path.write_text(json.dumps(doc, indent=2, sort_keys=False), encoding="utf-8")
    return doc


def update_lock_file(db_bytes: bytes, lock_path: Path, boss_names: set[str], source_label: str) -> dict[str, Any]:
    unknown = boss_names - set(ALL_BOSSES)
    if unknown:
        raise ValueError(f"Unknown boss name(s) for --update-lock: {sorted(unknown)}")
    doc = json.loads(lock_path.read_text(encoding="utf-8"))
    closures = compute_all_boss_closures(db_bytes)
    for b in sorted(boss_names):
        doc["bosses"][b] = closures[b]
    doc["last_updated_source"] = source_label
    doc["last_updated_bosses"] = sorted(boss_names)
    lock_path.write_text(json.dumps(doc, indent=2, sort_keys=False), encoding="utf-8")
    return doc


def verify_frozen_bosses(
    db_bytes: bytes,
    lock_path: Path,
    unlocked_bosses: set[str] | None = None,
) -> dict[str, str]:
    unlocked = {b.lower().strip() for b in (unlocked_bosses or set())}
    unknown = unlocked - set(ALL_BOSSES)
    if unknown:
        raise ValueError(f"Unknown boss name(s) for --unlock-boss: {sorted(unknown)}")
    if not lock_path.is_file():
        raise RuntimeError(f"FATAL OVERLAP: Missing lockfile {lock_path}")

    doc = json.loads(lock_path.read_text(encoding="utf-8"))
    live = compute_all_boss_closures(db_bytes)
    statuses: dict[str, str] = {}
    errors: list[str] = []

    for boss in ALL_BOSSES:
        exp = doc["bosses"][boss]
        cur = live[boss]
        match = (exp["deep_sha256"] == cur["deep_sha256"]) and (exp["closure_count"] == cur["closure_count"])
        if boss in unlocked:
            statuses[boss] = f"UNLOCKED ({'MATCH' if match else 'MODIFIED'}, nodes={cur['closure_count']}, sha={cur['deep_sha256'][:12]}...)"
            continue
        if not match:
            exp_rh = exp["record_hashes"]
            cur_rh = cur["record_hashes"]
            changed = sorted(r for r in (set(exp_rh) & set(cur_rh)) if exp_rh[r] != cur_rh[r])
            added = sorted(set(cur_rh) - set(exp_rh))
            removed = sorted(set(exp_rh) - set(cur_rh))
            errors.append(
                f"boss={boss} expected_sha={exp['deep_sha256'][:16]} got={cur['deep_sha256'][:16]} "
                f"changed={changed[:12]} added={added[:8]} removed={removed[:8]}"
            )
            statuses[boss] = f"VIOLATION (changed={len(changed)}, added={len(added)}, removed={len(removed)})"
        else:
            statuses[boss] = f"LOCKED_OK (nodes={cur['closure_count']}, sha={cur['deep_sha256'][:12]}...)"

    if errors:
        raise RuntimeError(
            "FATAL OVERLAP: Protected LOCKED boss closure modified!\n  " + "\n  ".join(errors)
            + "\n  (Use --unlock-boss <name> ONLY for authorized maintenance!)"
        )
    return statuses


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Blindagem Criptografica 2.0 tool.")
    ap.add_argument("--init-from", type=Path, help="Generate frozen_bosses_hashes.json from reference game.gamedb")
    ap.add_argument("--lock-file", type=Path, default=Path(__file__).with_name("frozen_bosses_hashes.json"))
    ap.add_argument("--verify", type=Path, help="Verify a game.gamedb against the lockfile")
    ap.add_argument("--unlock-boss", action="append", default=[], help="Allow edits to named boss (repeatable)")
    ap.add_argument("--update-lock", action="append", default=[], help="Update lockfile hash for named boss (repeatable)")
    ap.add_argument("--label", default="v48_isildur_sisters")
    args = ap.parse_args()

    if args.init_from:
        doc = write_lock_file(args.init_from.read_bytes(), args.lock_file, args.label)
        print(f"WROTE {args.lock_file} (source_db_sha256={doc['source_db_sha256']})")
        for b, info in doc["bosses"].items():
            print(f"  {b:10s}: nodes={info['closure_count']:4d} deep_sha256={info['deep_sha256']}")
    if args.update_lock and args.verify:
        doc = update_lock_file(args.verify.read_bytes(), args.lock_file, set(args.update_lock), args.label)
        print(f"UPDATED {args.lock_file} for {sorted(set(args.update_lock))}")
    elif args.verify:
        st = verify_frozen_bosses(args.verify.read_bytes(), args.lock_file, set(args.unlock_boss))
        print("PASS [Blindagem Criptografica 2.0]:")
        for b, msg in st.items():
            print(f"  {b:10s}: {msg}")
