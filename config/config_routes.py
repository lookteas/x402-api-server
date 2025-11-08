"""集中管理应用的路由路径集合与策略，避免在 main.py 等处硬编码重复。

按需扩展新的路由组，例如 PREMIUM_ROUTES、PUBLIC_ROUTES 等。

注意：路径统一不带尾斜杠（例如使用 "/mint" 而非 "/mint/"），如果需要兼容两者，
请在应用层开启或明确关闭重定向策略，以避免行为不一致。

单一来源：所有路径在此文件维护，其他配置通过引用这里的路径常量来生成，避免重复维护。
"""

from typing import TypedDict, Dict
from decimal import Decimal
from templates.paywall_custom import CUSTOM_PAYWALL_HTML


class RoutePolicy(TypedDict, total=False):
    price: str            # 文案展示/兼容用，例如 "$1"
    amount: Decimal       # 结构化金额（计算/校验用）
    currency: str         # 例如 "USD"
    custom_paywall_html: str  # 可选的自定义付费页模板


# 路径常量字典：统一维护（修改这里即可全局生效）
ROUTE_PATHS: dict[str, str] = {
    "MINT": "/mint",
    "MINT1": "/mint1",
    "MINT10": "/mint10",
    # 前缀路径用于匹配整段区域（非具体路由，如/premium/mint等）
    "PREMIUM_PREFIX": "/premium/",
}

# Mint 路由集合：统一由此处维护，改为不可变结构，降低运行期被改动风险
MINT_ROUTES: tuple[str, ...] = (
    ROUTE_PATHS["MINT"],
    ROUTE_PATHS["MINT1"],
    ROUTE_PATHS["MINT10"],
)

# 生成付费配置所需的键集合（统一来源）
MINT_KEYS: tuple[str, ...] = (
    "MINT",
    "MINT1",
    "MINT10",
)

# 每条路由的价格与模板策略（统一在路由配置维护）
ROUTE_POLICY: Dict[str, RoutePolicy] = {
    # 例如：/mint 支付 $0.1
    "MINT": {
        "price": "$0.1",
        "amount": Decimal("0.1"),
        "currency": "USD",
    },
    # /mint1 支付 $1
    "MINT1": {
        "price": "$1",
        "amount": Decimal("1"),
        "currency": "USD",
    },
    # /mint10 支付 $10，并使用自定义付费页模板
    "MINT10": {
        "price": "$10",
        "amount": Decimal("10"),
        "currency": "USD",
        "custom_paywall_html": CUSTOM_PAYWALL_HTML,
    },
    # premium 前缀区域策略（用于前缀匹配）
    "PREMIUM_PREFIX": {
        "price": "$0.01",
        "amount": Decimal("0.01"),
        "currency": "USD",
    },
}