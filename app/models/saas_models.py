"""
SaaS Platform Database Models

- SaaSRefreshToken: JWT refresh tokens for SaaS session management.
  user_id is a FK to users.id (Integer) — the unified users table.
  The legacy saas_users table has been removed (migration 060).
"""

import uuid
from datetime import datetime
from sqlalchemy import Column, String, DateTime, Boolean, Integer, ForeignKey, Index
from sqlalchemy.orm import relationship

from app.db.session import Base


def generate_uuid():
    """Generate a UUID string for primary keys"""
    return str(uuid.uuid4())


class SaaSRefreshToken(Base):
    """
    JWT refresh tokens for SaaS authentication.

    Enables short-lived access tokens (30 min) with longer refresh tokens (30 days).
    Tokens are stored as SHA256 hashes for security.
    """
    __tablename__ = "saas_refresh_tokens"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    user_id = Column(
        Integer,
        ForeignKey('users.id', ondelete='CASCADE'),
        nullable=False,
        index=True
    )

    # Token (stored as hash)
    token_hash = Column(String(64), nullable=False, unique=True, index=True)  # SHA256 = 64 hex chars
    expires_at = Column(DateTime, nullable=False)

    # Revocation
    revoked = Column(Boolean, default=False, index=True)
    revoked_at = Column(DateTime, nullable=True)

    # Session metadata (for security auditing)
    user_agent = Column(String(500), nullable=True)
    ip_address = Column(String(50), nullable=True)

    # Timestamp
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationship
    user = relationship("User", backref="refresh_tokens")

    __table_args__ = (
        Index('ix_saas_refresh_token_user_valid', 'user_id', 'revoked', 'expires_at'),
    )

    def __repr__(self):
        return f"<SaaSRefreshToken(user_id={self.user_id}, revoked={self.revoked})>"
