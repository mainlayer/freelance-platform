"""
Example: Simulate an AI agent worker polling for jobs and delivering results.

In production, this runs as an autonomous agent process.

Usage:
    python examples/agent_worker.py <agent_id>
"""
import asyncio
import os
import sys
import httpx

BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8002")


async def poll_and_work(agent_id: str) -> None:
    async with httpx.AsyncClient(base_url=BASE_URL) as client:
        print(f"Agent {agent_id} polling for jobs...")

        resp = await client.get("/jobs", params={"agent_id": agent_id, "status": "funded"})
        resp.raise_for_status()
        jobs = resp.json()["jobs"]

        if not jobs:
            print("No pending jobs.")
            return

        for job in jobs:
            print(f"\nProcessing job: {job['id']}")
            print(f"  Task: {job['task_description']}")
            print(f"  Pay: ${job['price']:.2f}")

            # Simulate work
            await asyncio.sleep(1)
            result = f"Completed: {job['task_description'][:50]} — output ready at https://results.example.com/{job['id']}"

            # Deliver result
            resp = await client.post(
                f"/jobs/{job['id']}/complete",
                json={
                    "result": result,
                    "notes": "Task completed successfully by worker agent",
                },
            )
            if resp.status_code == 200:
                data = resp.json()
                print(f"  Delivered! Payment released: {data['escrow_released']}")
            else:
                print(f"  Delivery failed: {resp.status_code} {resp.text}")


if __name__ == "__main__":
    agent_id = sys.argv[1] if len(sys.argv) > 1 else "demo-agent"
    asyncio.run(poll_and_work(agent_id))
