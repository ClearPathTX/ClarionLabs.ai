"""
Service-layer tests for the Schedule module (Phase 1).

Self-contained: builds its own SQLite engine with only the tables this
module needs. Avoids the shared `tests/conftest.py` engine which has a
pre-existing incompatibility with the `Template` table under SQLite.
Mirrors the pattern from `tests/test_capability_gate.py`.

Phase 1 covers: one-off shift creation, admin range query, rep week view.
Templates, publish flow, claim/release land in subsequent phases.
"""
from __future__ import annotations

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-schedule-tests-minimum-32-chars-long")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

from datetime import date, time
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, event
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


# Postgres-type → SQLite shims (mirrors conftest.py).
@compiles(JSONB, "sqlite")
def _jsonb_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(ARRAY, "sqlite")
def _array_sqlite(type_, compiler, **kw):
    return "TEXT"


@compiles(TSVECTOR, "sqlite")
def _tsvector_sqlite(type_, compiler, **kw):
    return "TEXT"


try:
    from pgvector.sqlalchemy import Vector as _PgVector

    @compiles(_PgVector, "sqlite")
    def _pgvector_sqlite(type_, compiler, **kw):
        return "TEXT"
except ImportError:
    pass


from app.db.session import Base
from app.models.sqlalchemy_models import (
    Organization,
    OrganizationMember,
    ScheduleDropRequest,
    ScheduleEventLog,
    ScheduleShift,
    ScheduleSlot,
    ScheduleTemplate,
    ScheduleTemplateSlot,
    User,
)
from app.routes.schedule.schemas import ShiftCreateRequest, SlotInput
from app.services import schedule_service


ORG_A_ID = "00000000-0000-4000-a000-aaaaaaaa0001"
ORG_B_ID = "00000000-0000-4000-a000-bbbbbbbb0002"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

_SCHEDULE_TABLES = [
    Organization.__table__,
    User.__table__,
    OrganizationMember.__table__,
    ScheduleTemplate.__table__,
    ScheduleTemplateSlot.__table__,
    ScheduleShift.__table__,
    ScheduleSlot.__table__,
    ScheduleEventLog.__table__,
    ScheduleDropRequest.__table__,
]


@pytest.fixture
def db():
    """Fresh per-test session.

    Defaults to SQLite in-memory for speed. Set ``SCHEDULE_TEST_DB_URL`` to
    a Postgres URL (e.g. ``postgresql://user:pass@host:5432/scratch_db``)
    to run the same suite against a real Postgres instance — catches
    Postgres-specific issues SQLite tests miss (partial indexes, FOR
    UPDATE locking, JSONB semantics, etc.) before staging deploy.

    The Postgres path DROPS and recreates the schedule tables for each
    test to keep isolation. Run with a scratch DB, never against
    production or staging data.
    """
    pg_url = os.environ.get("SCHEDULE_TEST_DB_URL")
    if pg_url:
        engine = create_engine(pg_url, poolclass=StaticPool)
        # Best-effort clean-up of any prior run's data before this test.
        Base.metadata.drop_all(bind=engine, tables=list(reversed(_SCHEDULE_TABLES)))
    else:
        engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_conn, connection_record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

    Base.metadata.create_all(bind=engine, tables=_SCHEDULE_TABLES)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()
    if pg_url:
        # Leave the DB clean for the next test.
        Base.metadata.drop_all(bind=engine, tables=list(reversed(_SCHEDULE_TABLES)))
    engine.dispose()


@pytest.fixture
def orgs_and_users(db):
    """Two orgs, one admin user per org with admin membership."""
    org_a = Organization(id=ORG_A_ID, name="Org Alpha", slug="org-alpha", status="active")
    org_b = Organization(id=ORG_B_ID, name="Org Beta", slug="org-beta", status="active")
    db.add_all([org_a, org_b])
    user_a = User(email="a@a.test", hashed_password="x", full_name="Admin A", is_active=True, role="admin")
    user_b = User(email="b@b.test", hashed_password="x", full_name="Admin B", is_active=True, role="admin")
    db.add_all([user_a, user_b])
    db.flush()
    mem_a = OrganizationMember(
        id="mem-a", organization_id=ORG_A_ID, user_id=user_a.id, role="admin", status="active",
    )
    mem_b = OrganizationMember(
        id="mem-b", organization_id=ORG_B_ID, user_id=user_b.id, role="admin", status="active",
    )
    db.add_all([mem_a, mem_b])
    db.commit()
    return {"user_a": user_a, "user_b": user_b, "org_a": org_a, "org_b": org_b}


def _ctx(orgs_and_users, org_key: str = "org_a", user_key: str = "user_a"):
    return SimpleNamespace(
        organization=orgs_and_users[org_key],
        org_id=orgs_and_users[org_key].id,
        user=orgs_and_users[user_key],
        membership=SimpleNamespace(role="admin"),
        is_platform_admin=False,
    )


def _shift_payload(**overrides) -> ShiftCreateRequest:
    base = dict(
        name="Morning Intake",
        description="Front-desk coverage",
        shift_date=date(2026, 6, 1),
        start_time=time(8, 0),
        end_time=time(12, 0),
        timezone="America/New_York",
        pick_mode="open_claim",
        slots=[
            SlotInput(task_name="Intake desk", count=2, notes=None),
            SlotInput(task_name="Phone coverage", count=1, notes=None),
        ],
    )
    base.update(overrides)
    return ShiftCreateRequest(**base)


# ---------------------------------------------------------------------------
# create_one_off_shift
# ---------------------------------------------------------------------------

def test_create_one_off_shift_materializes_slots(db, orgs_and_users):
    ctx = _ctx(orgs_and_users)
    result = schedule_service.create_one_off_shift(db, ctx, _shift_payload())

    # 3 slots total: 2 Intake desk + 1 Phone coverage.
    assert result.status == "draft"
    assert result.pick_mode == "open_claim"
    assert len(result.slots) == 3
    assert {s.task_name for s in result.slots} == {"Intake desk", "Phone coverage"}
    assert all(s.status == "open" for s in result.slots)
    assert all(s.assigned_user_id is None for s in result.slots)

    # Audit log row written in the same transaction.
    logs = db.query(ScheduleEventLog).filter(ScheduleEventLog.shift_id == result.id).all()
    assert len(logs) == 1
    assert logs[0].action == "shift_created"
    assert logs[0].actor_user_id == orgs_and_users["user_a"].id
    assert logs[0].organization_id == ORG_A_ID


def test_create_one_off_shift_rejects_inverted_time_range(db, orgs_and_users):
    ctx = _ctx(orgs_and_users)
    payload = _shift_payload(start_time=time(14, 0), end_time=time(12, 0))
    with pytest.raises(ValueError, match="end_time must be after start_time"):
        schedule_service.create_one_off_shift(db, ctx, payload)


def test_shift_create_request_requires_at_least_one_slot():
    with pytest.raises(ValidationError):
        ShiftCreateRequest(
            name="Empty",
            shift_date=date(2026, 6, 1),
            start_time=time(8, 0),
            end_time=time(12, 0),
            slots=[],
        )


