from typing import Any, Dict, List, TypedDict, Optional
from decimal import Decimal

from templates.paywall_custom import CUSTOM_PAYWALL_HTML
from templates.branding import BRANDING
from .config_routes import ROUTE_PATHS, MINT_KEYS, ROUTE_POLICY


class MatchRule(TypedDict, total=False):
    type: str  # "exact" | "prefix" | "regex"
    value: str


class PaywallRoute(TypedDict, total=False):
    path: str
    price: str  # 保留用于展示/兼容
    amount: Decimal  # 结构化金额，便于计算与校验
    currency: str  # 例如 "USD"
    custom_paywall_html: str
    match: MatchRule  # 更明确的匹配语义（推荐）


def normalize_path(path: str) -> str:
    """统一路径格式，去除尾斜杠（除根路径）。"""
    if not path:
        return path
    return path if path == "/" else path.rstrip("/")


def build_paywall_routes() -> List[PaywallRoute]:
    """根据路由配置自动生成付费配置，减少重复维护。"""
    routes: List[PaywallRoute] = []

    # 为所有 MINT 路由应用其在路由配置中定义的策略
    for key in MINT_KEYS:
        path = ROUTE_PATHS[key]
        pol = ROUTE_POLICY.get(key, {})
        base: PaywallRoute = {
            "path": path,
            "price": pol.get("price", "$0.1"),
            "amount": pol.get("amount", Decimal("0.1")),
            "currency": pol.get("currency", "USD"),
        }
        # 默认使用自定义付费页模板 CUSTOM_PAYWALL_HTML（可被路由策略覆盖）
        c_html = pol.get("custom_paywall_html", CUSTOM_PAYWALL_HTML)
        if c_html:
            base["custom_paywall_html"] = c_html
        routes.append(base)

    # premium 前缀路由：使用明确的前缀匹配语义
    pol_premium = ROUTE_POLICY.get("PREMIUM_PREFIX", {})
    premium_html = pol_premium.get("custom_paywall_html", CUSTOM_PAYWALL_HTML)
    routes.append(
        {
            "path": f"{ROUTE_PATHS['PREMIUM_PREFIX']}*",
            "price": pol_premium.get("price", "$0.01"),
            "amount": pol_premium.get("amount", Decimal("0.01")),
            "currency": pol_premium.get("currency", "USD"),
            "custom_paywall_html": premium_html,
            "match": {"type": "prefix", "value": ROUTE_PATHS["PREMIUM_PREFIX"]},
        }
    )

    return routes


# 统一定义需要支付保护的路由与价格（自动生成）
PAYWALL_ROUTES: List[PaywallRoute] = build_paywall_routes()


def build_paywall_index(paywall_routes: List[PaywallRoute]) -> Dict[str, PaywallRoute]:
    """为精确路径构建索引，加速查找并便于重复检测。忽略通配符及前缀/正则规则。"""
    index: Dict[str, PaywallRoute] = {}
    for r in paywall_routes:
        m = r.get("match")
        if m and m.get("type") and m.get("type") != "exact":
            continue
        p = normalize_path(r["path"])
        if "*" in p:
            continue
        index[p] = r
    return index


# 供其他模块按需使用
PAYWALL_INDEX: Dict[str, PaywallRoute] = build_paywall_index(PAYWALL_ROUTES)


def get_paywall_config(client_key_id: str) -> Dict[str, Any]:
    """根据客户端 Key 生成前端付费页的配置。

    返回示例：
    {
        "cdp_client_key": "<public-key-id>",
        "app_name": "x402-mainnet"
    }
    """
    return {
        "cdp_client_key": client_key_id,
        "app_name": BRANDING.get("app_name", "x402-mainnet"),
        # 增补结构化配置字段，便于前端定制与兼容演进
        "currency": "USD",
        "schema_version": 1,
    }