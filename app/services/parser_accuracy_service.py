"""
Parser Accuracy Tracking Service

Logs every SmartQueryParser.parse() event to the database for accuracy
measurement over time. Uses the same async queue pattern as TokenUsageTracker
so it never blocks API responses.

Usage:
    # After a parse completes:
    ParserAccuracyService.log_parse(parsed_query, response_time_ms=120, platform="meta")

    # When a correction is received (user answered a clarification):
    ParserAccuracyService.mark_correction(parse_log_id="some-uuid")
"""

from datetime import datetime, timezone
from typing import Optional
from loguru import logger

from app.llm.smart_query_parser import ParsedQuery


class ParserAccuracyService:
    """
    Fire-and-forget service for logging parser accuracy events.

    All methods are static and return immediately — actual DB writes
    happen asynchronously via the queue in parser_accuracy_tasks.py.
    """

    @staticmethod
    def log_parse(
        parsed: ParsedQuery,
        response_time_ms: Optional[int] = None,
        platform: str = "meta",
        user_id: Optional[int] = None,
        organization_id: Optional[str] = None,
    ) -> None:
        """
        Log a parse event for accuracy tracking.

        Call this immediately after SmartQueryParser.parse() returns,
        regardless of outcome (success, timeout, error).

        Args:
            parsed: The ParsedQuery returned by SmartQueryParser.parse()
            response_time_ms: Wall-clock time for the parse call in milliseconds
            platform: 'meta' or 'google'
            user_id: ID of the user who made the request
            organization_id: Organization ID for multi-tenant filtering
        """
        try:
            record = {
                "parse_log_id": parsed.parse_log_id,
                "user_id": user_id,
                "organization_id": organization_id,
                "raw_query": parsed.raw_query,
                "platform": platform,
                "parse_method": parsed.parse_method,
                "confidence": parsed.confidence,
                "ambiguity": parsed.ambiguity,
                "intent": parsed.intent,
                "facilities_count": len(parsed.facilities),
                "accounts_matched": len(parsed.account_ids),
                "needs_clarification": parsed.needs_clarification(),
                "response_time_ms": response_time_ms,
                "correction_received": False,
                "created_at": datetime.now(timezone.utc),
            }

            from app.workers.parser_accuracy_tasks import queue_parse_log_for_insert
            queue_parse_log_for_insert(record)

            logger.debug(
                f"Parser accuracy logged | parse_log_id={parsed.parse_log_id} | "
                f"method={parsed.parse_method} | confidence={parsed.confidence:.2f} | "
                f"needs_clarification={record['needs_clarification']} | "
                f"platform={platform} | {response_time_ms}ms"
            )

        except Exception as e:
            # Never fail the request due to logging errors
            logger.error(f"Failed to log parser accuracy event: {e}")

    @staticmethod
    def mark_correction(parse_log_id: str) -> None:
        """
        Mark a previous parse as having received a user correction.

        Call this when the user sends a clarification_response that references
        a specific parse_log_id, indicating the original parse was wrong/ambiguous.

        Args:
            parse_log_id: The UUID from the original ParsedQuery.parse_log_id
        """
        try:
            from app.workers.parser_accuracy_tasks import queue_correction_update
            queue_correction_update(parse_log_id)
            logger.debug(f"Parser correction queued | parse_log_id={parse_log_id}")
        except Exception as e:
            logger.error(f"Failed to queue parser correction update: {e}")
