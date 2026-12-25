import json
from datetime import datetime, timezone
from typing import List, Optional
from sqlalchemy import String, Integer, Float, Text, DateTime, ForeignKey, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from db.database import Base


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    repo_url: Mapped[str] = mapped_column(String(512))
    issue_number: Mapped[int] = mapped_column(Integer)
    issue_title: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="queued")
    branch_name: Mapped[str] = mapped_column(String(256), default="")
    pr_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_cost: Mapped[float] = mapped_column(Float, default=0.0)
    iterations: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    events: Mapped[List["Event"]] = relationship("Event", back_populates="run", order_by="Event.seq")


class Event(Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("runs.id"))
    seq: Mapped[int] = mapped_column(Integer, default=0)
    node: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(32))
    text: Mapped[str] = mapped_column(Text)
    term_lines_json: Mapped[str] = mapped_column(Text, default="[]")
    tests_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    named_tests_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    hunk_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_gate: Mapped[bool] = mapped_column(Boolean, default=False)
    iteration: Mapped[int] = mapped_column(Integer, default=0)
    tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    run: Mapped["Run"] = relationship("Run", back_populates="events")

    @property
    def term_lines(self):
        return json.loads(self.term_lines_json)

    @property
    def tests(self):
        return json.loads(self.tests_json) if self.tests_json else None

    @property
    def named_tests(self):
        return json.loads(self.named_tests_json) if self.named_tests_json else None

    @property
    def hunk(self):
        return json.loads(self.hunk_json) if self.hunk_json else None
