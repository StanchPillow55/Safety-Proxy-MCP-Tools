from sqlalchemy import Column, Integer, String, JSON, DateTime, Float
from sqlalchemy.ext.declarative import declarative_base
from datetime import datetime

Base = declarative_base()


class Decision(Base):
    __tablename__ = "decisions"
    id = Column(Integer, primary_key=True, index=True)
    ts = Column(DateTime, default=datetime.utcnow)
    agent_id = Column(String, nullable=True)
    tool = Column(String, nullable=True)
    op = Column(String, nullable=True)
    allow = Column(Integer, nullable=False)  # 0/1
    rules_hit = Column(JSON, nullable=True)
    scores = Column(JSON, nullable=True)
    latency_ms = Column(Integer, nullable=True)
    trace_id = Column(String, nullable=True)
    policy_sha = Column(String, nullable=True)
