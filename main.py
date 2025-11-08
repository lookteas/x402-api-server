import os
from typing import Any, Dict
from datetime import datetime, timezone
from contextlib import asynccontextmanager
from db.mysql_async import init_db, close_db, insert_x402_data
from db.redis_async import init_redis, close_redis
from config.settings import get_settings
from fastapi import FastAPI, Request
from middleware.x402_verify_guard import require_payment_with_verify_guard, build_debug_payload
from middleware.payment_capture import (
    register_payment_capture_middleware,
    get_last_payment_info,
    get_last_payment_error,
)
from fastapi.middleware.cors import CORSMiddleware

# 应用生命周期管理，初始化数据库连接池，在应用启动时初始化，在应用关闭时关闭数据库连接池
@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    await init_redis()
    try:
        yield
    finally:
        await close_db()
        await close_redis()

app = FastAPI(lifespan=lifespan)


# 配置 CORS 中间件，允许所有来源、所有方法、所有头信息，暴露 x-payment-response 头
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r".*",
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["x-payment-response"],
    allow_credentials=True,
)

# 统一集中读取配置
SETTINGS = get_settings()
NETWORK = SETTINGS.network
ADDRESS = SETTINGS.pay_to_address
facilitator_config = SETTINGS.facilitator_config
PAYWALL_CONFIG = SETTINGS.paywall_config


"""
中间件执行顺序说明（确保捕获到结算后的响应头）：
1) 先注册 payment_capture，使其作为“外层”中间件；
2) 再注册 require_payment_with_verify_guard（按各路由），作为“内层”中间件；
   这样在内层完成 settle 并设置 X-PAYMENT-RESPONSE 之后，外层才能读取到该响应头。
"""

# 外层：注册支付响应捕获中间件（组件化实现）
register_payment_capture_middleware(app)

# 内层：为各付费路由注册验证与结算中间件
for cfg in SETTINGS.paywall_routes:
    app.middleware("http")(
        require_payment_with_verify_guard(
            price=cfg["price"],
            pay_to_address=ADDRESS,
            path=cfg["path"],
            max_deadline_seconds=300,
            network=NETWORK,
            facilitator_config=facilitator_config,
            paywall_config=PAYWALL_CONFIG,
            custom_paywall_html=cfg.get("custom_paywall_html"),
        )
    )


## http请求接口及返回值，
async def _mint_handler() -> Dict[str, Any]:
    return {
        "report": {
            "mint": "success",
            "tx_hash_token": "yes",
            "payload": "good",
            "status": 1,
        }
    }

# 用单一处理函数覆盖三个路由，减少重复
for p in SETTINGS.mint_routes:
    app.add_api_route(p, _mint_handler, methods=["GET", "POST"])


@app.api_route("/premium/mint", methods=["GET", "POST"])
async def get_premium_content() -> Dict[str, Any]:
    return {
        "content": "This is premium mint",
    }


# 统一调试路由处理：debug 输出所有信息
@app.api_route("/debug-mint", methods=["GET", "POST"])
async def debug(request: Request) -> Dict[str, Any]:
    body_bytes = await request.body()
    try:
        json_body = await request.json()
    except Exception:
        json_body = None
    body_text = body_bytes[:8192].decode("utf-8", errors="replace") if body_bytes else ""
    return build_debug_payload(request, body_bytes, json_body, body_text, NETWORK, ADDRESS, facilitator_config)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host="127.0.0.1",
        port=3001,
        # 启用代理头解析
        proxy_headers=True,          # ← 解析 X-Forwarded-* 头
        forwarded_allow_ips="*",     # ← 允许所有 IP 作为代理（生产环境建议设为 "127.0.0.1"）
        log_level="info"             # ← 启用 Uvicorn 日志（默认是 "info"）
    )