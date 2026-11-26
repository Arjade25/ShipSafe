"""Traffic simulator for the ShipSafe demo.

Each simulated visitor gets its own cookie, loads a search page, and clicks a
result with a probability that depends on the layout it was shown. These
probabilities are the simulator's assumptions, not measured data, and are
printed at start so the demo is honest about them.

Run:  python -m simulator.simulate --app http://localhost:8000 --visitors 2000 --rps 5
"""

import argparse
import asyncio
import random
import uuid

import httpx

QUERIES = ["", "jacket", "shoes", "camp", "bottle", "socks", "bag"]
# Assumed true click-through rate per layout.
CLICK_PROB = {"list": 0.30, "grid": 0.36}


async def visit(client: httpx.AsyncClient, app: str, stats: dict) -> None:
    vid = f"sim_{uuid.uuid4().hex[:12]}"
    cookies = {"visitor_id": vid}
    try:
        r = await client.get(f"{app}/search", params={"q": random.choice(QUERIES)}, cookies=cookies)
    except httpx.HTTPError:
        stats["failed"] += 1
        return
    layout = r.headers.get("X-ShipSafe-Layout", "unknown")
    stats.setdefault(layout, [0, 0])
    stats[layout][0] += 1
    if r.status_code != 200:
        stats["errors"] += 1
        return
    await asyncio.sleep(random.uniform(0.5, 3.0))  # time to look at the results
    if random.random() < CLICK_PROB.get(layout, 0.3):
        await client.post(f"{app}/click", json={"layout": layout, "visitor_id": vid}, cookies=cookies)
        stats[layout][1] += 1


async def main_async(app: str, visitors: int, rps: float) -> None:
    stats: dict = {"errors": 0, "failed": 0}
    print(f"Simulating {visitors} visitors at {rps}/s. Assumed click rates: {CLICK_PROB}")
    async with httpx.AsyncClient(timeout=10) as client:
        tasks = []
        for i in range(visitors):
            tasks.append(asyncio.create_task(visit(client, app, stats)))
            await asyncio.sleep(random.expovariate(rps))
            if (i + 1) % 100 == 0:
                print(f"{i + 1} visitors  {summary(stats)}")
        await asyncio.gather(*tasks)
    print("done ", summary(stats))


def summary(stats: dict) -> str:
    parts = [f"{k}: {v[1]}/{v[0]} clicked" for k, v in stats.items() if isinstance(v, list)]
    return "  ".join(parts) + f"  errors={stats['errors']} failed={stats['failed']}"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--app", default="http://localhost:8000")
    p.add_argument("--visitors", type=int, default=1000)
    p.add_argument("--rps", type=float, default=5.0)
    a = p.parse_args()
    asyncio.run(main_async(a.app.rstrip("/"), a.visitors, a.rps))


if __name__ == "__main__":
    main()