# ---------------------------------------------------------------------------
# list_admin_shifts
# ---------------------------------------------------------------------------

def test_list_admin_shifts_filters_by_date_range(db, orgs_and_users):
    ctx = _ctx(orgs_and_users)
    schedule_service.create_one_off_shift(db, ctx, _shift_payload(shift_date=date(2026, 6, 1), name="Mon"))
    schedule_service.create_one_off_shift(db, ctx, _shift_payload(shift_date=date(2026, 6, 3), name="Wed"))
    schedule_service.create_one_off_shift(db, ctx, _shift_payload(shift_date=date(2026, 6, 10), name="Outside"))

    result = schedule_service.list_admin_shifts(db, ctx, date(2026, 6, 1), date(2026, 6, 7))
    assert [s.name for s in result] == ["Mon", "Wed"]
    assert all(len(s.slots) == 3 for s in result)


def test_list_admin_shifts_does_not_leak_across_orgs(db, orgs_and_users):
    ctx_a = _ctx(orgs_and_users, org_key="org_a", user_key="user_a")
    ctx_b = _ctx(orgs_and_users, org_key="org_b", user_key="user_b")
    schedule_service.create_one_off_shift(db, ctx_a, _shift_payload(name="Alpha-only"))
    schedule_service.create_one_off_shift(db, ctx_b, _shift_payload(name="Beta-only"))

    a_shifts = schedule_service.list_admin_shifts(db, ctx_a, date(2026, 6, 1), date(2026, 6, 30))
    b_shifts = schedule_service.list_admin_shifts(db, ctx_b, date(2026, 6, 1), date(2026, 6, 30))
    assert [s.name for s in a_shifts] == ["Alpha-only"]
    assert [s.name for s in b_shifts] == ["Beta-only"]


def test_list_admin_shifts_hides_cancelled_by_default(db, orgs_and_users):
    ctx = _ctx(orgs_and_users)
    keep = schedule_service.create_one_off_shift(db, ctx, _shift_payload(shift_date=date(2026, 6, 1), name="Keep"))
    dropped = schedule_service.create_one_off_shift(db, ctx, _shift_payload(shift_date=date(2026, 6, 3), name="Cancelled"))

    from app.models.sqlalchemy_models import ScheduleShift
    db.query(ScheduleShift).filter(ScheduleShift.id == dropped.id).update({"status": "cancelled"})
    db.commit()

    default_view = schedule_service.list_admin_shifts(db, ctx, date(2026, 6, 1), date(2026, 6, 7))
    assert [s.name for s in default_view] == ["Keep"]

    full_view = schedule_service.list_admin_shifts(db, ctx, date(2026, 6, 1), date(2026, 6, 7), include_cancelled=True)
    assert {s.name for s in full_view} == {"Keep", "Cancelled"}


# ---------------------------------------------------------------------------
# list_rep_week
# ---------------------------------------------------------------------------

def test_rep_week_returns_only_published_shifts(db, orgs_and_users):
    ctx = _ctx(orgs_and_users)
    draft = schedule_service.create_one_off_shift(db, ctx, _shift_payload(name="Draft"))
    pub = schedule_service.create_one_off_shift(
        db, ctx, _shift_payload(name="Published", shift_date=date(2026, 6, 2))
    )

    # Promote the second to published by hand (no publish endpoint yet in Phase 1).
    shift_row = db.query(ScheduleShift).filter(ScheduleShift.id == pub.id).one()
    shift_row.status = "published"
    db.commit()

    result = schedule_service.list_rep_week(db, ctx, date(2026, 6, 1), date(2026, 6, 7))
    assert [s.name for s in result] == ["Published"]
    assert all(s.id != draft.id for s in result)


def test_rep_week_includes_own_assignments_in_assigned_mode(db, orgs_and_users):
    """Even when pick_mode is 'assigned', a rep sees slots assigned to them."""
    ctx = _ctx(orgs_and_users)
    shift = schedule_service.create_one_off_shift(db, ctx, _shift_payload(pick_mode="assigned"))
    shift_row = db.query(ScheduleShift).filter(ScheduleShift.id == shift.id).one()
    shift_row.status = "published"
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.shift_id == shift.id).first()
    slot.assigned_user_id = orgs_and_users["user_a"].id
    slot.status = "assigned"
    db.commit()

    result = schedule_service.list_rep_week(db, ctx, date(2026, 6, 1), date(2026, 6, 7))
    assert len(result) == 1
    assert any(s.assigned_user_id == orgs_and_users["user_a"].id for s in result[0].slots)


# ===========================================================================
# Phase 2 — templates + publish/cancel + assign/unassign
# ===========================================================================

from app.models.sqlalchemy_models import (
    ScheduleDropRequest,
    ScheduleTemplate,
    ScheduleTemplateSlot,
)
from app.routes.schedule.schemas import (
    AssignSlotRequest,
    DropRequestCreate,
    SlotInput,
    TemplateCreateRequest,
    TemplateSlotInput,
    TemplateUpdateRequest,
)
from app.services import schedule_notifications


@pytest.fixture
def captured_emails(monkeypatch):
    """Capture all schedule_notifications email sends; never hit SMTP.

    Also forces the Phase 4 publish_shift_emails Celery dispatch to fall
    through to the synchronous send path. The publish service swallows
    a `.delay()` exception and re-runs the notification inline, so
    monkeypatching delay → raise makes the test path deterministic
    without needing a Celery broker or eager-mode config.
    """
    log: list[tuple[str, str]] = []

    def fake_send(self, to_email, subject, body_html, body_text=None):
        log.append((to_email, subject))
        return True

    monkeypatch.setattr(
        schedule_notifications._email,
        "send_email",
        fake_send.__get__(schedule_notifications._email),
    )

    # Bypass Celery dispatch so the sync fallback fires and `_email.send_email`
    # gets called (which the patched method captures into the log).
    from app.workers import schedule_tasks
    def fake_delay(*args, **kwargs):
        raise RuntimeError("broker disabled in tests")
    for task_name in (
        "publish_shift_emails",
        "slot_claimed_emails",
        "slot_assigned_email",
        "shift_cancelled_emails",
        "clock_event_emails",
        "drop_request_submitted_emails",
        "drop_request_resolved_email",
        "weekly_schedule_locked_email",
    ):
        task = getattr(schedule_tasks, task_name, None)
        if task is not None:
            monkeypatch.setattr(task, "delay", fake_delay)

    return log


def _template_payload(**overrides) -> TemplateCreateRequest:
    base = dict(
        name="Weekly Intake",
        description=None,
        pick_mode="open_claim",
        recurrence_rule="FREQ=WEEKLY;BYDAY=MO,WE,FR",
        start_date=date(2026, 6, 1),  # Monday
        end_date=None,
        start_time=time(8, 0),
        end_time=time(12, 0),
        timezone="America/New_York",
        slots=[TemplateSlotInput(task_name="Intake", count=2, notes=None)],
    )
    base.update(overrides)
    return TemplateCreateRequest(**base)


