"""
LLM API Routes

FastAPI endpoints for AI-powered marketing insights using Claude.
"""

import json

from fastapi import APIRouter, Depends, HTTPException, status, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import text
from loguru import logger
from typing import AsyncGenerator, Optional
from datetime import datetime, timezone

from app.db.session import get_db, get_app_db
from app.core.security import verify_api_key, get_current_active_user
from app.services.rate_limit_service import rate_limit, RateLimitConfig
from app.models.sqlalchemy_models import User, Conversation, Message
from app.llm.schemas import (
    InsightRequest,
    InsightResponse,
    HealthCheckResponse,
    GoogleSmartInsightRequest,
    GoogleSmartInsightResponse
)
from app.llm.insights_generator import InsightsGenerator
from app.llm.llm_service import ClaudeService
from app.services.circuit_breaker import CircuitBreakerOpen
import anthropic

# Maximum tokens reserved for conversation history in each Claude API call.
# Mirrors the budget documented in data_budget.py (system ~10K, history ~20K,
# data ~50K, response ~20K). Stays well under the 200K context window.
HISTORY_TOKEN_BUDGET = 20_000


def _trim_history_by_tokens(
    messages: list, budget: int = HISTORY_TOKEN_BUDGET
) -> list:
    """
    Return the most-recent messages that fit within *budget* tokens.

    Walks newest→oldest, accumulates estimated tokens (len // 4), stops
    when the budget is exhausted, then returns the surviving messages in
    chronological order.
    """
    kept = []
    used = 0
    for msg in reversed(messages):
        cost = len(msg.get("content") or "") // 4
        if used + cost > budget:
            break
        kept.append(msg)
        used += cost
    kept.reverse()
    logger.debug(
        f"[chat history] kept {len(kept)}/{len(messages)} messages "
        f"(~{used:,} / {budget:,} tokens)"
    )
    return kept
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.services.llm_quota_service import check_llm_quota, LLMQuotaService

router = APIRouter(prefix="/llm", tags=["LLM Insights"])


class ChatRequest(BaseModel):
    message: str
    conversation_id: Optional[int] = None


def _bypass_rls_for_internal_user(db: Session, current_user: User):
    """
    Bypass RLS for internal/platform users so they can see all Google Ads data
    across organizations. SaaS users keep RLS active for tenant isolation.
    """
    if current_user.user_type == "internal":
        try:
            db.execute(text("RESET ROLE"))
        except Exception:
            # SQLite (used in tests) does not support RESET ROLE — silently skip
            pass


@router.get("/health", response_model=HealthCheckResponse)
async def health_check():
    """
    Check the health status of the LLM service.

    Returns connection status, model information, and — on failure — a
    machine-readable error_category so monitoring can distinguish a transient
    slowdown (timeout/rate_limited → degraded) from a real outage
    (auth_error/connection_error → unhealthy).
    """
    try:
        claude_service = ClaudeService()
        result = await claude_service.validate_connection()

        return HealthCheckResponse(
            status=result["status"],
            claude_api_connected=result["status"] == "healthy",
            model=claude_service.model,
            error_category=result["error_category"],
        )
    except Exception as e:
        logger.error(f"Health check failed during service init: {str(e)}")
        return HealthCheckResponse(
            status="unhealthy",
            claude_api_connected=False,
            model="unknown",
            error_category="unknown",
        )


