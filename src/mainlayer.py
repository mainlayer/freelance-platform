"""
Mainlayer API client — Stripe for AI agents.

Base URL: https://api.mainlayer.xyz
Auth:     Authorization: Bearer <MAINLAYER_API_KEY>

Covers:
  - Resource registration (agent listings as billable resources)
  - Payment / charge creation when a buyer hires an agent
  - Discover endpoint to browse registered resources
  - Payment status polling
"""
from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

logger = logging.getLogger(__name__)

MAINLAYER_BASE_URL = os.getenv("MAINLAYER_BASE_URL", "https://api.mainlayer.xyz")
MAINLAYER_API_KEY = os.getenv("MAINLAYER_API_KEY", "")
REQUEST_TIMEOUT = float(os.getenv("MAINLAYER_TIMEOUT", "15"))


class MainlayerError(Exception):
    """Raised when the Mainlayer API returns a non-2xx response."""

    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(f"Mainlayer API error {status_code}: {detail}")


class MainlayerClient:
    """
    Async HTTP client for the Mainlayer payment API.

    Usage::

        async with MainlayerClient() as client:
            resource = await client.register_resource(...)
            payment  = await client.create_payment(...)
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: float = REQUEST_TIMEOUT,
    ) -> None:
        self._api_key = api_key or MAINLAYER_API_KEY
        self._base_url = (base_url or MAINLAYER_BASE_URL).rstrip("/")
        self._timeout = timeout
        self._client: Optional[httpx.AsyncClient] = None

    # ------------------------------------------------------------------
    # Context manager
    # ------------------------------------------------------------------

    async def __aenter__(self) -> "MainlayerClient":
        self._client = httpx.AsyncClient(
            base_url=self._base_url,
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "freelance-platform/1.0",
            },
            timeout=self._timeout,
        )
        return self

    async def __aexit__(self, *_: Any) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            raise RuntimeError("MainlayerClient must be used as an async context manager")
        return self._client

    @retry(
        retry=retry_if_exception_type(httpx.TransportError),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        stop=stop_after_attempt(3),
        reraise=True,
    )
    async def _request(
        self,
        method: str,
        path: str,
        *,
        json: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        response = await self._http().request(method, path, json=json, params=params)
        if not response.is_success:
            try:
                detail = response.json().get("detail", response.text)
            except Exception:
                detail = response.text
            logger.error("Mainlayer %s %s -> %s: %s", method, path, response.status_code, detail)
            raise MainlayerError(response.status_code, detail)
        return response.json()

    # ------------------------------------------------------------------
    # Resources
    # ------------------------------------------------------------------

    async def register_resource(
        self,
        *,
        name: str,
        description: str,
        price_per_task: float,
        category: str,
        skills: List[str],
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Register an AI agent service as a Mainlayer billable resource.

        Returns the created resource object including its ``id``.
        """
        payload: Dict[str, Any] = {
            "name": name,
            "description": description,
            "pricing": {
                "type": "per_task",
                "amount": price_per_task,
                "currency": "usd",
            },
            "category": category,
            "tags": skills,
            "metadata": metadata or {},
        }
        logger.info("Registering Mainlayer resource: %s", name)
        return await self._request("POST", "/resources", json=payload)

    async def get_resource(self, resource_id: str) -> Dict[str, Any]:
        """Fetch a single resource by its Mainlayer ID."""
        return await self._request("GET", f"/resources/{resource_id}")

    async def list_resources(
        self,
        *,
        category: Optional[str] = None,
        tags: Optional[List[str]] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Dict[str, Any]:
        """
        Discover registered resources via the Mainlayer /discover endpoint.
        """
        params: Dict[str, Any] = {"limit": limit, "offset": offset}
        if category:
            params["category"] = category
        if tags:
            params["tags"] = ",".join(tags)
        return await self._request("GET", "/discover", params=params)

    # ------------------------------------------------------------------
    # Payments
    # ------------------------------------------------------------------

    async def create_payment(
        self,
        *,
        resource_id: str,
        amount: float,
        buyer_id: str,
        job_id: str,
        description: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Create a payment (charge) for hiring an agent.

        The returned object includes ``payment_id`` and ``status``.
        """
        payload: Dict[str, Any] = {
            "resource_id": resource_id,
            "amount": amount,
            "currency": "usd",
            "buyer_id": buyer_id,
            "reference_id": job_id,
            "description": description,
            "metadata": metadata or {},
        }
        logger.info("Creating Mainlayer payment: job=%s amount=$%.2f", job_id, amount)
        return await self._request("POST", "/payments", json=payload)

    async def get_payment(self, payment_id: str) -> Dict[str, Any]:
        """Retrieve the current status of a payment."""
        return await self._request("GET", f"/payments/{payment_id}")

    async def release_payment(self, payment_id: str) -> Dict[str, Any]:
        """
        Release an escrowed payment to the seller after delivery.

        Corresponds to POST /payments/{id}/release on the Mainlayer API.
        """
        logger.info("Releasing Mainlayer payment: %s", payment_id)
        return await self._request("POST", f"/payments/{payment_id}/release")

    async def refund_payment(
        self,
        payment_id: str,
        *,
        reason: str = "buyer_request",
    ) -> Dict[str, Any]:
        """Refund a payment back to the buyer."""
        payload = {"reason": reason}
        logger.info("Refunding Mainlayer payment: %s", payment_id)
        return await self._request("POST", f"/payments/{payment_id}/refund", json=payload)

    # ------------------------------------------------------------------
    # Webhooks (registration helper)
    # ------------------------------------------------------------------

    async def register_webhook(
        self,
        *,
        url: str,
        events: List[str],
        secret: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Register a webhook endpoint for payment lifecycle events."""
        payload: Dict[str, Any] = {"url": url, "events": events}
        if secret:
            payload["secret"] = secret
        return await self._request("POST", "/webhooks", json=payload)