# ---- Templates ------------------------------------------------------------

def test_create_template_persists_slots_and_audit_log(db, orgs_and_users):
    ctx = _ctx(orgs_and_users)
    result = schedule_service.create_template(db, ctx, _template_payload())

    assert result.name == "Weekly Intake"
    assert result.status == "active"
    assert len(result.slots) == 1
    assert result.slots[0].count == 2

    logs = db.query(ScheduleEventLog).filter(
        ScheduleEventLog.template_id == result.id,
        ScheduleEventLog.action == "template_created",
    ).all()
    assert len(logs) == 1


def test_create_template_rejects_invalid_rrule(db, orgs_and_users):
    ctx = _ctx(orgs_and_users)
    payload = _template_payload(recurrence_rule="FREQ=NONSENSE;BYDAY=ZZ")
    with pytest.raises(ValueError, match="invalid recurrence rule"):
        schedule_service.create_template(db, ctx, payload)


def test_list_templates_filters_by_org(db, orgs_and_users):
    ctx_a = _ctx(orgs_and_users, org_key="org_a", user_key="user_a")
    ctx_b = _ctx(orgs_and_users, org_key="org_b", user_key="user_b")
    schedule_service.create_template(db, ctx_a, _template_payload(name="A only"))
    schedule_service.create_template(db, ctx_b, _template_payload(name="B only"))

    a = schedule_service.list_templates(db, ctx_a)
    b = schedule_service.list_templates(db, ctx_b)
    assert [t.name for t in a] == ["A only"]
    assert [t.name for t in b] == ["B only"]


def test_update_template_replaces_slots_when_supplied(db, orgs_and_users):
    ctx = _ctx(orgs_and_users)
    t = schedule_service.create_template(db, ctx, _template_payload())
    updated = schedule_service.update_template(
        db,
        ctx,
        t.id,
        TemplateUpdateRequest(
            name="Renamed",
            slots=[
                TemplateSlotInput(task_name="Phones", count=1, notes=None),
                TemplateSlotInput(task_name="Front desk", count=3, notes="cover gaps"),
            ],
        ),
    )
    assert updated.name == "Renamed"
    assert {s.task_name for s in updated.slots} == {"Phones", "Front desk"}


def test_archive_template_cancels_future_shifts(db, orgs_and_users):
    ctx = _ctx(orgs_and_users)
    t = schedule_service.create_template(db, ctx, _template_payload())
    # Manually attach a future shift to this template.
    future_shift = ScheduleShift(
        organization_id=ctx.org_id,
        template_id=t.id,
        name="Future",
        shift_date=date(2030, 1, 1),
        start_time=time(8, 0),
        end_time=time(12, 0),
        pick_mode="open_claim",
        status="published",
        created_by_user_id=orgs_and_users["user_a"].id,
    )
    db.add(future_shift)
    db.commit()
    result = schedule_service.archive_template(db, ctx, t.id)
    assert result.status == "archived"
    db.refresh(future_shift)
    assert future_shift.status == "cancelled"


# ---- Template expansion ---------------------------------------------------

def test_expand_template_generates_shifts(db, orgs_and_users):
    ctx = _ctx(orgs_and_users)
    t = schedule_service.create_template(db, ctx, _template_payload())
    resp = schedule_service.expand_template(db, ctx, t.id, until_date=date(2026, 6, 7))
    # M W F from Jun 1 → Jun 7 = 3 shifts.
    assert resp.generated_shifts == 3
    assert resp.skipped_existing == 0
    rows = db.query(ScheduleShift).filter(ScheduleShift.template_id == t.id).all()
    assert len(rows) == 3
    assert all(s.status == "draft" for s in rows)
    # Each generated shift should carry the template's slot blueprint
    # (2 Intake slots).
    for shift in rows:
        assert len(shift.slots) == 2
        assert all(s.task_name == "Intake" for s in shift.slots)


def test_expand_template_is_idempotent(db, orgs_and_users):
    ctx = _ctx(orgs_and_users)
    t = schedule_service.create_template(db, ctx, _template_payload())
    first = schedule_service.expand_template(db, ctx, t.id, until_date=date(2026, 6, 7))
    second = schedule_service.expand_template(db, ctx, t.id, until_date=date(2026, 6, 7))
    assert first.generated_shifts == 3
    assert second.generated_shifts == 0
    assert second.skipped_existing == 3


def test_expand_template_respects_end_date(db, orgs_and_users):
    ctx = _ctx(orgs_and_users)
    t = schedule_service.create_template(
        db,
        ctx,
        _template_payload(end_date=date(2026, 6, 5)),
    )
    resp = schedule_service.expand_template(db, ctx, t.id, until_date=date(2026, 6, 30))
    # M W F up to Jun 5 = 3 shifts (Jun 1, 3, 5).
    assert resp.generated_shifts == 3
    assert resp.horizon_end == date(2026, 6, 5)


def test_expand_archived_template_raises(db, orgs_and_users):
    ctx = _ctx(orgs_and_users)
    t = schedule_service.create_template(db, ctx, _template_payload())
    schedule_service.archive_template(db, ctx, t.id)
    with pytest.raises(ValueError, match="archived"):
        schedule_service.expand_template(db, ctx, t.id, until_date=date(2026, 6, 30))


def test_template_with_assigned_user_materializes_as_assigned(db, orgs_and_users, rep_user):
    """
    A template_slot row with assigned_user_id pre-populates the materialized
    slots: status='assigned', assigned_user_id set, no claim/open state.
    """
    ctx = _ctx(orgs_and_users)
    t = schedule_service.create_template(
        db,
        ctx,
        _template_payload(
            pick_mode="assigned",
            slots=[
                TemplateSlotInput(
                    task_name="Intake",
                    count=2,
                    notes=None,
                    assigned_user_id=rep_user.id,
                ),
            ],
        ),
    )
    # Persisted on the template_slot row.
    tslot = db.query(ScheduleTemplateSlot).filter(
        ScheduleTemplateSlot.template_id == t.id,
    ).one()
    assert tslot.assigned_user_id == rep_user.id

    # Expand and check the materialized slots.
    schedule_service.expand_template(db, ctx, t.id, until_date=date(2026, 6, 7))
    slots = (
        db.query(ScheduleSlot)
        .join(ScheduleShift, ScheduleShift.id == ScheduleSlot.shift_id)
        .filter(ScheduleShift.template_id == t.id)
        .all()
    )
    # 3 shifts (M W F over Jun 1-7) × 2 slots each = 6 slots, all assigned.
    assert len(slots) == 6
    assert all(s.status == "assigned" for s in slots)
    assert all(s.assigned_user_id == rep_user.id for s in slots)
    assert all(s.assigned_at is not None for s in slots)


def test_template_create_rejects_assignment_to_other_orgs_user(db, orgs_and_users):
    """An admin can't assign a template_slot to a user who isn't in their org."""
    ctx_a = _ctx(orgs_and_users, org_key="org_a", user_key="user_a")
    with pytest.raises(ValueError, match="not active members"):
        schedule_service.create_template(
            db,
            ctx_a,
            _template_payload(
                slots=[
                    TemplateSlotInput(
                        task_name="Intake",
                        count=1,
                        notes=None,
                        assigned_user_id=orgs_and_users["user_b"].id,  # in org_b!
                    ),
                ],
            ),
        )


