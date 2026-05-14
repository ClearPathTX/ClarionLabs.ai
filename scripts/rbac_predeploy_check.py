#!/usr/bin/env python3
"""Pre-deploy risk audit for the RBAC refactor.

Run against staging (and prod, before the migration 194 deploy) to flag
data that would cause access regressions:

  1. Users with NULL `user_type` whose Clarion-internal `User.role` axis
     fallback won't fire (the gate reads `user_type == 'internal'`). The
     `getattr` default in the gate code is `'internal'`, so NULL would
     incidentally pass — but explicit `'internal'` is safer to read in an
     audit log six months from now.

  2. SaaS users (`user_type='saas'`) without an active OrganizationMember
     row. Tenant-scoped routes 403 these users on every request. Should
     be zero in well-formed data.

  3. organization_members.role rows still on the legacy axis
     (`member/editor/viewer/rep_admin`). Should be zero after migration 194.

  4. Confirms alembic_version is at the RBAC chain head.

Exits non-zero if any check fails — wire into the deploy pipeline as a
pre-flight gate.

Usage:
    python scripts/rbac_predeploy_check.py
"""
import sys

from sqlalchemy import create_engine, text

from app.core.config import settings


EXPECTED_ALEMBIC_HEAD = "194_rbac_role_rename"
LEGACY_MEMBER_ROLES = ("member", "editor", "viewer", "rep_admin")


def main() -> int:
    eng = create_engine(settings.DATABASE_URI)
    failures: list[str] = []

    with eng.connect() as c:
        # 1. Alembic head
        head = c.execute(text("SELECT version_num FROM alembic_version")).scalar()
        print(f"[1] alembic_version = {head!r}")
        if head != EXPECTED_ALEMBIC_HEAD:
            failures.append(
                f"alembic_version is {head!r}, expected {EXPECTED_ALEMBIC_HEAD!r}. "
                "Run `alembic upgrade head` first — and if CPTS has stamped its "
                "own revision, reset via: "
                "UPDATE alembic_version SET version_num = "
                "'192_backfill_vob_status_from_eligibility'; then `alembic upgrade head`."
            )

        # 2. user_type distribution
        print("\n[2] users.user_type distribution:")
        for ut, cnt in c.execute(text(
            "SELECT COALESCE(user_type, '(NULL)'), COUNT(*) FROM users "
            "GROUP BY user_type ORDER BY COUNT(*) DESC"
        )):
            print(f"      {ut:14s} {cnt}")

        # 3. NULL user_type on staff accounts
        null_staff = c.execute(text(
            "SELECT COUNT(*) FROM users "
            "WHERE user_type IS NULL "
            "  AND role IN ('admin','clearpath_employee','rep_admin')"
        )).scalar() or 0
        print(f"\n[3] staff users with NULL user_type: {null_staff}")
        if null_staff > 0:
            failures.append(
                f"{null_staff} Clarion-staff users have NULL user_type. "
                "Backfill before deploy: "
                "UPDATE users SET user_type='internal' "
                "WHERE user_type IS NULL "
                "AND role IN ('admin','clearpath_employee','rep_admin');"
            )

        # 4. SaaS users with no active membership
        orphans = c.execute(text(
            """
            SELECT COUNT(*) FROM users u
            WHERE u.user_type = 'saas'
              AND NOT EXISTS (
                SELECT 1 FROM organization_members m
                WHERE m.user_id = u.id AND m.status = 'active'
              )
            """
        )).scalar() or 0
        print(f"[4] SaaS users without active org membership: {orphans}")
        if orphans > 0:
            failures.append(
                f"{orphans} SaaS users have no active OrganizationMember. "
                "They will 403 on every tenant-scoped endpoint. "
                "Investigate before deploy."
            )

        # 5. Legacy roles still on organization_members
        legacy_rows = c.execute(text(
            "SELECT role, COUNT(*) FROM organization_members "
            f"WHERE role IN ({','.join(repr(r) for r in LEGACY_MEMBER_ROLES)}) "
            "GROUP BY role"
        )).fetchall()
        print(f"\n[5] organization_members on legacy roles: "
              f"{[(r[0], r[1]) for r in legacy_rows] if legacy_rows else '(none)'}")
        if legacy_rows:
            failures.append(
                f"organization_members still on legacy roles: "
                f"{[(r[0], r[1]) for r in legacy_rows]}. "
                "Migration 194 should have renamed these. Re-run it."
            )

    print()
    if failures:
        print("RBAC pre-deploy check: FAIL")
        for i, f in enumerate(failures, 1):
            print(f"  {i}. {f}")
        return 1

    print("RBAC pre-deploy check: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
