import asyncio
import os
from datetime import datetime

from dotenv import load_dotenv

try:
    import redis.asyncio as redis  # type: ignore
except Exception as e:  # pragma: no cover
    print("[ERROR] redis library not available:", e)
    raise


def get_config() -> tuple[str, str]:
    load_dotenv(override=True)
    url = os.getenv("REDIS_URL", "redis://localhost:6379/7")
    channel = "test_x402_txh_hash"
    return url, channel


async def main() -> None:
    url, channel = get_config()
    client = redis.from_url(url, encoding="utf-8", decode_responses=True)
    print(f"[INFO] Connect Redis: {url}")
    print(f"[INFO] Subscribe channel: {channel}")
    pubsub = client.pubsub()
    await pubsub.subscribe(channel)

    try:
        async for msg in pubsub.listen():
            if msg and msg.get("type") == "message":
                tx_hash = msg.get("data")
                ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                print(f"[{ts}] x402 tx_hash: {tx_hash}")
    finally:
        await pubsub.close()
        if hasattr(client, "aclose"):
            await client.aclose()
        else:
            client.close()


if __name__ == "__main__":
    asyncio.run(main())