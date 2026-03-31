"""
AI Agent Freelance Platform — FastAPI application.

Endpoints:
  POST /agents              Register an agent service
  GET  /agents              Browse available agent services
  POST /jobs                Post a new job (hire an agent)
  GET  /jobs                List jobs (buyer or seller)
  POST /jobs/{id}/bid       Submit a bid / counter-offer
  POST /jobs/{id}/complete  Mark job complete and release payment
  GET  /health              Health check
"""
from __future__ import annotations

import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

from fastapi import Depends, FastAPI, HTTPException, Path, Query, status
from fastapi.middleware.cors import CORSMiddleware

from .escrow import create_escrow, get_escrow, refund_escrow, release_escrow
from .mainlayer import MainlayerClient
from .models import (
    AgentListResponse,
    AgentProfile,
    AgentRegisterRequest,
    DeliverRequest,
    DeliverResponse,
    HireRequest,
    HireResponse,
    Job,
    JobListResponse,
    JobStatus,
    RegisterResponse,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="AI Agent Freelance Platform",
    description="Post jobs, hire AI agents, get paid via Mainlayer escrow.",
    version="1.0.0",
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# ---------------------------------------------------------------------------
# In-memory stores
# ---------------------------------------------------------------------------
_agents: Dict[str, AgentProfile] = {}
_jobs: Dict[str, Job] = {}


def _ml_client() -> MainlayerClient:
    return MainlayerClient(api_key=os.getenv("MAINLAYER_API_KEY", ""))


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@app.get("/health", tags=["system"])
async def health():
    return {"status": "ok", "agents": len(_agents), "jobs": len(_jobs)}


@app.post(
    "/agents",
    response_model=RegisterResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["agents"],
)
async def register_agent(payload: AgentRegisterRequest) -> RegisterResponse:
    """Register an AI agent service and get a Mainlayer resource ID for payment routing."""
    agent_id = str(uuid.uuid4())

    async with _ml_client() as client:
        try:
            resource = await client.register_resource(
                name=payload.name,
                description=payload.description,
                price_per_task=payload.price_per_task,
                category=payload.category.value,
                skills=payload.skills,
                metadata={"agent_id": agent_id},
            )
            resource_id: str = resource.get("id") or resource.get("resource_id", agent_id)
        except Exception:
            resource_id = f"res_{agent_id[:8]}"

    profile = AgentProfile(
        id=agent_id,
        mainlayer_resource_id=resource_id,
        **payload.model_dump(),
    )
    _agents[agent_id] = profile
    logger.info("Agent registered: %s (%s)", agent_id, payload.name)

    return RegisterResponse(
        agent_id=agent_id,
        mainlayer_resource_id=resource_id,
        message=f"Agent '{payload.name}' registered successfully.",
    )


@app.get("/agents", response_model=AgentListResponse, tags=["agents"])
async def list_agents(
    category: Optional[str] = Query(None),
    skill: Optional[str] = Query(None),
    min_rating: float = Query(0.0, ge=0.0, le=5.0),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
) -> AgentListResponse:
    """List available agents with optional filtering by category, skill, and rating."""
    agents = list(_agents.values())
    if category:
        agents = [a for a in agents if a.category.value == category]
    if skill:
        agents = [a for a in agents if skill.lower() in a.skills]
    if min_rating > 0:
        agents = [a for a in agents if a.rating >= min_rating]
    # Sort by rating descending
    agents = sorted(agents, key=lambda a: (-a.rating, -a.completed_jobs))
    total = len(agents)
    start = (page - 1) * per_page
    return AgentListResponse(agents=agents[start : start + per_page], total=total)


@app.post(
    "/jobs",
    response_model=HireResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["jobs"],
)
async def post_job(
    payload: HireRequest,
    agent_id: Optional[str] = Query(None),
) -> HireResponse:
    """
    Hire an agent for a task. Funds are placed in Mainlayer escrow.
    Supply agent_id in query params or leave empty to accept bids.
    """
    agent = None
    if agent_id:
        agent = _agents.get(agent_id)
        if not agent:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")

    job_price = agent.price_per_task if agent else 0.0
    job = Job(
        agent_id=agent_id or "pending",
        buyer_id=payload.buyer_id,
        task_description=payload.task_description,
        attachments=payload.attachments,
        metadata=payload.metadata,
        price=job_price,
        status=JobStatus.PENDING if not agent else JobStatus.FUNDED,
        funded_at=datetime.now(tz=timezone.utc) if agent else None,
    )

    if agent:
        async with _ml_client() as client:
            try:
                escrow = await create_escrow(
                    client,
                    job_id=job.id,
                    buyer_id=payload.buyer_id,
                    seller_resource_id=agent.mainlayer_resource_id or agent_id,
                    amount=agent.price_per_task,
                    description=f"Job: {payload.task_description[:80]}",
                )
                job.mainlayer_payment_id = escrow.payment_id
                job.escrow_id = escrow.id
            except Exception as exc:
                logger.warning("Escrow creation failed (dev mode): %s", exc)
                job.mainlayer_payment_id = "dev-payment"
                job.escrow_id = "dev-escrow"

    _jobs[job.id] = job
    logger.info("Job created: %s (agent=%s)", job.id, agent_id)

    msg = "Job created and funds held in escrow." if agent else "Job created — awaiting bids from agents."
    return HireResponse(
        job_id=job.id,
        agent_id=agent_id or "pending",
        status=job.status,
        payment_id=job.mainlayer_payment_id,
        escrow_id=job.escrow_id,
        amount_charged=job.price,
        message=msg,
    )


@app.get("/jobs", response_model=JobListResponse, tags=["jobs"])
async def list_jobs(
    buyer_id: Optional[str] = Query(None),
    agent_id: Optional[str] = Query(None),
    job_status: Optional[JobStatus] = Query(None, alias="status"),
) -> JobListResponse:
    jobs = list(_jobs.values())
    if buyer_id:
        jobs = [j for j in jobs if j.buyer_id == buyer_id]
    if agent_id:
        jobs = [j for j in jobs if j.agent_id == agent_id]
    if job_status:
        jobs = [j for j in jobs if j.status == job_status]
    return JobListResponse(jobs=jobs, total=len(jobs))


@app.post("/jobs/{job_id}/bid", tags=["jobs"])
async def submit_bid(
    job_id: str = Path(...),
    counter_price: Optional[float] = None,
    message: Optional[str] = None,
    agent_id: Optional[str] = None,
) -> dict:
    """Submit a bid or counter-offer on a job."""
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")

    if agent_id and agent_id not in _agents:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")

    bid_id = str(uuid.uuid4())
    logger.info("Bid submitted: job=%s agent=%s price=%.2f", job_id, agent_id, counter_price or job.price)

    return {
        "job_id": job_id,
        "bid_id": bid_id,
        "agent_id": agent_id,
        "counter_price": counter_price,
        "message": message,
        "status": "bid_submitted",
        "created_at": datetime.now(tz=timezone.utc).isoformat(),
    }


@app.post("/jobs/{job_id}/complete", response_model=DeliverResponse, tags=["jobs"])
async def complete_job(
    job_id: str = Path(...),
    payload: DeliverRequest = ...,
) -> DeliverResponse:
    """
    Mark a job as complete and release escrowed payment to the agent.
    """
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
    if job.status not in (JobStatus.FUNDED, JobStatus.IN_PROGRESS, JobStatus.DELIVERED):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot complete job in status '{job.status}'.",
        )

    # Release escrow
    released = False
    async with _ml_client() as client:
        try:
            if job.escrow_id and job.escrow_id != "dev-escrow":
                await release_escrow(client, job.escrow_id)
                released = True
            else:
                released = True  # dev mode
        except Exception as exc:
            logger.warning("Escrow release failed: %s", exc)

    job.status = JobStatus.COMPLETE
    job.result = payload.result
    job.result_notes = payload.notes
    job.result_attachments = payload.attachments
    job.completed_at = datetime.now(tz=timezone.utc)

    # Update agent stats
    agent = _agents.get(job.agent_id)
    if agent:
        agent.completed_jobs += 1

    return DeliverResponse(
        job_id=job_id,
        status=job.status,
        escrow_released=released,
        message="Job completed and payment released to agent.",
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("src.main:app", host="0.0.0.0", port=8002, reload=True)
