import os
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from dotenv import load_dotenv

# 统一加载 .env（允许覆盖当前环境）
load_dotenv(override=True)

# 依赖已有路由与付费配置构建逻辑
from .config_routes import MINT_ROUTES
from .config_paywall import PAYWALL_ROUTES, get_paywall_config
from cdp.x402 import create_facilitator_config


@dataclass(frozen=True)
class Settings:
    # 环境/运行配置
    env: str
    is_production: bool
    debug_errors: bool

    # 基础业务配置
    network: str
    pay_to_address: str
    cdp_api_key_id: str
    cdp_api_key_secret: str

    # Facilitator
    facilitator_url: Optional[str]
    facilitator_config: Dict[str, Any]

    # 数据库配置
    mysql_host: Optional[str]
    mysql_port: int
    mysql_user: Optional[str]
    mysql_password: Optional[str]
    mysql_database: Optional[str]

    # Redis 配置
    redis_url: Optional[str]
    x402_tx_hash_channel: str

    # 路由/付费页配置
    mint_routes: Tuple[str, ...]
    paywall_routes: List[Dict[str, Any]]
    paywall_config: Dict[str, Any]


_SETTINGS: Optional[Settings] = None


def _require_env(name: str) -> str:
    val = os.getenv(name)
    if not val:
        raise ValueError(f"{name} environment variable is required")
    return val


def _bool_env(name: str) -> bool:
    v = (os.getenv(name) or "").strip().lower()
    return v in ("1", "true", "yes", "on")


def get_settings() -> Settings:
    global _SETTINGS
    if _SETTINGS is not None:
        return _SETTINGS

    # 环境相关
    env = (os.getenv("ENV") or "").strip()
    is_production = env.lower() in ("prod", "production")
    debug_errors = _bool_env("DEBUG_ERRORS") and not is_production

    # 基础业务配置
    network = _require_env("NETWORK")
    pay_to_address = _require_env("ADDRESS")
    cdp_api_key_id = _require_env("CDP_API_KEY_ID")
    cdp_api_key_secret = _require_env("CDP_API_KEY_SECRET")

    # Facilitator 配置（保持与 main.py 逻辑一致）
    facilitator_url = os.getenv("FACILITATOR_URL")
    if facilitator_url:
        facilitator_config: Dict[str, Any] = {"url": facilitator_url}
    else:
        facilitator_config = create_facilitator_config(cdp_api_key_id, cdp_api_key_secret)

    # MySQL 配置
    mysql_host = os.getenv("MYSQL_HOST")
    mysql_port = int(os.getenv("MYSQL_PORT", "3306"))
    mysql_user = os.getenv("MYSQL_USER")
    mysql_password = os.getenv("MYSQL_PASSWORD")
    mysql_database = os.getenv("MYSQL_DATABASE")

    # Redis 配置
    redis_url = os.getenv("REDIS_URL")
    x402_tx_hash_channel = os.getenv("X402_TX_HASH_CHANNEL") or "error_x402_txh_hash"

    # 路由与付费配置（统一来源）
    mint_routes = MINT_ROUTES
    paywall_routes = PAYWALL_ROUTES
    paywall_config = get_paywall_config(cdp_api_key_id)

    _SETTINGS = Settings(
        env=env,
        is_production=is_production,
        debug_errors=debug_errors,
        network=network,
        pay_to_address=pay_to_address,
        cdp_api_key_id=cdp_api_key_id,
        cdp_api_key_secret=cdp_api_key_secret,
        facilitator_url=facilitator_url,
        facilitator_config=facilitator_config,
        mysql_host=mysql_host,
        mysql_port=mysql_port,
        mysql_user=mysql_user,
        mysql_password=mysql_password,
        mysql_database=mysql_database,
        redis_url=redis_url,
        x402_tx_hash_channel=x402_tx_hash_channel,
        mint_routes=mint_routes,
        paywall_routes=paywall_routes,
        paywall_config=paywall_config,
    )

    return _SETTINGS


def reload_settings() -> Settings:
    """重新加载配置（从环境），可用于热更新场景。"""
    global _SETTINGS
    _SETTINGS = None
    return get_settings()