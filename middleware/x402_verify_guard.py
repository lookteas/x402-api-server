import base64
import asyncio
import os
import random
import json
import logging
from datetime import datetime, timezone
from typing import Any, Callable, Optional, Dict, get_args, cast

from fastapi import Request
from fastapi.responses import JSONResponse, HTMLResponse
from pydantic import validate_call, ValidationError

from x402.common import (
    process_price_to_atomic_amount,
    x402_VERSION,
    find_matching_payment_requirements,
)
from x402.encoding import safe_base64_decode
from x402.facilitator import FacilitatorClient, FacilitatorConfig
from x402.path import path_is_match
from x402.paywall import is_browser_request, get_paywall_html, inject_payment_data
from x402.types import (
    PaymentPayload,
    PaymentRequirements,
    Price,
    x402PaymentRequiredResponse,
    PaywallConfig,
    SupportedNetworks,
    HTTPInputSchema,
)
from config.config import get_network, get_error_detail_mode
from db.mysql_async import insert_x402_data
from db.redis_async import publish_tx_hash
from middleware.payment_capture import (
    get_last_payment_info,
    get_last_payment_error,
    set_last_payment_info,
)

logger = logging.getLogger(__name__)

# 记录最近一次结算成功的原始返回（独立于捕获解析链路）
_LAST_SETTLE_RAW: Dict[str, Any] | None = None