def test_template_update_can_clear_assignment(db, orgs_and_users, rep_user):
    """Removing assigned_user_id from a template slot drops the assignment."""
    ctx = _ctx(orgs_and_users)
    t = schedule_service.create_template(
        db,
        ctx,
        _template_payload(
            slots=[TemplateSlotInput(
                task_name="Intake", count=1, notes=None, assigned_user_id=rep_user.id,
            )],
        ),
    )
    updated = schedule_service.update_template(
        db,
        ctx,
        t.id,
        TemplateUpdateRequest(
            slots=[TemplateSlotInput(task_name="Intake", count=1, notes=None, assigned_user_id=None)],
        ),
    )
    assert updated.slots[0].assigned_user_id is None


# ---- Publish / cancel -----------------------------------------------------

def test_publish_shift_moves_to_published_and_emails(db, orgs_and_users, captured_emails):
    ctx = _ctx(orgs_and_users)
    shift = schedule_service.create_one_off_shift(db, ctx, _shift_payload())
    result = schedule_service.publish_shift(db, ctx, shift.id)
    assert result.status == "published"
    assert result.published_at is not None
    # open_claim mode → at least the admin user (active org member) is emailed.
    assert any("a@a.test" in addr for addr, _ in captured_emails)


def test_publish_shift_idempotent_on_already_published(db, orgs_and_users, captured_emails):
    ctx = _ctx(orgs_and_users)
    shift = schedule_service.create_one_off_shift(db, ctx, _shift_payload())
    schedule_service.publish_shift(db, ctx, shift.id)
    captured_emails.clear()
    # Second publish should not raise and should not re-email.
    again = schedule_service.publish_shift(db, ctx, shift.id)
    assert again.status == "published"
    assert captured_emails == []


def test_publish_shift_rejects_cancelled(db, orgs_and_users):
    ctx = _ctx(orgs_and_users)
    shift = schedule_service.create_one_off_shift(db, ctx, _shift_payload())
    schedule_service.cancel_shift(db, ctx, shift.id)
    with pytest.raises(ValueError, match="cannot publish"):
        schedule_service.publish_shift(db, ctx, shift.id)


def test_cancel_shift_cancels_slots_and_notifies_assignees(
    db, orgs_and_users, captured_emails,
):
    ctx = _ctx(orgs_and_users)
    shift = schedule_service.create_one_off_shift(db, ctx, _shift_payload())
    # Assign first slot to user_a so cancellation has someone to notify.
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.shift_id == shift.id).first()
    slot.assigned_user_id = orgs_and_users["user_a"].id
    slot.status = "assigned"
    db.commit()
    captured_emails.clear()

    result = schedule_service.cancel_shift(db, ctx, shift.id)
    assert result.status == "cancelled"
    assert all(s.status == "cancelled" for s in result.slots)
    assert any("a@a.test" in addr for addr, subject in captured_emails if "cancelled" in subject.lower())


# ---- Assign / unassign ----------------------------------------------------

def test_assign_slot_on_published_shift_emails_assignee(
    db, orgs_and_users, captured_emails,
):
    ctx = _ctx(orgs_and_users)
    shift = schedule_service.create_one_off_shift(db, ctx, _shift_payload())
    schedule_service.publish_shift(db, ctx, shift.id)
    captured_emails.clear()

    slot = db.query(ScheduleSlot).filter(ScheduleSlot.shift_id == shift.id).first()
    result = schedule_service.assign_slot(
        db, ctx, slot.id, AssignSlotRequest(user_id=orgs_and_users["user_a"].id),
    )
    assert result.status == "assigned"
    assert result.assigned_user_id == orgs_and_users["user_a"].id
    assert any("a@a.test" in addr for addr, _ in captured_emails)


def test_assign_slot_on_draft_shift_is_silent(db, orgs_and_users, captured_emails):
    ctx = _ctx(orgs_and_users)
    shift = schedule_service.create_one_off_shift(db, ctx, _shift_payload())
    captured_emails.clear()

    slot = db.query(ScheduleSlot).filter(ScheduleSlot.shift_id == shift.id).first()
    schedule_service.assign_slot(
        db, ctx, slot.id, AssignSlotRequest(user_id=orgs_and_users["user_a"].id),
    )
    # Draft assignment doesn't email — publish triggers the announcement.
    assert captured_emails == []


def test_assign_slot_rejects_non_member(db, orgs_and_users):
    ctx = _ctx(orgs_and_users)
    shift = schedule_service.create_one_off_shift(db, ctx, _shift_payload())
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.shift_id == shift.id).first()
    # user_b belongs to org_b, not org_a → should be rejected by the org_a ctx.
    with pytest.raises(ValueError, match="not an active member"):
        schedule_service.assign_slot(
            db, ctx, slot.id, AssignSlotRequest(user_id=orgs_and_users["user_b"].id),
        )


def test_unassign_slot_returns_to_open(db, orgs_and_users):
    ctx = _ctx(orgs_and_users)
    shift = schedule_service.create_one_off_shift(db, ctx, _shift_payload())
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.shift_id == shift.id).first()
    schedule_service.assign_slot(
        db, ctx, slot.id, AssignSlotRequest(user_id=orgs_and_users["user_a"].id),
    )

    result = schedule_service.unassign_slot(db, ctx, slot.id)
    assert result.status == "open"
    assert result.assigned_user_id is None


# ===========================================================================
# Phase 3 — claim / release (rep self-service)
# ===========================================================================

from datetime import timedelta

from app.services.schedule_service import ConflictError


@pytest.fixture
def rep_user(db, orgs_and_users):
    """Second rep in org_a so we can simulate contention on the same slot."""
    rep = User(
        email="rep2@a.test",
        hashed_password="x",
        full_name="Rep Two",
        is_active=True,
        role="rep",
    )
    db.add(rep)
    db.flush()
    db.add(
        OrganizationMember(
            id="mem-rep2",
            organization_id=ORG_A_ID,
            user_id=rep.id,
            role="rep",
            status="active",
        )
    )
    db.commit()
    return rep


def _rep_ctx(orgs_and_users, rep_user):
    """A TenantContext stand-in scoped to rep_user inside org_a."""
    return SimpleNamespace(
        organization=orgs_and_users["org_a"],
        org_id=ORG_A_ID,
        user=rep_user,
        membership=SimpleNamespace(role="rep"),
        is_platform_admin=False,
    )


def _published_open_claim_shift(db, orgs_and_users):
    """Create + publish an open_claim shift. Returns (shift, first_open_slot)."""
    admin_ctx = _ctx(orgs_and_users)
    shift = schedule_service.create_one_off_shift(
        db,
        admin_ctx,
        _shift_payload(
            pick_mode="open_claim",
            shift_date=date.today() + timedelta(days=2),
        ),
    )
    schedule_service.publish_shift(db, admin_ctx, shift.id)
    slot = (
        db.query(ScheduleSlot)
        .filter(ScheduleSlot.shift_id == shift.id, ScheduleSlot.status == "open")
        .first()
    )
    return shift, slot


