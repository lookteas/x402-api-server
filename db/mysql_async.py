from typing import Any, Dict, Optional, Tuple
import aiomysql
import logging
from config.config import get_mysql_config

# 全局异步 MySQL 连接池，用于数据库操作
_pool: Optional[aiomysql.Pool] = None
async def init_db() -> None:
    """初始化异步 MySQL 连接池，用于数据库操作。"""
    global _pool
    host, port, user, password, database = get_mysql_config()
    if not all([host, user, password, database]):
        raise ValueError(
            "Missing MySQL configuration: set MYSQL_HOST, MYSQL_USER, MYSQL_PASSWORD, MYSQL_DATABASE"
        )
    try:
        _pool = await aiomysql.create_pool(
            host=host,
            port=port,
            user=user,
            password=password,
            db=database,
            minsize=1,
            maxsize=10,
            autocommit=False,
            charset="utf8mb4",
        )
    except Exception as e:
        logging.getLogger(__name__).warning(
            f"MySQL connection failed ({host}:{port}/{database}): {e}. Continue without DB"
        )
        _pool = None


async def close_db() -> None:
    """关闭连接池。"""
    global _pool
    if _pool:
        _pool.close()
        await _pool.wait_closed()

# 异步插入 x402_data 表
async def insert_x402_data(record: Dict[str, Any]) -> None:
    """插入一条交易记录到现有 `x402_data` 表（仅用于结算成功时的操作）"""
    global _pool
    if not _pool:
        return
    async with _pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                INSERT INTO x402_data (
                    `from_address`, `amount`, `to_address`, signature,
                    sign_json, status, token_status, txh_hash,
                    mint, start_time, end_time
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    record.get("from_address"),
                    record.get("amount"),
                    record.get("to_address"),
                    record.get("signature"),
                    record.get("sign_json"),
                    record.get("status", 1),
                    record.get("token_status", 0),
                    record.get("txh_hash"),
                    record.get("mint"),
                    record.get("start_time"),
                    record.get("end_time"),
                ),
            )
        await conn.commit()