# x402 请求在 verify 处增加异常捕获，网络故障时返回 402
# 调用 facilitator.verify 验证支付
# 如果验证成功，将支付要求存储在 request.state.payment_details 中
# 如果验证失败，返回 402 响应
# 如果响应不是 2xx，不进行结算
# 如果响应是 2xx，调用 facilitator.settle 结算支付
# 如果结算成功，返回 200 响应
# 如果结算失败，返回 402 响应
@validate_call
def require_payment_with_verify_guard(
    price: Price,
    pay_to_address: str,
    path: str | list[str] = "*",
    description: str = "",
    mime_type: str = "",
    max_deadline_seconds: int = 60,
    input_schema: Optional[HTTPInputSchema] = None,
    output_schema: Optional[Any] = None,
    discoverable: Optional[bool] = True,
    facilitator_config: Optional[FacilitatorConfig] = None,
    network: Optional[str] = None,
    resource: Optional[str] = None,
    paywall_config: Optional[PaywallConfig] = None,
    custom_paywall_html: Optional[str] = None,
):
    """与 x402 原版一致，但在 verify 处增加异常捕获，网络故障时返回 402。"""

    # 验证网络
    resolved_network = network or get_network()
    supported_networks = get_args(SupportedNetworks)
    if resolved_network not in supported_networks:
        raise ValueError(
            f"Unsupported network: {resolved_network}. Must be one of: {supported_networks}"
        )

    try:
        max_amount_required, asset_address, eip712_domain = (
            process_price_to_atomic_amount(price, resolved_network)
        )
    except Exception as e:
        raise ValueError(f"Invalid price: {price}. Error: {e}")

    facilitator = FacilitatorClient(facilitator_config)

    async def middleware(request: Request, call_next: Callable):
        start_timestamp = int(datetime.now(timezone.utc).timestamp())
        # 跳过非匹配路径的请求
        if not path_is_match(path, request.url.path):
            return await call_next(request)

        # 从请求中获取资源 URL（如果未显式提供）
        resource_url = resource or str(request.url)

        # 构造支付详情
        payment_requirements = [
            PaymentRequirements(
                scheme="exact",
                network=cast(SupportedNetworks, resolved_network),
                asset=asset_address,
                max_amount_required=max_amount_required,
                resource=resource_url,
                description=description,
                mime_type=mime_type,
                pay_to=pay_to_address,
                max_timeout_seconds=max_deadline_seconds,
                # TODO: 移除 discoverable 参数，默认值为 True
                output_schema={
                    "input": {
                        "type": "http",
                        "method": request.method.upper(),
                        "discoverable": discoverable if discoverable is not None else True,
                        **(input_schema.model_dump() if input_schema else {}),
                    },
                    "output": output_schema,
                },
                extra=eip712_domain,
            )
        ]

        # 构造 402 响应
        def x402_response(error: str):
            """Create a 402 response with payment requirements."""
            request_headers = dict(request.headers)
            status_code = 402

            # 如果是浏览器请求，返回 HTML 响应
            if is_browser_request(request_headers):
                if custom_paywall_html:
                    # 对自定义 HTML 注入 window.x402 配置脚本，保持与默认模板一致的行为
                    html_content = inject_payment_data(
                        custom_paywall_html, error, payment_requirements, paywall_config
                    )
                else:
                    html_content = get_paywall_html(
                        error, payment_requirements, paywall_config
                    )
                headers = {"Content-Type": "text/html; charset=utf-8"}

                return HTMLResponse(
                    content=html_content,
                    status_code=status_code,
                    headers=headers,
                )
            else:
                # 非浏览器请求，返回 JSON 响应
                response_data = x402PaymentRequiredResponse(
                    x402_version=x402_VERSION,
                    accepts=payment_requirements,
                    error=error,
                ).model_dump(by_alias=True)
                headers = {"Content-Type": "application/json"}

                return JSONResponse(
                    content=response_data,
                    status_code=status_code,
                    headers=headers,
                )

        def server_error_response(error: str):
            """Create a 500 response for server-side errors during verify/settle."""
            headers = {"Content-Type": "application/json"}
            return JSONResponse(
                content={"error": error},
                status_code=500,
                headers=headers,
            )

        # 从请求头中获取 X-PAYMENT 头
        payment_header = request.headers.get("X-PAYMENT", "")

        if payment_header == "":
            return x402_response("No X-PAYMENT header provided")

        # 解析 X-PAYMENT 头
        try:
            payment_dict = json.loads(safe_base64_decode(payment_header))
            payment = PaymentPayload(**payment_dict)
        except Exception as e:
            logger.warning(
                f"Invalid payment header format from {request.client.host if request.client else 'unknown'}: {str(e)}"
            )
            return x402_response("Invalid payment header format")

        # 查找匹配的支付要求
        selected_payment_requirements = find_matching_payment_requirements(
            payment_requirements, payment
        )

        if not selected_payment_requirements:
            return x402_response("No matching payment requirements found")

        # 调用 facilitator.verify 验证支付
        try:
            verify_response = await facilitator.verify(
                payment, selected_payment_requirements
            )
        except Exception as e:
            logger.warning(f"Verify failed due to exception: {e}")
            # 返回 500，便于前后端统一处理错误
            if get_error_detail_mode():
                corr_id = None
                err_type = None
                try:
                    if isinstance(e, ValidationError):
                        for err in e.errors():
                            input_val = err.get("input")
                            if isinstance(input_val, dict):
                                corr_id = input_val.get("correlationId") or input_val.get("correlation_id")
                                err_type = input_val.get("type") or input_val.get("error") or input_val.get("code")
                                break
                except Exception:
                    pass
                if corr_id or err_type:
                    parts = []
                    if err_type:
                        parts.append(f"type={err_type}")
                    if corr_id:
                        parts.append(f"correlationId={corr_id}")
                    extra = ", ".join(parts)
                    return server_error_response(f"Verify failed: upstream error ({extra})")
                return server_error_response(f"Verify failed: {e}")
            return server_error_response("Verify failed: service unavailable")

        if not verify_response.is_valid:
            error_reason = verify_response.invalid_reason or "Unknown error"
            return x402_response(f"Invalid payment: {error_reason}")

        request.state.payment_details = selected_payment_requirements
        request.state.verify_response = verify_response

        # 继续处理请求
        response = await call_next(request)

        # 如果响应不是 2xx，不进行结算
        if response.status_code < 200 or response.status_code >= 300:
            return response

        # 调用 facilitator.settle 结算支付
        try:
            settle_response = await facilitator.settle(payment, selected_payment_requirements)

            # 数据库写入逻辑
            try:
                end_timestamp = int(datetime.now(timezone.utc).timestamp())

                # 从 settle_response 获取交易确认信息 (如 tx_hash, from_address)
                tx_hash_for_db = getattr(settle_response, "transaction", "")
                from_address = getattr(settle_response, "from_address", None) or getattr(settle_response, "payer", "")
                status = getattr(settle_response, "status", 1)
                token_status = getattr(settle_response, "token_status", 0)

                # 从原始 payment 对象获取支付详情 (修复 amount=0 和 signature 为空的问题)
                # 正确的数据结构：payment.payload.authorization.value 包含金额
                amount = int(getattr(payment.payload.authorization, "value", "0")) if hasattr(payment.payload.authorization, "value") else 0
                signature = getattr(payment.payload, "signature", "")
                sign_json = payment.payload.model_dump() if hasattr(payment.payload, "model_dump") else {}
                
                # 保持 to_address 和 mint 的现有逻辑
                to_address = getattr(settle_response, "to_address", pay_to_address)
                mint = request.url.path.lstrip("/")

                record = {
                    "from_address": from_address,
                    "amount": amount,  # 关键修复：移除 str() 转换，确保 amount 以 bigint 类型写入数据库
                    "to_address": to_address,
                    "signature": signature,
                    "sign_json": json.dumps(sign_json, default=str),
                    "status": status,
                    "token_status": token_status,
                    "txh_hash": tx_hash_for_db,
                    "mint": mint,
                    "start_time": start_timestamp,
                    "end_time": end_timestamp,
                }
                await insert_x402_data(record)

                payment_info = {
                    "from_address": from_address,
                    "amount": str(amount),
                    "to_address": to_address,
                    "tx_hash": tx_hash_for_db,
                    "mint": mint,
                }
                set_last_payment_info(payment_info)

                global _LAST_SETTLE_RAW
                _LAST_SETTLE_RAW = settle_response.model_dump() if hasattr(settle_response, "model_dump") else vars(settle_response)

                # 将交易哈希发布到 Redis 频道（不影响主流程）
                try:
                    if tx_hash_for_db:
                        await publish_tx_hash(tx_hash_for_db)
                except Exception as pub_e:
                    logger.error(f"Publish tx hash failed: {pub_e}")

            except Exception as db_e:
                logger.error(f"Failed to write payment data to DB: {db_e}")

        except Exception as e:
            # 结算失败，记录日志但不阻塞响应
            logger.error(f"Payment settlement failed: {e}")

        return response

    return middleware


