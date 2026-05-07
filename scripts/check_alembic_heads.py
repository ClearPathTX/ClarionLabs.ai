#!/usr/bin/env python3
"""
Static check: alembic migration chain has exactly one current head.

Walks `alembic/versions/*.py`, builds the rev → down_revision graph, and
fails if there is more than one head among "modern" revisions. The 5 known
legacy orphan branches (021, 025, 026, 028, 030) are pre-existing
intentional dead-ends — alembic ignores them at runtime, so we ignore them
here too.

Failure modes this catches:

  - Two PRs both chain off the same parent (the 161 collision in PR #236
    and the 166 collision that took prod down on 2026-05-07). `alembic
    upgrade head` then refuses with "Multiple head revisions are present
    for given argument 'head'".
  - A migration's `down_revision` references a non-existent revision id
    (typo / forgot to update during a rename).

Usage:
    python scripts/check_alembic_heads.py             # exits non-zero on failure
    python scripts/check_alembic_heads.py --verbose   # prints the resolved chain
"""
from __future__ import annotations

import os
import re
import sys
from typing import Dict, Set, Tuple

VERSIONS_DIR = os.path.join(os.path.dirname(__file__), "..", "alembic", "versions")

# Pre-existing intentionally-orphaned heads. New code should never extend
# these — the main chain is canonical. Update only if alembic itself has
# been rebased.
LEGACY_ORPHAN_HEADS = frozenset({
    "021_add_saas_onboarding_tables",
    "025_add_email_verification_fields",
    "026_add_rep_ctm_queue_number",
    "028_add_salesforce_sync_attempted_at",
    "030_add_rep_analytics_tracking",
})


def _load_revs() -> Dict[str, Tuple[str, str]]:
    """Map revision id → (filename, raw down_revision expression)."""
    revs: Dict[str, Tuple[str, str]] = {}
    for fn in sorted(os.listdir(VERSIONS_DIR)):
        if not fn.endswith(".py") or fn.startswith("__"):
            continue
        path = os.path.join(VERSIONS_DIR, fn)
        with open(path, encoding="utf-8") as f:
            src = f.read()
        # Tolerate both `revision = 'abc'` and the type-annotated form
        # `revision: str = 'abc'` that the alembic auto-generator emits.
        rev_m = re.search(
            r"^revision(?:\s*:\s*\w+)?\s*=\s*['\"]([^'\"]+)['\"]",
            src, re.MULTILINE,
        )
        down_m = re.search(
            r"^down_revision(?:\s*:\s*[^=]+)?\s*=\s*(.+)$",
            src, re.MULTILINE,
        )
        if rev_m:
            rev = rev_m.group(1)
            down = down_m.group(1).strip() if down_m else "None"
            if rev in revs:
                # Same revision id in two different files — the rename in PR #236
                # had me delete the old file, but if a future rename forgets that
                # step we'd want a loud failure here.
                sys.stderr.write(
                    f"Duplicate revision id '{rev}' found in {revs[rev][0]} and {fn}\n"
                )
                sys.exit(1)
            revs[rev] = (fn, down)
    return revs


def _resolve_referenced_ids(down_expr: str) -> Set[str]:
    """Pull every quoted revision id out of a `down_revision = ...` expression.

    Handles the common shapes: `None`, `'abc'`, `"abc"`, `('abc', 'def')`.
    """
    return {m.group(1) for m in re.finditer(r"['\"]([^'\"]+)['\"]", down_expr)}


def main() -> int:
    verbose = "--verbose" in sys.argv or "-v" in sys.argv

    revs = _load_revs()
    referenced: Set[str] = set()
    for fn, down in revs.values():
        referenced |= _resolve_referenced_ids(down)

    # Dangling references — a `down_revision` points at an id that doesn't exist.
    dangling: Dict[str, str] = {}
    for ref in referenced:
        if ref not in revs:
            for r, (fn, d) in revs.items():
                if ref in _resolve_referenced_ids(d):
                    dangling[r] = ref

    heads = sorted(set(revs) - referenced)
    modern_heads = [h for h in heads if h not in LEGACY_ORPHAN_HEADS]

    if verbose:
        print(f"Total revisions: {len(revs)}")
        print(f"All heads:       {len(heads)}")
        print(f"Legacy orphans:  {len(LEGACY_ORPHAN_HEADS & set(heads))}")
        print(f"Modern heads:    {len(modern_heads)}")
        for h in modern_heads:
            print(f"  - {h}  ({revs[h][0]})")

    failed = False

    if dangling:
        print("\nERROR: dangling down_revision references", file=sys.stderr)
        for rev, ref in sorted(dangling.items()):
            print(f"  {rev} ({revs[rev][0]}) -> {ref!r} (not found)", file=sys.stderr)
        failed = True

    if len(modern_heads) > 1:
        print("\nERROR: multiple modern heads — alembic upgrade head will fail", file=sys.stderr)
        for h in modern_heads:
            print(f"  - {h}  ({revs[h][0]})", file=sys.stderr)
        print(
            "\nFix by re-chaining one of them onto the other "
            "(rename the file, update revision + down_revision).",
            file=sys.stderr,
        )
        failed = True

    if failed:
        return 1

    if not verbose:
        print(f"OK — single modern head: {modern_heads[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
