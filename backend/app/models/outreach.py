"""CustomerAssignment and CallNote ORM models for Call Agent outreach."""

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.database import Base
from app.models.base import TimestampMixin, utc_now


class CustomerAssignment(Base):
    """Assigns a prioritized customer to a Call Agent."""

    __tablename__ = "customer_assignments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    customer_id = Column(
        Integer, ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    assigned_by = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    status = Column(String(32), nullable=False, default="Assigned", index=True)
    priority_at_assignment = Column(String(32), nullable=True)
    assigned_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    customer = relationship("Customer", back_populates="assignments")
    agent = relationship("User", foreign_keys=[agent_id], back_populates="assigned_customers")
    assigner = relationship("User", foreign_keys=[assigned_by])
    call_notes = relationship("CallNote", back_populates="assignment")


class CallNote(Base, TimestampMixin):
    """Call outcome, contact status update, and follow-up schedule recorded by a Call Agent."""

    __tablename__ = "call_notes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    customer_id = Column(
        Integer, ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    assignment_id = Column(
        Integer, ForeignKey("customer_assignments.id", ondelete="SET NULL"), nullable=True
    )
    contact_status = Column(String(32), nullable=False)
    call_outcome = Column(String(64), nullable=False)
    notes = Column(Text, nullable=True)
    follow_up_date = Column(DateTime, nullable=True, index=True)

    customer = relationship("Customer", back_populates="call_notes")
    agent = relationship("User", back_populates="call_notes")
    assignment = relationship("CustomerAssignment", back_populates="call_notes")