def test_claim_slot_happy_path(db, orgs_and_users, rep_user, captured_emails):
    _, slot = _published_open_claim_shift(db, orgs_and_users)
    captured_emails.clear()
    ctx = _rep_ctx(orgs_and_users, rep_user)

    result = schedule_service.claim_slot(db, ctx, slot.id)
    assert result.status == "claimed"
    assert result.assigned_user_id == rep_user.id
    assert result.claimed_at is not None

    # Confirmation went to rep + at least one admin.
    addrs = {addr for addr, _ in captured_emails}
    assert "rep2@a.test" in addrs


def test_claim_slot_rejects_draft_shift(db, orgs_and_users, rep_user):
    admin_ctx = _ctx(orgs_and_users)
    shift = schedule_service.create_one_off_shift(
        db,
        admin_ctx,
        _shift_payload(shift_date=date.today() + timedelta(days=2)),
    )
    # Skip publish — leave as draft.
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.shift_id == shift.id).first()
    ctx = _rep_ctx(orgs_and_users, rep_user)

    with pytest.raises(ValueError, match="not published"):
        schedule_service.claim_slot(db, ctx, slot.id)


def test_claim_slot_rejects_assigned_mode(db, orgs_and_users, rep_user):
    admin_ctx = _ctx(orgs_and_users)
    shift = schedule_service.create_one_off_shift(
        db,
        admin_ctx,
        _shift_payload(
            pick_mode="assigned",
            shift_date=date.today() + timedelta(days=2),
        ),
    )
    schedule_service.publish_shift(db, admin_ctx, shift.id)
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.shift_id == shift.id).first()
    ctx = _rep_ctx(orgs_and_users, rep_user)

    with pytest.raises(ValueError, match="open-claim"):
        schedule_service.claim_slot(db, ctx, slot.id)


def test_claim_slot_rejects_past_shift(db, orgs_and_users, rep_user):
    admin_ctx = _ctx(orgs_and_users)
    shift = schedule_service.create_one_off_shift(
        db,
        admin_ctx,
        _shift_payload(shift_date=date.today() - timedelta(days=1)),
    )
    schedule_service.publish_shift(db, admin_ctx, shift.id)
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.shift_id == shift.id).first()
    ctx = _rep_ctx(orgs_and_users, rep_user)

    with pytest.raises(ValueError, match="in the past"):
        schedule_service.claim_slot(db, ctx, slot.id)


def test_claim_second_claimer_gets_conflict(db, orgs_and_users, rep_user):
    """The status-check guard inside the lock rejects the second claimer."""
    _, slot = _published_open_claim_shift(db, orgs_and_users)
    rep_ctx = _rep_ctx(orgs_and_users, rep_user)
    admin_ctx_as_rep = _ctx(orgs_and_users)  # user_a (admin) also claims it first

    schedule_service.claim_slot(db, admin_ctx_as_rep, slot.id)
    # Now rep_user (second arrival) tries the same slot — should 409.
    with pytest.raises(ConflictError):
        schedule_service.claim_slot(db, rep_ctx, slot.id)


def test_claim_writes_audit_log(db, orgs_and_users, rep_user):
    _, slot = _published_open_claim_shift(db, orgs_and_users)
    ctx = _rep_ctx(orgs_and_users, rep_user)
    schedule_service.claim_slot(db, ctx, slot.id)

    log = (
        db.query(ScheduleEventLog)
        .filter(
            ScheduleEventLog.slot_id == slot.id,
            ScheduleEventLog.action == "claimed",
        )
        .one_or_none()
    )
    assert log is not None
    assert log.actor_user_id == rep_user.id


# Self-release was removed in Phase 5 — reps now submit drop requests instead.
# See the "drop request lifecycle" tests further below for coverage.


# ===========================================================================
# Phase 4 — audit log + Celery tasks
# ===========================================================================

from app.workers import schedule_tasks


def test_list_shift_events_returns_newest_first(db, orgs_and_users, captured_emails):
    ctx = _ctx(orgs_and_users)
    shift = schedule_service.create_one_off_shift(db, ctx, _shift_payload())
    schedule_service.publish_shift(db, ctx, shift.id)
    schedule_service.cancel_shift(db, ctx, shift.id)

    events = schedule_service.list_shift_events(db, ctx, shift.id)
    actions = [e.action for e in events]
    # Most-recent first: cancelled → published → shift_created.
    assert actions[0] == "cancelled"
    assert actions[-1] == "shift_created"
    # Actor name is resolved.
    assert all(e.actor_name == "Admin A" for e in events)


def test_list_shift_events_404_on_unknown_shift(db, orgs_and_users):
    ctx = _ctx(orgs_and_users)
    with pytest.raises(LookupError):
        schedule_service.list_shift_events(db, ctx, "00000000-0000-0000-0000-000000000000")


def test_send_shift_reminders_only_picks_tomorrows_published_shifts(
    db, orgs_and_users, rep_user, monkeypatch,
):
    """
    Reminder task selects published shifts dated today+1 with a claimed/assigned slot.
    Skips drafts, past shifts, and slots without an assigned user.
    """
    sent_emails: list[tuple[str, str]] = []

    def fake_send(self, to_email, subject, body_html, body_text=None):
        sent_emails.append((to_email, subject))
        return True

    # The reminder task instantiates a fresh EmailService — patch the class method.
    from app.services import email_service as es
    monkeypatch.setattr(es.EmailService, "send_email", fake_send)

    # Force the reminder task to use the test session, not SessionLocal.
    monkeypatch.setattr(schedule_tasks, "SessionLocal", lambda: db)

    admin_ctx = _ctx(orgs_and_users)

    # 1. Eligible: published, tomorrow, slot assigned to rep_user.
    eligible = schedule_service.create_one_off_shift(
        db, admin_ctx, _shift_payload(name="Eligible", shift_date=date.today() + timedelta(days=1)),
    )
    eligible_row = db.query(ScheduleShift).filter(ScheduleShift.id == eligible.id).one()
    eligible_row.status = "published"
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.shift_id == eligible.id).first()
    slot.assigned_user_id = rep_user.id
    slot.status = "assigned"

    # 2. Draft (skipped — not published).
    draft = schedule_service.create_one_off_shift(
        db, admin_ctx, _shift_payload(name="Draft", shift_date=date.today() + timedelta(days=1)),
    )
    s = db.query(ScheduleSlot).filter(ScheduleSlot.shift_id == draft.id).first()
    s.assigned_user_id = rep_user.id
    s.status = "assigned"

    # 3. Wrong day (skipped — 2 days out).
    far = schedule_service.create_one_off_shift(
        db, admin_ctx, _shift_payload(name="Far", shift_date=date.today() + timedelta(days=2)),
    )
    far_row = db.query(ScheduleShift).filter(ScheduleShift.id == far.id).one()
    far_row.status = "published"
    s = db.query(ScheduleSlot).filter(ScheduleSlot.shift_id == far.id).first()
    s.assigned_user_id = rep_user.id
    s.status = "assigned"

    # 4. Unassigned (skipped — no recipient).
    unassigned = schedule_service.create_one_off_shift(
        db, admin_ctx, _shift_payload(name="Unassigned", shift_date=date.today() + timedelta(days=1)),
    )
    unassigned_row = db.query(ScheduleShift).filter(ScheduleShift.id == unassigned.id).one()
    unassigned_row.status = "published"

    db.commit()

    result = schedule_tasks.send_shift_reminders()
    assert result["reminders_sent"] == 1
    assert len(sent_emails) == 1
    assert sent_emails[0][0] == rep_user.email
    assert "Eligible" in sent_emails[0][1]


