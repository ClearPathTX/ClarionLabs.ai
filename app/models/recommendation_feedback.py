"""
Recommendation Feedback Model

Tracks AI recommendations and their outcomes for ML feedback learning.
This model enables the system to learn from what worked and didn't work.
"""
from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, Boolean, BigInteger, Double, Index
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.db.session import Base


class RecommendationFeedback(Base):
    """Tracks AI recommendations and their outcomes for ML feedback learning"""
    __tablename__ = "recommendation_feedback"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    user_id = Column(Integer, nullable=False, index=True)  # FK removed to avoid cross-DB issues
    conversation_id = Column(Integer, nullable=True, index=True)  # FK removed
    message_id = Column(Integer, nullable=True)  # FK removed
    campaign_id = Column(BigInteger, nullable=False, index=True)
    campaign_name = Column(String(255), nullable=True)

    # Source question that generated this recommendation
    source_question = Column(Text, nullable=True)  # The user's original question

    # Group tracking — all recommendations from one Claude response share a group ID
    recommendation_group_id = Column(String(36), nullable=True, index=True)

    # Recommendation details
    recommendation_type = Column(String(50), nullable=False, index=True)  # 'bid_adjustment', 'keyword_pause', 'budget_shift', etc.
    recommendation_text = Column(Text, nullable=False)  # Human-readable recommendation
    recommendation_data = Column(JSONB, nullable=True)  # Structured data (e.g., {"keyword": "addiction treatment", "old_bid": 3.50, "new_bid": 4.50})

    # Feedback status
    feedback_status = Column(String(20), nullable=False, server_default='pending', index=True)  # 'pending', 'implemented', 'rejected', 'measuring'
    implementation_date = Column(DateTime, nullable=True, index=True)
    implementation_notes = Column(Text, nullable=True)
    measurement_date = Column(DateTime, nullable=True)

    # Metrics before implementation (7 days before)
    calls_before = Column(Integer, nullable=True)
    conversions_before = Column(Double, nullable=True)
    cost_before = Column(Double, nullable=True)
    ctr_before = Column(Double, nullable=True)
    cpc_before = Column(Double, nullable=True)

    # Metrics after implementation (7 days after)
    calls_after = Column(Integer, nullable=True)
    conversions_after = Column(Double, nullable=True)
    cost_after = Column(Double, nullable=True)
    ctr_after = Column(Double, nullable=True)
    cpc_after = Column(Double, nullable=True)

    # Ad group cost categorization
    cost_category = Column(String(50), nullable=True, index=True)  # 'Good Lead Cost', 'Good VOB Cost', 'Good Admit Cost', 'Too Expensive', or None

    # Impact analysis
    impact_score = Column(Double, nullable=True)  # Weighted score of improvement (-1 to 1, where 1 is best)
    success = Column(Boolean, nullable=True, index=True)  # True if recommendation improved metrics
    confidence_score = Column(Double, nullable=True)  # AI's confidence in the recommendation (0-1)
    user_rating = Column(Integer, nullable=True)  # User's rating 1-5 stars
    user_feedback = Column(Text, nullable=True)  # User's comments

    # User decision tracking for ML learning
    user_decision = Column(Text, nullable=True)  # What the user actually decided to do
    decision_date = Column(DateTime, nullable=True)  # When the user made the decision
    decision_outcome = Column(String(20), nullable=True)  # 'better', 'same', 'worse' - actual result

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships - removed to avoid circular import issues
    # Can be accessed via queries when needed

    __table_args__ = (
        Index('ix_rec_feedback_user_status', 'user_id', 'feedback_status'),
        Index('ix_rec_feedback_campaign_status', 'campaign_id', 'feedback_status'),
        Index('ix_rec_feedback_status_impl_date', 'feedback_status', 'implementation_date'),
    )