@router.post("/insights", response_model=InsightResponse)
async def generate_insight(
    request: InsightRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.LLM_QUERY)),
    _quota: None = Depends(check_llm_quota)
):
    """
    Generate AI-powered insights based on user query and marketing data.

    This endpoint:
    1. Accepts a natural language question
    2. Fetches relevant campaign/keyword data
    3. Sends data to Claude for analysis
    4. Returns actionable insights

    Example questions:
    - "How did my campaigns perform last week?"
    - "Which keywords have the best conversion rates?"
    - "What campaigns should I optimize?"
    - "Show me trends in my ad spend"
    """
    try:
        logger.info(f"Generating insight for message: {request.message[:50]}...")

        # Block media_generator users from Google Ads analysis
        if current_user.role == "media_generator":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your account can only access Meta Ads data. Google Ads analysis is not available for your account type."
            )

        # Internal users (ClearPath employees) bypass RLS to see all clients' Google Ads data.
        _bypass_rls_for_internal_user(db, current_user)

        # Initialize insights generator
        insights_gen = InsightsGenerator(db, organization_id=ctx.org_id)

        # Convert conversation history if provided
        conversation_history = None
        if request.conversation_history:
            conversation_history = [
                {"role": msg.role, "content": msg.content}
                for msg in request.conversation_history
            ]

        # Use SMART insight generation that automatically parses queries
        # This handles natural language like "Give me Wellnesshaven metrics for oct 17-24"
        result = await insights_gen.generate_smart_insight(
            user_message=request.message,
            conversation_history=conversation_history,
            user_id=current_user.id,
            organization_id=ctx.org_id,
            last_data_summary=getattr(request, 'last_data_summary', None),
        )

        return InsightResponse(**result)

    except CircuitBreakerOpen:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI service temporarily unavailable. Please try again in a moment."
        )
    except anthropic.APITimeoutError:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="AI service timed out. Please try again."
        )
    except ValueError as e:
        logger.error(f"Validation error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Error generating insight: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate insight. Please try again."
        )


@router.post("/insights/smart", response_model=GoogleSmartInsightResponse)
async def generate_smart_google_insights(
    request: GoogleSmartInsightRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.LLM_QUERY)),
    _quota: None = Depends(check_llm_quota)
):
    """
    Generate AI-powered Google Ads insights with smart query parsing and clarification.

    This enhanced endpoint provides:
    - 95-97% query parsing accuracy using Claude (vs ~85% with regex)
    - Automatic clarification when queries are ambiguous
    - Follow-up query support ("what about last month?", "how about Flagler?")
    - Typo and slang tolerance
    - NO regex fallback: Returns clarification request on timeout/error instead of guessing

    Response Types:
    1. Normal response: `needs_clarification=false`, `response` contains insight
    2. Clarification needed: `needs_clarification=true`, `clarification` contains question

    Clarification Flow:
    1. User sends ambiguous query -> Response with clarification question
    2. User selects option -> Send again with `clarification_response`
    3. System returns full insight

    Example questions:
    - "How is Forward Recovery doing?"
    - "Show me Flagler performance last week"
    - "What keywords should I add?"
    - "Compare Forward Recovery vs Golden Road"
    """
    try:
        logger.info(f"Smart Google insight request from user {current_user.id}: {request.message[:100]}")

        # Block media_generator users from Google Ads analysis
        if current_user.role == "media_generator":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your account can only access Meta Ads data. Google Ads analysis is not available for your account type."
            )

        # Internal users (ClearPath employees) bypass RLS to see all clients' Google Ads data.
        _bypass_rls_for_internal_user(db, current_user)

        generator = InsightsGenerator(db, organization_id=ctx.org_id)

        result = await generator.generate_google_insight_smart(
            user_message=request.message,
            customer_ids=request.customer_ids,
            campaign_ids=request.campaign_ids,
            days=request.days,
            include_keywords=request.include_keywords,
            include_search_terms=request.include_search_terms,
            include_calls=request.include_calls,
            conversation_history=request.conversation_history,
            clarification_response=request.clarification_response,
            user_id=current_user.id,
            organization_id=ctx.org_id,
            user_tz=getattr(current_user, "timezone", "America/New_York"),
        )

        logger.info(f"Smart Google insight generated for user {current_user.id}, needs_clarification={result.get('needs_clarification', False)}")

        return result

    except CircuitBreakerOpen:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI service temporarily unavailable. Please try again in a moment."
        )
    except anthropic.APITimeoutError:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="AI service timed out. Please try again."
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error generating smart Google insight: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate insight. Please try again."
        )