# 调试路由辅助函数：构建一致的 /debug 输出格式
def build_debug_payload(
    request: Request,
    body_bytes: bytes | None,
    json_body: Dict[str, Any] | None,
    body_text: str,
    network: str,
    address: str,
    facilitator_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    return {
        "method": request.method,
        "path": request.url.path,
        "query": dict(request.query_params),
        "url": str(request.url),
        "headers": dict(request.headers),
        "client": request.client.host if request.client else None,
        "json": json_body,
        "body_text": body_text,
        "body_length": len(body_bytes) if body_bytes else 0,
        "env": {
            "HTTP_PROXY": os.getenv("HTTP_PROXY"),
            "HTTPS_PROXY": os.getenv("HTTPS_PROXY"),
            "NO_PROXY": os.getenv("NO_PROXY"),
            "ENV": os.getenv("ENV"),
            "DEBUG_ERRORS": os.getenv("DEBUG_ERRORS"),
        },
        "config": {
            "network": network,
            "facilitator_url": (facilitator_config or {}).get("url") if isinstance(facilitator_config, dict) else None,
        },
        "status": {
            "network": network,
            "address": address,
            "last_payment": get_last_payment_info(),
            "last_error": get_last_payment_error(),
            "last_settle_raw": _LAST_SETTLE_RAW,
        },
    }