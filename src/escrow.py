"""
Mainlayer-based escrow simulation for the freelance platform.

When a buyer hires an agent, funds are placed into escrow via Mainlayer.
On delivery confirmation, the escrow is released to the seller.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Dict, Optional

from .mainlayer import MainlayerClient, MainlayerError

logger = logging.getLogger(__name__)


class EscrowRecord:
    """In-memory escrow record."""

    def __init__(
        self,
        job_id: str,
        buyer_id: str,
        seller_resource_id: str,
        amount: float,
        payment_id: str,
    ) -> None:
        self.id = str(uuid.uuid4())
        self.job_id = job_id
        self.buyer_id = buyer_id
        self.seller_resource_id = seller_resource_id
        self.amount = amount
        self.payment_id = payment_id
        self.released = False
        self.refunded = False
        self.created_at = datetime.now(tz=timezone.utc)
        self.settled_at: Optional[datetime] = None


# In-memory store (replace with DB in production)
_escrow_store: Dict[str, EscrowRecord] = {}


async def create_escrow(
    ml_client: MainlayerClient,
    *,
    job_id: str,
    buyer_id: str,
    seller_resource_id: str,
    amount: float,
    description: str,
) -> EscrowRecord:
    """
    Create a Mainlayer payment (held in escrow) for a job.

    Returns an EscrowRecord containing the payment_id.
    """
    payment = await ml_client.create_payment(
        resource_id=seller_resource_id,
        amount=amount,
        buyer_id=buyer_id,
        job_id=job_id,
        description=description,
    )
    payment_id: str = payment.get("id") or payment.get("payment_id", str(uuid.uuid4()))
    record = EscrowRecord(
        job_id=job_id,
        buyer_id=buyer_id,
        seller_resource_id=seller_resource_id,
        amount=amount,
        payment_id=payment_id,
    )
    _escrow_store[record.id] = record
    logger.info("Escrow created: %s (job=%s, payment=%s)", record.id, job_id, payment_id)
    return record


async def release_escrow(
    ml_client: MainlayerClient,
    escrow_id: str,
) -> EscrowRecord:
    """
    Release escrowed funds to the seller.

    Raises ValueError if escrow not found or already settled.
    """
    record = _escrow_store.get(escrow_id)
    if not record:
        raise ValueError(f"Escrow {escrow_id!r} not found")
    if record.released or record.refunded:
        raise ValueError(f"Escrow {escrow_id!r} already settled")

    try:
        await ml_client.release_payment(record.payment_id)
    except MainlayerError as exc:
        logger.error("Failed to release payment %s: %s", record.payment_id, exc)
        raise

    record.released = True
    record.settled_at = datetime.now(tz=timezone.utc)
    logger.info("Escrow released: %s (payment=%s)", escrow_id, record.payment_id)
    return record


async def refund_escrow(
    ml_client: MainlayerClient,
    escrow_id: str,
    reason: str = "buyer_request",
) -> EscrowRecord:
    """Refund escrowed funds to the buyer."""
    record = _escrow_store.get(escrow_id)
    if not record:
        raise ValueError(f"Escrow {escrow_id!r} not found")
    if record.released or record.refunded:
        raise ValueError(f"Escrow {escrow_id!r} already settled")

    try:
        await ml_client.refund_payment(record.payment_id, reason=reason)
    except MainlayerError as exc:
        logger.error("Failed to refund payment %s: %s", record.payment_id, exc)
        raise

    record.refunded = True
    record.settled_at = datetime.now(tz=timezone.utc)
    logger.info("Escrow refunded: %s (payment=%s)", escrow_id, record.payment_id)
    return record


def get_escrow(escrow_id: str) -> Optional[EscrowRecord]:
    return _escrow_store.get(escrow_id)