@router.post("/insights/smart/stream")
async def stream_smart_google_insights(
    request: GoogleSmartInsightRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.LLM_QUERY)),
    _quota: None = Depends(check_llm_quota)
):
    """
    Streaming version of /insights/smart.

    The parse + data-fetch phase is identical (non-streaming). Once data is
    ready, Claude's response is streamed back as SSE-compatible JSON lines:

      {"type": "data_summary", "data": {...}}   — first event (metadata)
      {"type": "content",      "text": "..."}   — Claude text chunks
      {"type": "done"}                          — stream complete
      {"type": "early_return", "data": {...}}   — clarification / error / stale
    """
    if current_user.role == "media_generator":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account can only access Meta Ads data. Google Ads analysis is not available for your account type."
        )
    _bypass_rls_for_internal_user(db, current_user)

    # Extract plain values from ORM objects NOW, before the async generator closure.
    # current_user / ctx may become detached instances once the generator runs.
    _user_id = current_user.id
    _org_id = ctx.org_id
    _user_tz = getattr(current_user, "timezone", "America/New_York") or "America/New_York"

    generator = InsightsGenerator(db, organization_id=_org_id)

    async def event_stream():
        try:
            async for line in generator.stream_google_insight_smart(
                user_message=request.message,
                customer_ids=request.customer_ids,
                campaign_ids=request.campaign_ids,
                days=request.days,
                include_keywords=request.include_keywords,
                include_search_terms=request.include_search_terms,
                include_calls=request.include_calls,
                conversation_history=request.conversation_history,
                clarification_response=request.clarification_response,
                user_id=_user_id,
                organization_id=_org_id,
                user_tz=_user_tz,
            ):
                yield f"data: {line}\n\n"
        except Exception as e:
            import json as _json
            logger.error(f"Error in smart stream: {e}")
            yield f"data: {_json.dumps({'type': 'error', 'message': 'Stream failed. Please try again.'})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.post("/chat")
