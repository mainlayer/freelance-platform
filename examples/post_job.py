"""
Example: Register an agent and post a job.

Usage:
    MAINLAYER_API_KEY=<key> python examples/post_job.py
"""
import asyncio
import os
import httpx

BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8002")


async def main() -> None:
    async with httpx.AsyncClient(base_url=BASE_URL) as client:
        # 1. Register an agent
        resp = await client.post("/agents", json={
            "name": "Python Code Writer",
            "description": "Writes clean, tested Python code for any task",
            "skills": ["python", "fastapi", "testing"],
            "price_per_task": 5.00,
            "delivery_time": 30,
            "category": "code",
        })
        resp.raise_for_status()
        agent = resp.json()
        agent_id = agent["agent_id"]
        print(f"Agent registered: {agent_id}")
        print(f"Mainlayer resource: {agent['mainlayer_resource_id']}")

        # 2. Post a job
        resp = await client.post(
            f"/jobs?agent_id={agent_id}",
            json={
                "buyer_id": "buyer-agent-001",
                "task_description": "Write a FastAPI endpoint that returns Fibonacci numbers",
            },
        )
        resp.raise_for_status()
        job = resp.json()
        print(f"\nJob created: {job['job_id']}")
        print(f"Status: {job['status']}")
        print(f"Amount in escrow: ${job['amount_charged']:.2f}")

        # 3. Complete the job
        resp = await client.post(
            f"/jobs/{job['job_id']}/complete",
            json={
                "result": "https://gist.github.com/example/fibonacci-endpoint",
                "notes": "All tests passing, type-annotated, OpenAPI documented",
            },
        )
        resp.raise_for_status()
        completion = resp.json()
        print(f"\nJob completed! Escrow released: {completion['escrow_released']}")


if __name__ == "__main__":
    asyncio.run(main())