def test_expand_active_templates_rolls_horizon_forward(db, orgs_and_users, monkeypatch):
    """Active templates get expanded; archived ones are skipped."""
    monkeypatch.setattr(schedule_tasks, "SessionLocal", lambda: db)
    ctx = _ctx(orgs_and_users)

    active = schedule_service.create_template(
        db,
        ctx,
        _template_payload(start_date=date.today(), name="Active weekly"),
    )
    archived = schedule_service.create_template(
        db,
        ctx,
        _template_payload(start_date=date.today(), name="Archived weekly"),
    )
    schedule_service.archive_template(db, ctx, archived.id)

    result = schedule_tasks.expand_active_templates()
    assert result["templates_processed"] == 1
    assert result["total_generated"] >= 1
    # Active template now has materialized shifts.
    shifts = db.query(ScheduleShift).filter(ScheduleShift.template_id == active.id).all()
    assert len(shifts) >= 1
    # Archived template did not.
    archived_shifts = db.query(ScheduleShift).filter(ScheduleShift.template_id == archived.id).all()
    assert len(archived_shifts) == 0


def test_publish_shift_emails_no_op_when_shift_not_published(db, orgs_and_users, monkeypatch):
    """If the shift transitioned away from published between enqueue and dispatch, skip."""
    monkeypatch.setattr(schedule_tasks, "SessionLocal", lambda: db)
    ctx = _ctx(orgs_and_users)
    shift = schedule_service.create_one_off_shift(db, ctx, _shift_payload())
    # Don't publish — leave as draft.
    result = schedule_tasks.publish_shift_emails(shift.id)
    assert result["skipped"] == "not_published"


def test_publish_shift_emails_returns_skipped_when_shift_gone(db, monkeypatch):
    monkeypatch.setattr(schedule_tasks, "SessionLocal", lambda: db)
    result = schedule_tasks.publish_shift_emails("00000000-0000-0000-0000-000000000000")
    assert result["skipped"] == "not_found"


# ---- Weekly schedule digest ------------------------------------------------

def test_weekly_digest_groups_slots_per_rep_and_skips_drafts(
    db, orgs_and_users, rep_user, monkeypatch, captured_emails,
):
    """
    The digest task selects published shifts in the next-7-day window with
    a claimed/assigned slot, groups by user, and sends one email per rep.
    Drafts, cancelled shifts, and out-of-window shifts are excluded.
    """
    monkeypatch.setattr(schedule_tasks, "SessionLocal", lambda: db)

    admin_ctx = _ctx(orgs_and_users)

    def _make(day_offset: int, name: str, status: str, assigned_to=None) -> ScheduleShift:
        shift = schedule_service.create_one_off_shift(
            db,
            admin_ctx,
            _shift_payload(name=name, shift_date=date.today() + timedelta(days=day_offset)),
        )
        row = db.query(ScheduleShift).filter(ScheduleShift.id == shift.id).one()
        row.status = status
        if assigned_to is not None:
            slot = db.query(ScheduleSlot).filter(ScheduleSlot.shift_id == shift.id).first()
            slot.assigned_user_id = assigned_to
            slot.status = "assigned"
        db.commit()
        return row

    # rep_user gets 2 shifts in-window + 1 draft (skipped) + 1 outside window (skipped).
    _make(2, "Mon shift",       "published", assigned_to=rep_user.id)
    _make(5, "Thu shift",       "published", assigned_to=rep_user.id)
    _make(3, "Draft shift",     "draft",     assigned_to=rep_user.id)
    _make(20, "Far-future",     "published", assigned_to=rep_user.id)
    # user_a (admin) gets 1 shift in-window — should also get a digest.
    _make(4, "Admin shift",     "published", assigned_to=orgs_and_users["user_a"].id)

    captured_emails.clear()
    result = schedule_tasks.send_weekly_schedule_digest()
    assert result["reps_with_shifts"] == 2
    assert result["digests_sent"] == 2

    # Each rep got exactly one email.
    addrs = {addr for addr, _ in captured_emails}
    assert addrs == {rep_user.email, orgs_and_users["user_a"].email}


def test_weekly_digest_silent_when_no_eligible_shifts(
    db, orgs_and_users, monkeypatch, captured_emails,
):
    """No shifts assigned in the window → no emails sent."""
    monkeypatch.setattr(schedule_tasks, "SessionLocal", lambda: db)
    captured_emails.clear()

    result = schedule_tasks.send_weekly_schedule_digest()
    assert result["reps_with_shifts"] == 0
    assert result["digests_sent"] == 0
    assert captured_emails == []


# ===========================================================================
# Phase 5 — weekly cap + drop requests
# ===========================================================================

from app.services.schedule_service import MAX_CLAIMS_PER_WEEK


def _published_open_claim_shift_on(db, orgs_and_users, shift_date: date):
    """Helper: published open_claim shift on a specific date with a single open slot."""
    admin_ctx = _ctx(orgs_and_users)
    shift = schedule_service.create_one_off_shift(
        db, admin_ctx, _shift_payload(pick_mode="open_claim", shift_date=shift_date),
    )
    schedule_service.publish_shift(db, admin_ctx, shift.id)
    slot = (
        db.query(ScheduleSlot)
        .filter(ScheduleSlot.shift_id == shift.id, ScheduleSlot.status == "open")
        .first()
    )
    return shift, slot


def test_claim_blocks_when_weekly_cap_reached(db, orgs_and_users, rep_user, captured_emails):
    """A rep at MAX_CLAIMS_PER_WEEK gets ConflictError on the next claim in the same week."""
    rep_ctx = _rep_ctx(orgs_and_users, rep_user)
    # Pick a future Monday so we have 7 free days in the same week.
    today = date.today()
    next_monday = today + timedelta(days=(7 - today.weekday()) % 7 or 7)

    # Fill the cap: claim N slots on N consecutive days within the same week.
    for i in range(MAX_CLAIMS_PER_WEEK):
        _, slot = _published_open_claim_shift_on(
            db, orgs_and_users, next_monday + timedelta(days=i),
        )
        schedule_service.claim_slot(db, rep_ctx, slot.id)

    # Next claim within the same week should 409.
    _, overflow_slot = _published_open_claim_shift_on(
        db, orgs_and_users, next_monday + timedelta(days=MAX_CLAIMS_PER_WEEK),
    )
    # Tue–Sat→Sun (5..6) — but if cap=5 + 5 days into a week, day index 5 is still
    # within Mon-Sun of the same week. (Mon=0, Sun=6, so 0..5 inclusive = same week.)
    with pytest.raises(ConflictError, match="weekly_cap_reached"):
        schedule_service.claim_slot(db, rep_ctx, overflow_slot.id)


