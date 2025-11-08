from typing import Optional, Tuple
from .settings import get_settings

# 保持原有接口不变，将实现委托给集中配置模块 settings

def get_network() -> str:
    return get_settings().network


def get_pay_to_address() -> str:
    return get_settings().pay_to_address


def get_cdp_api_key() -> Tuple[str, str]:
    s = get_settings()
    return s.cdp_api_key_id, s.cdp_api_key_secret


def get_facilitator_url() -> Optional[str]:
    return get_settings().facilitator_url


def get_mysql_config() -> Tuple[Optional[str], int, Optional[str], Optional[str], Optional[str]]:
    s = get_settings()
    return s.mysql_host, s.mysql_port, s.mysql_user, s.mysql_password, s.mysql_database


def is_production_env() -> bool:
    return get_settings().is_production


def get_error_detail_mode() -> bool:
    return get_settings().debug_errors