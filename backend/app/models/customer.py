"""Customer ORM model storing banking campaign attributes (without duration leakage)."""

from sqlalchemy import Column, Float, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.database import Base
from app.models.base import TimestampMixin


class Customer(Base, TimestampMixin):
    """Bank customer record linked to a dataset version, predictions, and outreach."""

    __tablename__ = "customers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    customer_code = Column(String(40), unique=True, nullable=False, index=True)
    dataset_version_id = Column(
        Integer, ForeignKey("dataset_versions.id", ondelete="SET NULL"), nullable=True, index=True
    )

    # Demographic & financial attributes
    age = Column(Integer, nullable=False)
    job = Column(String(64), nullable=False, index=True)
    marital = Column(String(32), nullable=False)
    education = Column(String(64), nullable=False, index=True)
    credit_default = Column(String(20), nullable=False, default="no")
    housing = Column(String(20), nullable=False, default="no")
    loan = Column(String(20), nullable=False, default="no")

    # Campaign contact attributes
    contact = Column(String(32), nullable=False, index=True)
    month = Column(String(16), nullable=False, index=True)
    day_of_week = Column(String(16), nullable=False)
    campaign = Column(Integer, nullable=False, default=1)
    pdays = Column(Integer, nullable=False, default=999)
    previous = Column(Integer, nullable=False, default=0)
    poutcome = Column(String(32), nullable=False, default="nonexistent")

    # Macroeconomic indicators
    emp_var_rate = Column(Float, nullable=False)
    cons_price_idx = Column(Float, nullable=False)
    cons_conf_idx = Column(Float, nullable=False)
    euribor3m = Column(Float, nullable=False)
    nr_employed = Column(Float, nullable=False)

    # Historical dataset outcome (strictly separated from ML predictions)
    historical_y = Column(String(8), nullable=True)

    # Outreach workflow status
    contact_status = Column(String(32), nullable=False, default="Not Contacted", index=True)

    dataset_version = relationship("DatasetVersion", back_populates="customers")
    predictions = relationship(
        "Prediction", back_populates="customer", cascade="all, delete-orphan"
    )
    assignments = relationship(
        "CustomerAssignment", back_populates="customer", cascade="all, delete-orphan"
    )
    call_notes = relationship(
        "CallNote", back_populates="customer", cascade="all, delete-orphan"
    )
