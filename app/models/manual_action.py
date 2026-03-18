"""
Manual Action Model

Tracks user-initiated actions that are not based on AI recommendations.
Allows users to measure the outcome of their own decisions.
"""

from sqlalchemy import Column, Integer, BigInteger, String, Float, Boolean, DateTime, JSON, Text, ForeignKey
from sqlalchemy.sql import func
from app.db.session import Base

class ManualAction(Base):
    """Model for tracking manual user actions and their outcomes"""
    __tablename__ = "manual_actions"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(String(36), ForeignKey('organizations.id'), nullable=False, server_default='00000000-0000-4000-a000-000000000001', index=True)
    campaign_id = Column(BigInteger, nullable=False, index=True)
    campaign_name = Column(String(255), nullable=True)

    # Action details
    action_type = Column(String(100), nullable=False)  # 'keyword_pause', 'bid_adjustment', 'budget_change', etc.
    action_description = Column(Text, nullable=False)
    action_details = Column(JSON, nullable=True)  # Store specific details like keywords affected, amounts, etc.

    # Tracking
    implementation_date = Column(DateTime, nullable=False, default=func.now())
    measurement_period = Column(Integer, nullable=False, default=7)  # Days to wait before measuring (7, 30, 90)
    measurement_date = Column(DateTime, nullable=True)
    feedback_status = Column(String(50), nullable=False, default='measuring')  # 'measuring', 'completed'

    # Metrics - before and after
    calls_before = Column(Integer, nullable=True)
    calls_after = Column(Integer, nullable=True)
    conversions_before = Column(Integer, nullable=True)
    conversions_after = Column(Integer, nullable=True)
    cost_before = Column(Float, nullable=True)
    cost_after = Column(Float, nullable=True)

    # Outcome
    impact_score = Column(Float, nullable=True)
    success = Column(Boolean, nullable=True)
    outcome_notes = Column(Text, nullable=True)

    # Metadata
    created_by = Column(String(255), nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    def to_dict(self):
        """Convert model to dictionary"""
        return {
            'id': self.id,
            'organization_id': self.organization_id,
            'campaign_id': self.campaign_id,
            'campaign_name': self.campaign_name,
            'action_type': self.action_type,
            'action_description': self.action_description,
            'action_details': self.action_details,
            'implementation_date': self.implementation_date.isoformat() if self.implementation_date else None,
            'measurement_period': self.measurement_period,
            'measurement_date': self.measurement_date.isoformat() if self.measurement_date else None,
            'feedback_status': self.feedback_status,
            'calls_before': self.calls_before,
            'calls_after': self.calls_after,
            'conversions_before': self.conversions_before,
            'conversions_after': self.conversions_after,
            'cost_before': self.cost_before,
            'cost_after': self.cost_after,
            'impact_score': self.impact_score,
            'success': self.success,
            'outcome_notes': self.outcome_notes,
            'created_by': self.created_by,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }