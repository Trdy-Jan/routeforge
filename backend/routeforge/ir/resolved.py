"""resolver 输出、渲染器输入：所有引用已展开为最终名称。"""

from pydantic import BaseModel

from routeforge.ir.node import Node
from routeforge.ir.profile import (
    DnsConfig,
    FindProcessMode,
    GroupType,
    LoadBalanceStrategy,
    LogLevel,
    Rule,
    RuleProvider,
    SnifferConfig,
    TunConfig,
)


class ResolvedGroup(BaseModel):
    name: str
    type: GroupType
    members: list[str]  # 节点最终名称 / 分组名 / DIRECT / REJECT
    url: str
    interval: int
    tolerance: int
    strategy: LoadBalanceStrategy = "consistent-hashing"
    timeout: int | None = None
    lazy: bool | None = None
    hidden: bool | None = None
    icon: str | None = None
    disable_udp: bool | None = None
    max_failed_times: int | None = None


class ResolvedProfile(BaseModel):
    name: str
    proxies: list[Node]
    groups: list[ResolvedGroup]
    rules: list[Rule]
    rule_providers: list[RuleProvider]
    source_ids: list[int]  # 本方案实际用到的节点源，升序
    use_jsdelivr: bool = False
    prune_unused_providers: bool = True
    mixed_port: int = 7890
    allow_lan: bool = False
    log_level: LogLevel = "info"
    ipv6: bool = False
    unified_delay: bool | None = None
    tcp_concurrent: bool | None = None
    find_process_mode: FindProcessMode | None = None
    global_client_fingerprint: str | None = None
    profile_store_selected: bool | None = None
    profile_store_fake_ip: bool | None = None
    dns: DnsConfig | None = None
    sniffer: SnifferConfig | None = None
    tun: TunConfig | None = None
    custom_yaml: str = ""