async def chat_with_assistant(
    request: ChatRequest,
    marketing_db: Session = Depends(get_db),
    app_db: Session = Depends(get_app_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.LLM_QUERY)),
    _quota: None = Depends(check_llm_quota)
):
    """
    User-authenticated chat endpoint with automatic conversation saving.

    This endpoint:
    1. Authenticates the user via JWT token
    2. Creates a new conversation or loads existing one
    3. Generates AI insights based on the message
    4. Automatically saves messages to the database
    5. Returns the response with conversation metadata

    - **message**: User's question or request
    - **conversation_id**: Optional ID of existing conversation to continue

    Note: Uses marketing_db for data queries, app_db for conversation storage.
    """
    message = request.message
    conversation_id = request.conversation_id
    try:
        logger.info(f"Chat request from user {current_user.id}: {message[:50]}...")

        # Load or create conversation (from app_db - clearpath_app_db)
        if conversation_id:
            # Load existing conversation
            conv_q = app_db.query(Conversation).filter(
                Conversation.id == conversation_id,
                Conversation.user_id == current_user.id
            )
            conv_q = apply_org_filter(conv_q, Conversation, ctx.org_id)
            conversation = conv_q.first()

            if not conversation:
                raise HTTPException(
                    status_code=404,
                    detail="Conversation not found or access denied"
                )

            # Load recent messages and trim to token budget.
            # Load more than we need so the trimmer has room to find the right
            # cutoff; 200 messages is a practical ceiling for any conversation.
            messages = app_db.query(Message).filter(
                Message.conversation_id == conversation_id
            ).order_by(Message.created_at.desc()).limit(200).all()
            messages.reverse()

            conversation_history = _trim_history_by_tokens([
                {"role": msg.role, "content": msg.content}
                for msg in messages
            ])

            # Extract context_memory from last assistant message for multi-turn memory
            last_context_memory = None
            for msg in reversed(messages):
                if msg.role == "assistant" and msg.data_summary:
                    ds = msg.data_summary if isinstance(msg.data_summary, dict) else {}
                    last_context_memory = ds.get("context_memory")
                    break
        else:
            # New conversation — no DB writes until Claude succeeds.
            conversation_history = None
            last_context_memory = None

        # Call Claude BEFORE any DB writes.  If Claude fails (timeout, API
        # error, etc.) nothing has been flushed or committed, so there is
        # nothing to roll back and no partial records are left behind.
        insights_gen = InsightsGenerator(marketing_db, organization_id=ctx.org_id)
        result = await insights_gen.generate_smart_insight(
            user_message=message,
            conversation_history=conversation_history,
            user_id=current_user.id,
            last_data_summary=last_context_memory if conversation_id else None,
        )

        # Claude succeeded — write conversation, user message, and assistant
        # message in one atomic commit so they either all land or none do.
        if not conversation_id:
            title = message[:60] + "..." if len(message) > 60 else message
            conversation = Conversation(
                title=title,
                user_id=current_user.id,
                organization_id=ctx.org_id,
                tags=[]
            )
            app_db.add(conversation)
            app_db.flush()  # Safe: Claude already succeeded, just need the ID

        user_message = Message(
            conversation_id=conversation.id,
            organization_id=ctx.org_id,
            role="user",
            content=message,
            error=False
        )
        assistant_message = Message(
            conversation_id=conversation.id,
            organization_id=ctx.org_id,
            role="assistant",
            content=result["response"],
            data_summary=result.get("data_summary"),
            error=False
        )
        app_db.add(user_message)
        app_db.add(assistant_message)
        conversation.updated_at = datetime.now(timezone.utc)
        app_db.commit()
        app_db.refresh(conversation)
        app_db.refresh(user_message)
        app_db.refresh(assistant_message)

        logger.info(f"Chat response saved to conversation {conversation.id}")

        return {
            "conversation_id": conversation.id,
            "conversation_title": conversation.title,
            "user_message_id": user_message.id,
            "assistant_message_id": assistant_message.id,
            "response": result["response"],
            "data_summary": result.get("data_summary"),
            "created_at": assistant_message.created_at
        }

    except CircuitBreakerOpen:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI service temporarily unavailable. Please try again in a moment."
        )
    except anthropic.APITimeoutError:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="AI service timed out. Please try again."
        )
    except HTTPException:
        raise
    except Exception as e:
        app_db.rollback()
        logger.error(f"Error in chat endpoint: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to process chat message"
        )


