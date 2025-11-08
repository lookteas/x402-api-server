import asyncio
import os
import sys
from datetime import datetime
import secrets

from dotenv import load_dotenv

try:
    import redis.asyncio as redis  # type: ignore
except Exception as e:  # pragma: no cover
    print("[ERROR] redis library not available:", e)
    raise


def get_config() -> tuple[str, str]:
    load_dotenv(override=True)
    url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    channel = "test_x402_txh_hash"
    return url, channel


def get_tx_hash_from_argv() -> str:
    if len(sys.argv) >= 2 and sys.argv[1]:
        return sys.argv[1]
    # 生成一个 66 字符的模拟以太坊交易哈希（0x + 64 hex）
    return "0x" + secrets.token_hex(32)


async def main() -> None:
    url, channel = get_config()
    tx_hash = get_tx_hash_from_argv()
    client = redis.from_url(url, encoding="utf-8", decode_responses=True)

    print(f"[INFO] Connect Redis: {url}")
    print(f"[INFO] Publish channel: {channel}")
    print(f"[INFO] Tx Hash: {tx_hash}")

    try:
        await client.publish(channel, tx_hash)
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(f"[{ts}] Published tx_hash to '{channel}'")
    finally:
        if hasattr(client, "aclose"):
            await client.aclose()
        else:
            client.close()


if __name__ == "__main__":
    asyncio.run(main())