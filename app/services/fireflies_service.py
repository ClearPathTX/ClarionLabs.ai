"""
Fireflies.ai API Service
Integrates with Fireflies.ai GraphQL API to fetch meeting transcripts and action items
"""
import os
import logging
from typing import List, Dict, Optional, Any
from datetime import datetime
import httpx

from app.services.fireflies_exceptions import (
    FirefliesAPIKeyError,
    FirefliesRateLimitError,
    FirefliesTimeoutError,
    FirefliesTranscriptNotFoundError,
    FirefliesNoActionItemsError,
    FirefliesNetworkError,
    FirefliesError
)

logger = logging.getLogger(__name__)


class FirefliesService:
    """Service to interact with Fireflies.ai GraphQL API"""

    def __init__(self):
        self.api_key = os.getenv("FIREFLIES_API_KEY")
        self.base_url = "https://api.fireflies.ai/graphql"
        self.headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }

    def _check_api_key(self):
        """Verify API key is configured"""
        if not self.api_key:
            raise FirefliesAPIKeyError()

    async def get_transcripts(
        self,
        limit: int = 10,
        skip: int = 0,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Fetch meeting transcripts from Fireflies.ai

        Args:
            limit: Number of transcripts to fetch
            skip: Number of transcripts to skip (for pagination)
            start_date: Filter by start date (ISO format)
            end_date: Filter by end date (ISO format)

        Returns:
            Dictionary containing transcripts and metadata
        """
        query = """
        query Transcripts($limit: Int, $skip: Int) {
          transcripts(limit: $limit, skip: $skip) {
            id
            title
            date
            duration
            organizer_email
            participants
            transcript_url
            video_url
            audio_url
            summary {
              keywords
              action_items
              outline
              shorthand_bullet
              overview
              bullet_gist
            }
            sentences {
              text
              speaker_name
              start_time
              end_time
            }
          }
        }
        """

        variables = {
            "limit": limit,
            "skip": skip
        }

        self._check_api_key()

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    self.base_url,
                    json={"query": query, "variables": variables},
                    headers=self.headers
                )

                # Handle HTTP status codes with specific errors
                if response.status_code == 401:
                    raise FirefliesAPIKeyError()
                elif response.status_code == 429:
                    retry_after = int(response.headers.get('Retry-After', 60))
                    raise FirefliesRateLimitError(retry_after)

                response.raise_for_status()
                data = response.json()

                if "errors" in data:
                    error_msg = data['errors'][0].get('message', 'Unknown GraphQL error') if data['errors'] else 'Unknown error'
                    logger.error(f"Fireflies API errors: {error_msg}")
                    raise FirefliesError(
                        f"GraphQL error: {error_msg}",
                        f"Unable to fetch meetings from Fireflies: {error_msg}"
                    )

                return data.get("data", {})

        except FirefliesError:
            # Re-raise our custom errors
            raise
        except httpx.TimeoutException as e:
            logger.error(f"Timeout fetching Fireflies transcripts: {e}")
            raise FirefliesTimeoutError(30)
        except httpx.NetworkError as e:
            logger.error(f"Network error fetching Fireflies transcripts: {e}")
            raise FirefliesNetworkError(str(e))
        except httpx.HTTPError as e:
            logger.error(f"HTTP error fetching Fireflies transcripts: {e}")
            raise FirefliesError(
                f"HTTP error: {str(e)}",
                "Failed to connect to Fireflies. Please try again later."
            )
        except Exception as e:
            logger.error(f"Unexpected error fetching Fireflies transcripts: {e}")
            raise FirefliesError(
                f"Unexpected error: {str(e)}",
                "An unexpected error occurred. Please contact support if this persists."
            )

    async def get_transcript_by_id(self, transcript_id: str) -> Optional[Dict[str, Any]]:
        """
        Fetch a specific transcript by ID

        Args:
            transcript_id: The Fireflies transcript ID

        Returns:
            Transcript data or None if not found
        """
        query = """
        query Transcript($transcriptId: String!) {
          transcript(id: $transcriptId) {
            id
            title
            date
            duration
            organizer_email
            participants
            transcript_url
            video_url
            audio_url
            summary {
              keywords
              action_items
              outline
              shorthand_bullet
              overview
              bullet_gist
            }
            sentences {
              text
              speaker_name
              start_time
              end_time
            }
          }
        }
        """

        variables = {"transcriptId": transcript_id}

        self._check_api_key()

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    self.base_url,
                    json={"query": query, "variables": variables},
                    headers=self.headers
                )

                if response.status_code == 401:
                    raise FirefliesAPIKeyError()
                elif response.status_code == 429:
                    retry_after = int(response.headers.get('Retry-After', 60))
                    raise FirefliesRateLimitError(retry_after)

                response.raise_for_status()
                data = response.json()

                if "errors" in data:
                    error_msg = data['errors'][0].get('message', 'Not found') if data['errors'] else 'Not found'
                    logger.error(f"Fireflies API error for transcript {transcript_id}: {error_msg}")
                    raise FirefliesTranscriptNotFoundError(transcript_id)

                transcript = data.get("data", {}).get("transcript")
                if not transcript:
                    raise FirefliesTranscriptNotFoundError(transcript_id)

                return transcript

        except FirefliesError:
            raise
        except httpx.TimeoutException:
            raise FirefliesTimeoutError(30)
        except httpx.NetworkError as e:
            raise FirefliesNetworkError(str(e))
        except httpx.HTTPError as e:
            logger.error(f"HTTP error fetching Fireflies transcript {transcript_id}: {e}")
            raise FirefliesError(
                f"HTTP error: {str(e)}",
                "Failed to connect to Fireflies. Please try again later."
            )
        except Exception as e:
            logger.error(f"Error fetching Fireflies transcript {transcript_id}: {e}")
            raise FirefliesError(
                f"Unexpected error: {str(e)}",
                "An unexpected error occurred. Please contact support if this persists."
            )

    async def extract_action_items(self, transcript_id: str, raise_if_empty: bool = False) -> List[Dict[str, Any]]:
        """
        Extract action items from a transcript

        Args:
            transcript_id: The Fireflies transcript ID
            raise_if_empty: If True, raise exception when no action items found

        Returns:
            List of action items with text and metadata

        Raises:
            FirefliesNoActionItemsError: If no action items and raise_if_empty=True
        """
        transcript = await self.get_transcript_by_id(transcript_id)

        action_items = []
        summary = transcript.get("summary", {})

        # Get action items from summary
        if summary and summary.get("action_items"):
            action_items_text = summary["action_items"]

            # Action items are in string format like:
            # **Person Name**
            # Action item text (timestamp)
            # Action item text (timestamp)

            if isinstance(action_items_text, str):
                current_assignee = None
                lines = action_items_text.split('\n')

                for line in lines:
                    line = line.strip()

                    # Skip empty lines and standalone asterisks
                    if not line or line == '*':
                        continue

                    # Check if this is a person name header (starts with **)
                    if line.startswith('**') and line.endswith('**'):
                        # Extract person name
                        current_assignee = line.replace('**', '').strip()
                        continue

                    # This is an action item
                    # Format: "Task description (timestamp)"
                    # Remove timestamp in parentheses at the end
                    task_text = line
                    if '(' in task_text and task_text.endswith(')'):
                        # Remove timestamp
                        task_text = task_text[:task_text.rfind('(')].strip()

                    # Only add non-empty action items
                    if task_text and len(task_text) > 3:
                        action_items.append({
                            "text": task_text,
                            "assignee_name": current_assignee,
                            "transcript_id": transcript_id,
                            "transcript_title": transcript.get("title", "Unknown Meeting"),
                            "meeting_date": transcript.get("date"),
                            "source": "fireflies"
                        })
            elif isinstance(action_items_text, list):
                # If it's already a list, use it directly
                for item in action_items_text:
                    if item and len(item) > 3:
                        action_items.append({
                            "text": item,
                            "transcript_id": transcript_id,
                            "transcript_title": transcript.get("title", "Unknown Meeting"),
                            "meeting_date": transcript.get("date"),
                            "source": "fireflies"
                        })

        # Check if we should raise error for empty results
        if not action_items and raise_if_empty:
            raise FirefliesNoActionItemsError(transcript_id)

        return action_items

    async def create_tasks_from_transcript(
        self,
        transcript_id: str,
        user_id: int,
        db_session,
        task_assignments: Optional[Dict[int, int]] = None,
        organization_id: str = None
    ) -> List[int]:
        """
        Create tasks from action items in a transcript

        Args:
            transcript_id: The Fireflies transcript ID
            user_id: User ID creating the tasks (task creator)
            db_session: SQLAlchemy database session
            task_assignments: Optional dict mapping task index to assignee user_id

        Returns:
            List of created task IDs
        """
        from app.models.sqlalchemy_models import Task

        # Get full transcript with metadata for rich context
        transcript = await self.get_transcript_by_id(transcript_id)
        if not transcript:
            raise FirefliesTranscriptNotFoundError(transcript_id)

        action_items = await self.extract_action_items(transcript_id)
        created_task_ids = []

        # Build rich context for task description
        meeting_title = transcript.get("title", "Unknown Meeting")
        meeting_date = transcript.get("date")
        participants = transcript.get("participants", [])
        transcript_url = transcript.get("transcript_url")
        video_url = transcript.get("video_url")
        audio_url = transcript.get("audio_url")
        duration = transcript.get("duration", 0)
        keywords = transcript.get("summary", {}).get("keywords", []) if transcript.get("summary") else []

        # Format rich description
        context_parts = [f"**Meeting:** {meeting_title}"]

        if meeting_date:
            try:
                # Handle both ISO format and Unix timestamp (milliseconds)
                if isinstance(meeting_date, (int, float)) or (isinstance(meeting_date, str) and meeting_date.isdigit()):
                    # Unix timestamp in milliseconds - convert to seconds
                    timestamp_seconds = float(meeting_date) / 1000 if float(meeting_date) > 10000000000 else float(meeting_date)
                    date_obj = datetime.fromtimestamp(timestamp_seconds)
                else:
                    # ISO format string
                    date_obj = datetime.fromisoformat(meeting_date.replace('Z', '+00:00'))
                context_parts.append(f"**Date:** {date_obj.strftime('%B %d, %Y at %I:%M %p')}")
            except Exception as e:
                logger.warning(f"Failed to parse meeting date {meeting_date}: {e}")
                context_parts.append(f"**Date:** {meeting_date}")

        if duration > 0:
            minutes = duration // 60
            context_parts.append(f"**Duration:** {minutes} minutes")

        if participants:
            # Remove duplicates while preserving order
            unique_participants = list(dict.fromkeys(participants))
            participants_text = ", ".join(unique_participants[:5])
            if len(unique_participants) > 5:
                participants_text += f" +{len(unique_participants) - 5} more"
            context_parts.append(f"**Participants:** {participants_text}")

        if keywords:
            context_parts.append(f"**Keywords:** {', '.join(keywords[:5])}")

        links = []
        if transcript_url:
            links.append(f"[View Transcript]({transcript_url})")
        if video_url:
            links.append(f"[Watch Recording]({video_url})")
        if audio_url:
            links.append(f"[Listen to Audio]({audio_url})")

        if links:
            context_parts.append(f"**Links:** {' | '.join(links)}")

        full_description = "\n".join(context_parts)

        for idx, item in enumerate(action_items):
            # Determine assignee - use task_assignments if provided
            assignee_id = None
            confidence_score = None

            if task_assignments and idx in task_assignments:
                assignment = task_assignments[idx]
                # Handle both old format (int) and new format (dict)
                if isinstance(assignment, dict):
                    assignee_id = assignment.get('user_id')
                    confidence_score = assignment.get('score')
                else:
                    assignee_id = assignment

            # Create task in inbox bucket with rich meeting context
            task = Task(
                user_id=user_id,  # Creator of the task
                organization_id=organization_id,
                assignee_id=assignee_id,  # Person assigned to complete it
                task_text=item["text"],
                description=full_description,  # Rich meeting context
                status="inbox",
                bucket="inbox",
                source="fireflies",
                source_id=transcript_id,
                source_context=meeting_title,
                confidence_score=confidence_score,  # Store matching confidence
                created_at=datetime.utcnow()
            )

            db_session.add(task)
            db_session.flush()
            created_task_ids.append(task.id)

        db_session.commit()
        logger.info(f"Created {len(created_task_ids)} tasks from Fireflies transcript {transcript_id}")

        return created_task_ids

    async def match_assignees_from_names(
        self,
        action_items: List[Dict[str, Any]],
        db_session
    ) -> Dict[int, Dict[str, Any]]:
        """
        Intelligently match action items to users using smart fuzzy matching

        Args:
            action_items: List of action items
            db_session: SQLAlchemy database session

        Returns:
            Dictionary mapping action item index to {
                'user_id': int,
                'score': int (0-100),
                'matched_text': str,
                'confidence_reason': str
            }
        """
        from app.models.sqlalchemy_models import User
        from app.services.name_matcher import NameMatcher

        # Get all active users
        users_query = db_session.query(User).filter(User.is_active == True).all()

        # Convert to dict format for NameMatcher
        users = [
            {
                'id': user.id,
                'full_name': user.full_name or '',
                'email': user.email
            }
            for user in users_query
        ]

        assignments = {}

        for idx, item in enumerate(action_items):
            match_result = NameMatcher.find_best_match(users, item)

            if match_result:
                assignments[idx] = match_result

        return assignments

    async def get_recent_meetings(self, days: int = 7) -> List[Dict[str, Any]]:
        """
        Get recent meetings from the last N days

        Args:
            days: Number of days to look back

        Returns:
            List of meeting summaries
        """
        transcripts_data = await self.get_transcripts(limit=50)
        transcripts = transcripts_data.get("transcripts", [])

        recent = []
        for t in transcripts:
            meeting_date = t.get("date")
            if meeting_date:
                # Filter by date if needed
                recent.append({
                    "id": t.get("id"),
                    "title": t.get("title"),
                    "date": meeting_date,
                    "duration": t.get("duration"),
                    "participants": t.get("participants", []),
                    "action_items_count": len(t.get("summary", {}).get("action_items", [])) if t.get("summary") else 0
                })

        return recent


# Singleton instance
fireflies_service = FirefliesService()
