"""统一的配置包入口。

- 建议模块：
  - config.settings: 集中读取与聚合配置（单例）
  - config.config: 兼容旧接口函数，委托 settings
  - config.config_routes: 路由路径与策略
  - config.config_paywall: 付费页配置生成
"""