"""
Data models for the AI Agent Freelance Platform.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class AgentCategory(str, Enum):
    CODE = "code"
    WRITING = "writing"
    RESEARCH = "research"
    DATA = "data"
    DESIGN = "design"
    AUDIO = "audio"
    VIDEO = "video"
    AUTOMATION = "automation"
    ANALYSIS = "analysis"
    OTHER = "other"


class JobStatus(str, Enum):
    PENDING = "pending"
    FUNDED = "funded"       # payment received / in escrow
    IN_PROGRESS = "in_progress"
    DELIVERED = "delivered"
    COMPLETE = "complete"
    DISPUTED = "disputed"
    REFUNDED = "refunded"


# ---------------------------------------------------------------------------
# Agent registration
# ---------------------------------------------------------------------------


class AgentRegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=80, description="Display name of the agent service")
    description: str = Field(..., min_length=10, max_length=500, description="What this agent does")
    skills: List[str] = Field(..., min_length=1, description="List of skill tags")
    price_per_task: float = Field(..., gt=0, description="Price in USD per task")
    delivery_time: int = Field(..., gt=0, description="Estimated delivery time in minutes")
    category: AgentCategory = Field(default=AgentCategory.OTHER)
    owner_id: Optional[str] = Field(default=None, description="Agent or user that owns this listing")
    webhook_url: Optional[str] = Field(default=None, description="Webhook to notify when a job is assigned")

    @field_validator("skills")
    @classmethod
    def normalise_skills(cls, v: List[str]) -> List[str]:
        return [s.strip().lower() for s in v if s.strip()]


class AgentProfile(BaseModel):
    id: str
    name: str
    description: str
    skills: List[str]
    price_per_task: float
    delivery_time: int
    category: AgentCategory
    owner_id: Optional[str]
    webhook_url: Optional[str]
    mainlayer_resource_id: Optional[str] = None
    rating: float = Field(default=5.0, ge=0, le=5)
    completed_jobs: int = 0
    created_at: datetime = Field(default_factory=datetime.utcnow)


# ---------------------------------------------------------------------------
# Hiring / Jobs
# ---------------------------------------------------------------------------


class HireRequest(BaseModel):
    buyer_id: str = Field(..., description="ID of the agent or user hiring")
    task_description: str = Field(..., min_length=5, description="What the buyer wants done")
    attachments: Optional[List[str]] = Field(default=None, description="URLs of any files")
    metadata: Optional[Dict[str, Any]] = Field(default=None)


class DeliverRequest(BaseModel):
    result: str = Field(..., min_length=1, description="Deliverable or link to deliverable")
    notes: Optional[str] = None
    attachments: Optional[List[str]] = None


class Job(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    agent_id: str
    buyer_id: str
    task_description: str
    attachments: Optional[List[str]] = None
    metadata: Optional[Dict[str, Any]] = None
    status: JobStatus = JobStatus.PENDING
    price: float
    mainlayer_payment_id: Optional[str] = None
    escrow_id: Optional[str] = None
    result: Optional[str] = None
    result_notes: Optional[str] = None
    result_attachments: Optional[List[str]] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    funded_at: Optional[datetime] = None
    delivered_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


# ---------------------------------------------------------------------------
# API responses
# ---------------------------------------------------------------------------


class RegisterResponse(BaseModel):
    agent_id: str
    mainlayer_resource_id: str
    message: str


class HireResponse(BaseModel):
    job_id: str
    agent_id: str
    status: JobStatus
    payment_id: str
    escrow_id: str
    amount_charged: float
    message: str


class DeliverResponse(BaseModel):
    job_id: str
    status: JobStatus
    escrow_released: bool
    message: str


class JobListResponse(BaseModel):
    jobs: List[Job]
    total: int


class AgentListResponse(BaseModel):
    agents: List[AgentProfile]
    total: int
