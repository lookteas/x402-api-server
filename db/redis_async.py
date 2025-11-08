import os
import logging
from typing import Optional

from config.settings import get_settings

try:
    # 使用 redis-py 的 asyncio 客户端
    import redis.asyncio as redis  # type: ignore
except Exception:  # pragma: no cover - 在无依赖环境下优雅降级
    redis = None  # type: ignore

logger = logging.getLogger(__name__)

_client: Optional["redis.Redis"] = None  # type: ignore


def _get_redis_url() -> str:
    # 统一从集中配置读取（若未配置，则默认使用 DB 7）
    url = (get_settings().redis_url or "redis://localhost:6379/7").strip()
    return url


def _get_channel() -> str:
    """读取频道名（默认 x402_txh_hash），统一从 settings 获取。"""
    return get_settings().x402_tx_hash_channel


async def init_redis() -> None:
    """初始化全局 Redis 异步客户端（若已初始化则跳过）。"""
    global _client
    if _client is not None or redis is None:
        # 无依赖或已初始化
        return
    url = _get_redis_url()
    try:
        _client = redis.from_url(url, encoding="utf-8", decode_responses=True)  # type: ignore
        # 轻量 ping，提前建立连接（可选）
        try:
            await _client.ping()  # type: ignore
        except Exception:
            # 连接失败不抛出，后续 publish 时再做错误处理
            pass
    except Exception as e:
        logger.error(f"Init Redis failed for url={url}: {e}")
        _client = None


async def close_redis() -> None:
    """关闭全局 Redis 异步客户端。"""
    global _client
    if _client is None:
        return
    try:
        if hasattr(_client, "aclose"):
            await _client.aclose()  # type: ignore
        else:
            _client.close()  # type: ignore
    except Exception:
        # 关闭异常不影响进程退出
        pass
    finally:
        _client = None


async def publish_tx_hash(tx_hash: str, channel: Optional[str] = None) -> None:
    """将交易哈希发布到 Redis pub/sub 频道。

    - 在依赖不可用、连接失败或 tx_hash 为空时，记录日志并安全跳过；
    - 不抛异常以避免影响请求返回路径。
    """
    if not tx_hash:
        return
    if redis is None:
        logger.warning("Redis library not available; skip publishing tx_hash")
        return

    global _client
    if _client is None:
        await init_redis()

    try:
        if _client is None:
            raise RuntimeError("Redis client init failed")
        chan = channel or _get_channel()
        await _client.publish(chan, tx_hash)  # type: ignore
    except Exception as e:
        logger.error(f"Publish tx_hash to Redis channel '{channel or _get_channel()}' failed: {e}")