@router.post("/chat/stream")
async def stream_chat_with_assistant(
    request: ChatRequest,
    marketing_db: Session = Depends(get_db),
    app_db: Session = Depends(get_app_db),
    current_user: User = Depends(get_current_active_user),
    ctx: TenantContext = Depends(get_tenant_context),
    _rate_limit: None = Depends(rate_limit(*RateLimitConfig.LLM_QUERY)),
    _quota: None = Depends(check_llm_quota)
):
    """
    User-authenticated streaming chat endpoint with automatic conversation saving.

    Similar to /chat but streams the response in real-time.
    Uses the full smart query pipeline (same as /chat) for accurate data fetching
    and query parsing. Messages are saved to the database after streaming completes.

    Note: Uses marketing_db for data queries, app_db for conversation storage.
    """
    message = request.message
    conversation_id = request.conversation_id

    async def generate_and_save_stream() -> AsyncGenerator[str, None]:
        conversation = None
        user_message_committed = False
        try:
            logger.info(f"Streaming chat from user {current_user.id}: {message[:50]}...")

            # Load or create conversation (from app_db - clearpath_app_db)
            if conversation_id:
                conv_q = app_db.query(Conversation).filter(
                    Conversation.id == conversation_id,
                    Conversation.user_id == current_user.id
                )
                conv_q = apply_org_filter(conv_q, Conversation, ctx.org_id)
                conversation = conv_q.first()

                if not conversation:
                    yield "Error: Conversation not found or access denied"
                    return

                db_messages = app_db.query(Message).filter(
                    Message.conversation_id == conversation_id
                ).order_by(Message.created_at.desc()).limit(200).all()
                db_messages.reverse()

                conversation_history = _trim_history_by_tokens([
                    {"role": msg.role, "content": msg.content}
                    for msg in db_messages
                ])

                # Extract context_memory from last assistant message for multi-turn memory
                last_context_memory = None
                for msg in reversed(db_messages):
                    if msg.role == "assistant" and msg.data_summary:
                        ds = msg.data_summary if isinstance(msg.data_summary, dict) else {}
                        last_context_memory = ds.get("context_memory")
                        break
            else:
                title = message[:60] + "..." if len(message) > 60 else message
                conversation = Conversation(
                    title=title,
                    user_id=current_user.id,
                    organization_id=ctx.org_id,
                    tags=[]
                )
                app_db.add(conversation)
                app_db.flush()
                conversation_history = None
                last_context_memory = None

            # Save user message and commit before streaming starts so the
            # conversation record exists for the client immediately.
            user_message = Message(
                conversation_id=conversation.id,
                organization_id=ctx.org_id,
                role="user",
                content=message,
                error=False
            )
            app_db.add(user_message)
            app_db.commit()
            user_message_committed = True  # flag: early commit done

            # Stream real Claude response via stream_smart_insight — same smart
            # pipeline as /chat but with true token-by-token streaming.
            insights_gen = InsightsGenerator(marketing_db, organization_id=ctx.org_id)
            accumulated_text = ""
            data_summary = None

            async for line in insights_gen.stream_smart_insight(
                user_message=message,
                conversation_history=conversation_history,
                user_id=current_user.id,
                last_data_summary=last_context_memory if conversation_id else None,
            ):
                try:
                    event = json.loads(line)
                except (json.JSONDecodeError, TypeError):
                    continue

                event_type = event.get("type")
                if event_type == "content":
                    text = event.get("text", "")
                    accumulated_text += text
                    yield text
                elif event_type == "data_summary":
                    data_summary = event.get("data")
                elif event_type == "early_return":
                    # Clarification, error, or conversational — yield as full response
                    early = event.get("data", {})
                    accumulated_text = early.get("response", "")
                    data_summary = early.get("data_summary")
                    if accumulated_text:
                        yield accumulated_text
                elif event_type == "error":
                    error_text = event.get("message", "An error occurred.")
                    accumulated_text += error_text
                    yield error_text
                # "done" type — streaming complete, nothing to yield

            # Save assistant response after streaming completes
            assistant_message = Message(
                conversation_id=conversation.id,
                organization_id=ctx.org_id,
                role="assistant",
                content=accumulated_text,
                data_summary=data_summary,
                error=False
            )
            app_db.add(assistant_message)

            conversation.updated_at = datetime.now(timezone.utc)
            app_db.commit()

            logger.info(f"Streaming chat saved to conversation {conversation.id}")

        except Exception as e:
            logger.error(f"Error in streaming chat: {str(e)}")
            yield "\n\nAn error occurred. Please try again."
            # If the user message was already committed we cannot roll it back.
            # Save an error assistant message so the conversation is not left
            # orphaned with no reply.
            try:
                if user_message_committed and conversation is not None:
                    error_msg = Message(
                        conversation_id=conversation.id,
                        organization_id=ctx.org_id,
                        role="assistant",
                        content="An error occurred while generating a response. Please try again.",
                        error=True
                    )
                    app_db.add(error_msg)
                    conversation.updated_at = datetime.now(timezone.utc)
                    app_db.commit()
                else:
                    app_db.rollback()
            except Exception as save_err:
                logger.error(f"Failed to save error message to conversation: {save_err}")
                app_db.rollback()

    return StreamingResponse(
        generate_and_save_stream(),
        media_type="text/plain"
    )


@router.get("/quota")
async def get_quota_status(
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Return current LLM quota usage and limits for the authenticated user.

    Shows daily query count and monthly token usage against tier limits.
    """
    tier = ctx.organization.subscription_tier or "free"
    return LLMQuotaService.get_status(user_id=ctx.user.id, tier=tier)
