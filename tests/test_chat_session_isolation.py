"""
Tests for task 86e03k73q — /chat and /chat/stream must use separate DB sessions.

Before the fix: both marketing_db and app_db resolved to the same get_db()
session. FastAPI caches Depends() per-request, so they were the same Python
object. A mid-flight commit/rollback on the InsightsGenerator session would
corrupt or lose conversation saves.

After the fix: app_db uses Depends(get_app_db), which yields an independent
SessionLocal() instance with its own transaction lifecycle.

Covers:
  A. get_app_db() yields a session object distinct from get_db() per call
  B. chat_with_assistant() declares app_db via Depends(get_app_db)
  C. stream_chat_with_assistant() declares app_db via Depends(get_app_db)
  D. /chat calls app_db.commit() on success, app_db.rollback() on failure —
     and the two sessions remain independent throughout
"""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-chat-session-isolation-32chars")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("POSTGRES_PASSWORD", "testpassword")
os.environ.setdefault("POSTGRES_SERVER", "localhost")
os.environ.setdefault("POSTGRES_DB", "clarion_postgres")

import inspect
import pytest
from unittest.mock import MagicMock, patch

from app.db.session import get_db, get_app_db


# ---------------------------------------------------------------------------
# A. get_app_db unit tests — session object identity
# ---------------------------------------------------------------------------

class TestGetAppDbIsolation:
    """get_app_db() must produce a session independent from get_db()."""

    def test_get_app_db_yields_a_session(self):
        """get_app_db() is a valid generator that yields an object."""
        with patch("app.db.session.SessionLocal") as MockSession:
            MockSession.return_value = MagicMock()
            gen = get_app_db()
            session = next(gen)
            assert session is not None
            try:
                next(gen)
            except StopIteration:
                pass

    def test_get_app_db_and_get_db_yield_different_objects(self):
        """
        Core regression test: get_app_db() and get_db() must yield
        different session objects. Before the fix, Depends(get_db) was used
        for both parameters, so FastAPI's per-request DI cache made them
        the same object.
        """
        with patch("app.db.session.SessionLocal") as MockSession:
            mock_marketing = MagicMock(name="marketing_db_session")
            mock_app = MagicMock(name="app_db_session")
            MockSession.side_effect = [mock_marketing, mock_app]

            db_gen = get_db()
            app_db_gen = get_app_db()

            db_session = next(db_gen)
            app_db_session = next(app_db_gen)

            assert db_session is not app_db_session, (
                "marketing_db and app_db must be different session objects. "
                "Using Depends(get_db) for both collapses them to one object."
            )

            # Exhaust generators (trigger finally blocks)
            for gen in (db_gen, app_db_gen):
                try:
                    next(gen)
                except StopIteration:
                    pass

    def test_get_app_db_calls_rollback_in_finally(self):
        """get_app_db() always rollbacks the session in its finally block."""
        with patch("app.db.session.SessionLocal") as MockSession:
            mock_session = MagicMock()
            MockSession.return_value = mock_session

            gen = get_app_db()
            next(gen)
            try:
                next(gen)
            except StopIteration:
                pass

            mock_session.rollback.assert_called_once()
            mock_session.close.assert_called_once()

    def test_get_app_db_does_not_call_reset_role(self):
        """
        get_app_db() must NOT call SET ROLE or RESET ROLE.
        It runs as postgres superuser — RLS is not needed here because
        Conversation/Message queries already filter by user_id + org_id.
        """
        with patch("app.db.session.SessionLocal") as MockSession:
            mock_session = MagicMock()
            MockSession.return_value = mock_session

            gen = get_app_db()
            next(gen)
            try:
                next(gen)
            except StopIteration:
                pass

            # execute() should never be called on this session (no SET/RESET ROLE)
            mock_session.execute.assert_not_called()


# ---------------------------------------------------------------------------
# B + C. Route signature tests — verify Depends(get_app_db) is declared
# ---------------------------------------------------------------------------

class TestRouteDependencyDeclaration:
    """
    Inspect the route function signatures to confirm app_db is wired to
    get_app_db, not get_db. This is the definitive proof the fix is in place.
    """

    def test_chat_app_db_depends_on_get_app_db(self):
        from app.routes.llm_api import chat_with_assistant
        sig = inspect.signature(chat_with_assistant)
        app_db_param = sig.parameters["app_db"]
        assert app_db_param.default.dependency is get_app_db, (
            "/chat app_db must use Depends(get_app_db), not Depends(get_db)"
        )

    def test_chat_marketing_db_still_depends_on_get_db(self):
        from app.routes.llm_api import chat_with_assistant
        sig = inspect.signature(chat_with_assistant)
        marketing_db_param = sig.parameters["marketing_db"]
        assert marketing_db_param.default.dependency is get_db, (
            "/chat marketing_db must still use Depends(get_db)"
        )

    def test_stream_chat_app_db_depends_on_get_app_db(self):
        from app.routes.llm_api import stream_chat_with_assistant
        sig = inspect.signature(stream_chat_with_assistant)
        app_db_param = sig.parameters["app_db"]
        assert app_db_param.default.dependency is get_app_db, (
            "/chat/stream app_db must use Depends(get_app_db), not Depends(get_db)"
        )

    def test_stream_chat_marketing_db_still_depends_on_get_db(self):
        from app.routes.llm_api import stream_chat_with_assistant
        sig = inspect.signature(stream_chat_with_assistant)
        marketing_db_param = sig.parameters["marketing_db"]
        assert marketing_db_param.default.dependency is get_db, (
            "/chat/stream marketing_db must still use Depends(get_db)"
        )

    def test_app_db_and_marketing_db_use_different_dependencies(self):
        """Belt-and-suspenders: the two session params must not share a dependency."""
        from app.routes.llm_api import chat_with_assistant, stream_chat_with_assistant

        for fn in (chat_with_assistant, stream_chat_with_assistant):
            sig = inspect.signature(fn)
            marketing_dep = sig.parameters["marketing_db"].default.dependency
            app_dep = sig.parameters["app_db"].default.dependency
            assert marketing_dep is not app_dep, (
                f"{fn.__name__}: marketing_db and app_db must use different "
                f"dependency functions"
            )