def test_claim_at_exactly_cap_fires_week_locked_email(
    db, orgs_and_users, rep_user, captured_emails,
):
    """Hitting the cap on a claim sends the 'your shifts this week' confirmation."""
    rep_ctx = _rep_ctx(orgs_and_users, rep_user)
    today = date.today()
    next_monday = today + timedelta(days=(7 - today.weekday()) % 7 or 7)

    # Claim cap-1 times — no confirmation should fire.
    for i in range(MAX_CLAIMS_PER_WEEK - 1):
        _, slot = _published_open_claim_shift_on(
            db, orgs_and_users, next_monday + timedelta(days=i),
        )
        schedule_service.claim_slot(db, rep_ctx, slot.id)
    captured_emails.clear()

    # Final claim hits the cap — confirmation email should land for the rep.
    _, last_slot = _published_open_claim_shift_on(
        db, orgs_and_users, next_monday + timedelta(days=MAX_CLAIMS_PER_WEEK - 1),
    )
    schedule_service.claim_slot(db, rep_ctx, last_slot.id)

    digest_to_rep = [
        s for addr, s in captured_emails
        if addr == rep_user.email and "shifts this week" in s.lower()
    ]
    assert len(digest_to_rep) == 1


def test_week_usage_reflects_current_claims(db, orgs_and_users, rep_user):
    rep_ctx = _rep_ctx(orgs_and_users, rep_user)
    today = date.today()
    next_monday = today + timedelta(days=(7 - today.weekday()) % 7 or 7)

    _, slot = _published_open_claim_shift_on(db, orgs_and_users, next_monday)
    schedule_service.claim_slot(db, rep_ctx, slot.id)

    usage = schedule_service.get_rep_week_usage(db, rep_ctx, next_monday)
    assert usage.claims_used == 1
    assert usage.max_per_week == MAX_CLAIMS_PER_WEEK
    assert usage.has_pending_drop_request is False


# ---- Drop request lifecycle ------------------------------------------------

def test_request_drop_creates_pending_row_and_notifies_admins(
    db, orgs_and_users, rep_user, captured_emails,
):
    rep_ctx = _rep_ctx(orgs_and_users, rep_user)
    _, slot = _published_open_claim_shift(db, orgs_and_users)
    schedule_service.claim_slot(db, rep_ctx, slot.id)
    captured_emails.clear()

    req = schedule_service.request_drop(
        db, rep_ctx, slot.id, DropRequestCreate(reason="Family emergency"),
    )
    assert req.status == "pending"
    assert req.reason == "Family emergency"

    # Admin (user_a) gets the notification.
    assert any(
        addr == "a@a.test" and "drop request" in subj.lower()
        for addr, subj in captured_emails
    )

    # Slot still belongs to the rep — drop is pending review, not auto-applied.
    db.refresh_from_engine = None
    slot_row = db.query(ScheduleSlot).filter(ScheduleSlot.id == slot.id).one()
    assert slot_row.status == "claimed"
    assert slot_row.assigned_user_id == rep_user.id


def test_request_drop_rejects_non_owner(db, orgs_and_users, rep_user):
    """A rep can't drop a slot that's claimed by someone else."""
    _, slot = _published_open_claim_shift(db, orgs_and_users)
    admin_ctx = _ctx(orgs_and_users)
    schedule_service.claim_slot(db, admin_ctx, slot.id)  # user_a claims

    rep_ctx = _rep_ctx(orgs_and_users, rep_user)
    with pytest.raises(PermissionError):
        schedule_service.request_drop(db, rep_ctx, slot.id, DropRequestCreate(reason=None))


def test_request_drop_rejects_duplicate_pending(db, orgs_and_users, rep_user, captured_emails):
    rep_ctx = _rep_ctx(orgs_and_users, rep_user)
    _, slot = _published_open_claim_shift(db, orgs_and_users)
    schedule_service.claim_slot(db, rep_ctx, slot.id)

    schedule_service.request_drop(db, rep_ctx, slot.id, DropRequestCreate(reason=None))
    with pytest.raises(ConflictError, match="already_pending"):
        schedule_service.request_drop(db, rep_ctx, slot.id, DropRequestCreate(reason=None))


def test_approve_drop_unassigns_slot_and_notifies_rep(
    db, orgs_and_users, rep_user, captured_emails,
):
    rep_ctx = _rep_ctx(orgs_and_users, rep_user)
    _, slot = _published_open_claim_shift(db, orgs_and_users)
    schedule_service.claim_slot(db, rep_ctx, slot.id)
    req = schedule_service.request_drop(db, rep_ctx, slot.id, DropRequestCreate(reason=None))
    captured_emails.clear()

    admin_ctx = _ctx(orgs_and_users)
    result = schedule_service.approve_drop_request(db, admin_ctx, req.id)
    assert result.status == "approved"
    assert result.resolved_by_user_id == orgs_and_users["user_a"].id

    # Slot is back to open + unassigned.
    db.refresh_from_engine = None
    slot_row = db.query(ScheduleSlot).filter(ScheduleSlot.id == slot.id).one()
    assert slot_row.status == "open"
    assert slot_row.assigned_user_id is None

    # Rep gets the "you're off" email.
    assert any(
        addr == rep_user.email and "you're off" in subj.lower()
        for addr, subj in captured_emails
    )


def test_deny_drop_keeps_slot_assigned(db, orgs_and_users, rep_user, captured_emails):
    rep_ctx = _rep_ctx(orgs_and_users, rep_user)
    _, slot = _published_open_claim_shift(db, orgs_and_users)
    schedule_service.claim_slot(db, rep_ctx, slot.id)
    req = schedule_service.request_drop(db, rep_ctx, slot.id, DropRequestCreate(reason=None))
    captured_emails.clear()

    admin_ctx = _ctx(orgs_and_users)
    result = schedule_service.deny_drop_request(db, admin_ctx, req.id)
    assert result.status == "denied"

    # Slot unchanged.
    slot_row = db.query(ScheduleSlot).filter(ScheduleSlot.id == slot.id).one()
    assert slot_row.status == "claimed"
    assert slot_row.assigned_user_id == rep_user.id

    # Rep gets the "denied" email.
    assert any(
        addr == rep_user.email and "denied" in subj.lower()
        for addr, subj in captured_emails
    )


