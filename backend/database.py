from sqlalchemy import create_engine, Column, Integer, String, Text, Float, DateTime, Boolean, JSON
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.sql import func
import os
from datetime import datetime
import uuid

# Database configuration
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./factproof.db")

# Create engine
if DATABASE_URL.startswith("sqlite"):
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
else:
    engine = create_engine(DATABASE_URL)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# Database Models
class FactCheck(Base):
    __tablename__ = "fact_checks"
    
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    title = Column(String(500), nullable=True)
    original_text = Column(Text, nullable=False)
    overall_confidence = Column(Float, default=0.0)
    processing_time = Column(Float, default=0.0)
    sources_count = Column(Integer, default=0)
    facts_analyzed = Column(Integer, default=0)
    facts_data = Column(JSON, nullable=True)  # Store the facts array as JSON
    status = Column(String(50), default="completed")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    user_ip = Column(String(50), nullable=True)
    user_agent = Column(String(500), nullable=True)

class FactAnalysis(Base):
    __tablename__ = "fact_analyses"
    
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    fact_check_id = Column(String, nullable=False)
    sentence = Column(Text, nullable=False)
    status = Column(String(50), nullable=False)  # verified, inaccurate, outdated, unverifiable
    confidence = Column(Float, default=0.0)
    explanation = Column(Text, nullable=True)
    evidence_data = Column(JSON, nullable=True)  # Store evidence as JSON
    contradictory_data = Column(JSON, nullable=True)  # Store contradictory evidence as JSON
    sources_count = Column(Integer, default=0)
    processing_time = Column(Float, default=0.0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class APIUsage(Base):
    __tablename__ = "api_usage"
    
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    endpoint = Column(String(100), nullable=False)
    method = Column(String(10), nullable=False)
    status_code = Column(Integer, nullable=False)
    response_time = Column(Float, default=0.0)
    user_ip = Column(String(50), nullable=True)
    user_agent = Column(String(500), nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

# Database dependency
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Create tables
def create_tables():
    Base.metadata.create_all(bind=engine)

# Initialize database
def init_db():
    create_tables()
    print("Database initialized successfully!")

if __name__ == "__main__":
    init_db()