"""Cola asíncrona de screening nacional (Policía, Procuraduría, Contraloría)."""
from datetime import datetime, timezone
import uuid

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID

from app.db.database import Base


class SarlaftNationalJob(Base):
    __tablename__ = "sarlaft_national_jobs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    source_case_id = Column(UUID(as_uuid=True), ForeignKey("sarlaft_cases.id"), nullable=False, index=True)
    doc_type = Column(String(20), nullable=True)
    doc_number = Column(String(60), nullable=False)
    full_name = Column(String(220), nullable=True)
    subject_type = Column(String(20), nullable=False, default="natural")
    status = Column(String(20), nullable=False, default="queued", index=True)
    attempts = Column(Integer, nullable=False, default=0)
    next_run_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), index=True)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    last_error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False, index=True)