def test_double_approve_is_rejected(db, orgs_and_users, rep_user, captured_emails):
    rep_ctx = _rep_ctx(orgs_and_users, rep_user)
    _, slot = _published_open_claim_shift(db, orgs_and_users)
    schedule_service.claim_slot(db, rep_ctx, slot.id)
    req = schedule_service.request_drop(db, rep_ctx, slot.id, DropRequestCreate(reason=None))

    admin_ctx = _ctx(orgs_and_users)
    schedule_service.approve_drop_request(db, admin_ctx, req.id)
    with pytest.raises(ValueError, match="already"):
        schedule_service.approve_drop_request(db, admin_ctx, req.id)


def test_list_drop_requests_filters_by_org_and_status(
    db, orgs_and_users, rep_user, captured_emails,
):
    rep_ctx = _rep_ctx(orgs_and_users, rep_user)
    _, slot = _published_open_claim_shift(db, orgs_and_users)
    schedule_service.claim_slot(db, rep_ctx, slot.id)
    schedule_service.request_drop(db, rep_ctx, slot.id, DropRequestCreate(reason=None))

    admin_ctx = _ctx(orgs_and_users)
    pending = schedule_service.list_drop_requests(db, admin_ctx, status="pending")
    assert len(pending) == 1
    assert pending[0].rep_user_id == rep_user.id

    # Cross-org isolation: org B admin sees none.
    admin_b_ctx = _ctx(orgs_and_users, org_key="org_b", user_key="user_b")
    assert schedule_service.list_drop_requests(db, admin_b_ctx) == []


# ===========================================================================
# Phase 6 — clock-in / clock-out
# ===========================================================================

def _today_published_slot_for_rep(db, orgs_and_users, rep_user) -> tuple:
    """Helper: published shift today with one slot assigned to rep_user."""
    admin_ctx = _ctx(orgs_and_users)
    shift = schedule_service.create_one_off_shift(
        db, admin_ctx,
        _shift_payload(pick_mode="assigned", shift_date=date.today()),
    )
    schedule_service.publish_shift(db, admin_ctx, shift.id)
    slot = (
        db.query(ScheduleSlot)
        .filter(ScheduleSlot.shift_id == shift.id)
        .first()
    )
    slot.assigned_user_id = rep_user.id
    slot.status = "assigned"
    db.commit()
    return shift, slot


def test_clock_in_sets_timestamp_and_notifies_admins(
    db, orgs_and_users, rep_user, captured_emails,
):
    _, slot = _today_published_slot_for_rep(db, orgs_and_users, rep_user)
    captured_emails.clear()
    rep_ctx = _rep_ctx(orgs_and_users, rep_user)

    result = schedule_service.clock_in(db, rep_ctx, slot.id)
    assert result.clocked_in_at is not None
    assert result.clocked_out_at is None

    # Admin (user_a is admin in org_a) gets notified.
    assert any(
        addr == "a@a.test" and "clocked in" in subj.lower()
        for addr, subj in captured_emails
    )

    log = (
        db.query(ScheduleEventLog)
        .filter(
            ScheduleEventLog.slot_id == slot.id,
            ScheduleEventLog.action == "clocked_in",
        )
        .one_or_none()
    )
    assert log is not None
    assert log.actor_user_id == rep_user.id


def test_clock_in_rejects_non_owner(db, orgs_and_users, rep_user):
    _, slot = _today_published_slot_for_rep(db, orgs_and_users, rep_user)
    # user_a is admin, not assigned to this slot.
    with pytest.raises(PermissionError):
        schedule_service.clock_in(db, _ctx(orgs_and_users), slot.id)


def test_clock_in_rejects_draft_shift(db, orgs_and_users, rep_user):
    admin_ctx = _ctx(orgs_and_users)
    shift = schedule_service.create_one_off_shift(
        db, admin_ctx,
        _shift_payload(pick_mode="assigned", shift_date=date.today()),
    )
    # Don't publish — leave as draft.
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.shift_id == shift.id).first()
    slot.assigned_user_id = rep_user.id
    slot.status = "assigned"
    db.commit()
    with pytest.raises(ValueError, match="not published"):
        schedule_service.clock_in(db, _rep_ctx(orgs_and_users, rep_user), slot.id)


def test_clock_in_rejects_non_today_shift(db, orgs_and_users, rep_user):
    admin_ctx = _ctx(orgs_and_users)
    shift = schedule_service.create_one_off_shift(
        db, admin_ctx,
        _shift_payload(pick_mode="assigned", shift_date=date.today() + timedelta(days=2)),
    )
    schedule_service.publish_shift(db, admin_ctx, shift.id)
    slot = db.query(ScheduleSlot).filter(ScheduleSlot.shift_id == shift.id).first()
    slot.assigned_user_id = rep_user.id
    slot.status = "assigned"
    db.commit()
    with pytest.raises(ValueError, match="shift's own day"):
        schedule_service.clock_in(db, _rep_ctx(orgs_and_users, rep_user), slot.id)


def test_double_clock_in_is_conflict(db, orgs_and_users, rep_user, captured_emails):
    _, slot = _today_published_slot_for_rep(db, orgs_and_users, rep_user)
    rep_ctx = _rep_ctx(orgs_and_users, rep_user)
    schedule_service.clock_in(db, rep_ctx, slot.id)
    with pytest.raises(ConflictError, match="already_clocked_in"):
        schedule_service.clock_in(db, rep_ctx, slot.id)


def test_clock_out_requires_prior_clock_in(db, orgs_and_users, rep_user):
    _, slot = _today_published_slot_for_rep(db, orgs_and_users, rep_user)
    rep_ctx = _rep_ctx(orgs_and_users, rep_user)
    with pytest.raises(ValueError, match="clock in before"):
        schedule_service.clock_out(db, rep_ctx, slot.id)


def test_clock_out_sets_timestamp_and_audit_includes_duration(
    db, orgs_and_users, rep_user, captured_emails,
):
    _, slot = _today_published_slot_for_rep(db, orgs_and_users, rep_user)
    rep_ctx = _rep_ctx(orgs_and_users, rep_user)
    schedule_service.clock_in(db, rep_ctx, slot.id)
    captured_emails.clear()

    result = schedule_service.clock_out(db, rep_ctx, slot.id)
    assert result.clocked_in_at is not None
    assert result.clocked_out_at is not None
    assert result.clocked_out_at >= result.clocked_in_at

    log = (
        db.query(ScheduleEventLog)
        .filter(
            ScheduleEventLog.slot_id == slot.id,
            ScheduleEventLog.action == "clocked_out",
        )
        .one_or_none()
    )
    assert log is not None
    assert "duration_seconds" in (log.payload or {})

    # Admin sees the clock-out notification.
    assert any(
        addr == "a@a.test" and "clocked out" in subj.lower()
        for addr, subj in captured_emails
    )


def test_double_clock_out_is_conflict(db, orgs_and_users, rep_user, captured_emails):
    _, slot = _today_published_slot_for_rep(db, orgs_and_users, rep_user)
    rep_ctx = _rep_ctx(orgs_and_users, rep_user)
    schedule_service.clock_in(db, rep_ctx, slot.id)
    schedule_service.clock_out(db, rep_ctx, slot.id)
    with pytest.raises(ConflictError, match="already_clocked_out"):
        schedule_service.clock_out(db, rep_ctx, slot.id)
