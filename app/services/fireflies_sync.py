"""
Fireflies Background Sync Service
Automatically syncs new transcripts and creates tasks
"""
import logging
from typing import Set
from datetime import datetime, timedelta
from sqlalchemy.orm import Session

from app.services.fireflies_service import fireflies_service
from app.models.sqlalchemy_models import Task, User
from app.core.pii_encryption import compute_pii_hash

logger = logging.getLogger(__name__)


class FirefliesSyncService:
    """Background service to sync Fireflies transcripts"""

    def __init__(self):
        self.synced_transcript_ids: Set[str] = set()

    async def sync_new_transcripts(self, db: Session, default_creator_id: int = 1) -> dict:
        """
        Sync new transcripts from Fireflies and create tasks

        Args:
            db: Database session
            default_creator_id: User ID to use as task creator (e.g., admin/system user)

        Returns:
            Dict with sync statistics
        """
        try:
            # Get recent transcripts (last 7 days)
            result = await fireflies_service.get_transcripts(limit=50)

            if "error" in result:
                logger.error(f"Error fetching transcripts: {result['error']}")
                return {"success": False, "error": result["error"]}

            transcripts = result.get("transcripts", [])
            new_tasks_count = 0
            skipped_count = 0

            for transcript in transcripts:
                transcript_id = transcript.get("id")

                # Skip if already synced
                if transcript_id in self.synced_transcript_ids:
                    skipped_count += 1
                    continue

                # Check if transcript already exists in database
                existing_task = db.query(Task).filter(
                    Task.source == "fireflies",
                    Task.source_id == transcript_id
                ).first()

                if existing_task:
                    self.synced_transcript_ids.add(transcript_id)
                    skipped_count += 1
                    continue

                # Get action items
                action_items = await fireflies_service.extract_action_items(transcript_id)

                if not action_items:
                    self.synced_transcript_ids.add(transcript_id)
                    skipped_count += 1
                    continue

                # Get suggested assignments
                assignments = await fireflies_service.match_assignees_from_names(
                    action_items=action_items,
                    db_session=db
                )

                # Create tasks
                task_ids = await fireflies_service.create_tasks_from_transcript(
                    transcript_id=transcript_id,
                    user_id=default_creator_id,
                    db_session=db,
                    task_assignments=assignments
                )

                new_tasks_count += len(task_ids)
                self.synced_transcript_ids.add(transcript_id)

                logger.info(f"Synced transcript {transcript_id}: created {len(task_ids)} tasks")

            return {
                "success": True,
                "new_tasks": new_tasks_count,
                "skipped": skipped_count,
                "total_transcripts": len(transcripts)
            }

        except Exception as e:
            logger.error(f"Error syncing Fireflies transcripts: {e}")
            return {"success": False, "error": str(e)}

    async def sync_for_user(self, db: Session, user_email: str, organization_id: str = None) -> dict:
        """
        Sync transcripts and only create tasks where the user is mentioned

        Args:
            db: Database session
            user_email: Email of the user to sync for

        Returns:
            Dict with sync statistics
        """
        from app.services.fireflies_exceptions import FirefliesError, FirefliesNoActionItemsError

        try:
            # Get user
            email_hash = compute_pii_hash(user_email, "email")
            user = db.query(User).filter(User.email_hash == email_hash).first()
            if not user:
                return {"success": False, "error": f"User {user_email} not found"}

            # Get recent transcripts (will raise FirefliesError on API issues)
            result = await fireflies_service.get_transcripts(limit=50)

            transcripts = result.get("transcripts", [])
            new_tasks_count = 0

            for transcript in transcripts:
                transcript_id = transcript.get("id")

                # Check if user already has tasks from this transcript
                existing_task = db.query(Task).filter(
                    Task.source == "fireflies",
                    Task.source_id == transcript_id,
                    Task.assignee_id == user.id
                ).first()

                if existing_task:
                    continue

                # Get action items
                action_items = await fireflies_service.extract_action_items(transcript_id)

                if not action_items:
                    continue

                # Use smart name matching to find all assignments
                from app.services.name_matcher import NameMatcher

                user_assignments = {}
                for idx, item in enumerate(action_items):
                    match_result = NameMatcher.match_score(
                        user_full_name=user.full_name or '',
                        user_email=user.email,
                        action_item_text=item["text"],
                        assignee_name=item.get("assignee_name")
                    )

                    # Only assign if confidence score meets threshold (60+)
                    if match_result['score'] >= 60:
                        user_assignments[idx] = {
                            'user_id': user.id,
                            'score': match_result['score'],
                            'matched_text': match_result['matched_text'],
                            'confidence_reason': match_result['confidence_reason']
                        }

                # Create tasks only if user is mentioned
                if user_assignments:
                    task_ids = await fireflies_service.create_tasks_from_transcript(
                        transcript_id=transcript_id,
                        user_id=user.id,  # User is the creator
                        db_session=db,
                        task_assignments=user_assignments,
                        organization_id=organization_id
                    )
                    new_tasks_count += len(task_ids)
                    logger.info(f"Created {len(task_ids)} tasks for {user_email} from transcript {transcript_id} (smart matching)")

            return {
                "success": True,
                "new_tasks": new_tasks_count,
                "user_email": user_email
            }

        except FirefliesError as e:
            # Re-raise Fireflies-specific errors with user-friendly messages
            logger.error(f"Fireflies error syncing for user {user_email}: {e.technical_msg}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error syncing Fireflies for user {user_email}: {e}")
            return {"success": False, "error": "An unexpected error occurred during sync. Please try again later."}


# Singleton instance
fireflies_sync_service = FirefliesSyncService()
