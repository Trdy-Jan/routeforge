"""配置方案（Profile）中间模型。"""

from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field, field_validator, model_validator

BUILTIN_TARGETS: frozenset[str] = frozenset({"DIRECT", "REJECT"})

GroupType = Literal["select", "url-test", "fallback", "load-balance"]
LoadBalanceStrategy = Literal["consistent-hashing", "round-robin", "sticky-sessions"]
RuleType = Literal[
    "DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "DOMAIN-REGEX", "DOMAIN-WILDCARD",
    "IP-CIDR", "IP-CIDR6", "SRC-IP-CIDR", "IP-ASN", "DST-PORT", "NETWORK",
    "GEOSITE", "GEOIP", "PROCESS-NAME", "RULE-SET",
    "AND", "OR", "NOT", "MATCH",
]
# 这些类型的规则可填多个值（values），渲染时按值展开为多行；其余类型只用单值 value。
MULTI_VALUE_RULE_TYPES: frozenset[str] = frozenset({
    "DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "DOMAIN-REGEX", "DOMAIN-WILDCARD",
    "IP-CIDR", "IP-CIDR6", "SRC-IP-CIDR", "IP-ASN", "DST-PORT", "PROCESS-NAME",
})
# 逻辑组合规则的值本身包含逗号与括号，如 ((DOMAIN,a.com),(NETWORK,UDP))
LOGIC_RULE_TYPES: frozenset[str] = frozenset({"AND", "OR", "NOT"})

LogLevel = Literal["silent", "error", "warning", "info", "debug"]
FindProcessMode = Literal["always", "strict", "off"]
DnsEnhancedMode = Literal["fake-ip", "redir-host"]
TunStack = Literal["system", "gvisor", "mixed"]

DEFAULT_DNS_DEFAULT_NAMESERVER: tuple[str, ...] = ("223.5.5.5", "119.29.29.29")
DEFAULT_DNS_NAMESERVER: tuple[str, ...] = ("https://doh.pub/dns-query", "https://dns.alidns.com/dns-query")
DEFAULT_DNS_PROXY_SERVER_NAMESERVER: tuple[str, ...] = (
    "https://doh.pub/dns-query",
    "https://dns.alidns.com/dns-query",
)
DEFAULT_DNS_FAKE_IP_FILTER: tuple[str, ...] = (
    "*.lan",
    "*.local",
    "+.msftconnecttest.com",
    "+.msftncsi.com",
    "localhost.ptlogin2.qq.com",
)


class DnsConfig(BaseModel):
    enable: bool = True
    enhanced_mode: DnsEnhancedMode = "fake-ip"
    fake_ip_range: str = "198.18.0.1/16"
    default_nameserver: list[str] = Field(default_factory=lambda: list(DEFAULT_DNS_DEFAULT_NAMESERVER))
    nameserver: list[str] = Field(default_factory=lambda: list(DEFAULT_DNS_NAMESERVER))
    proxy_server_nameserver: list[str] = Field(default_factory=lambda: list(DEFAULT_DNS_PROXY_SERVER_NAMESERVER))
    direct_nameserver: list[str] = Field(default_factory=list)
    nameserver_policy: dict[str, str | list[str]] = Field(default_factory=dict)
    respect_rules: bool | None = None
    fake_ip_filter: list[str] = Field(default_factory=lambda: list(DEFAULT_DNS_FAKE_IP_FILTER))


class SnifferConfig(BaseModel):
    enable: bool = False
    parse_pure_ip: bool = True
    force_dns_mapping: bool = True
    override_destination: bool = False
    sniff_http: bool = True
    sniff_tls: bool = True
    sniff_quic: bool = False
    skip_domain: list[str] = Field(default_factory=list)


class TunConfig(BaseModel):
    enable: bool = False
    stack: TunStack = "mixed"
    auto_route: bool = True
    auto_detect_interface: bool = True
    dns_hijack: list[str] = Field(default_factory=lambda: ["any:53"])
    strict_route: bool = False
    mtu: int | None = None


class NodeRef(BaseModel):
    kind: Literal["node"] = "node"
    node_id: int


class GroupRef(BaseModel):
    kind: Literal["group"] = "group"
    name: str


class Builtin(BaseModel):
    kind: Literal["builtin"] = "builtin"
    name: Literal["DIRECT", "REJECT"]


class Filter(BaseModel):
    """按节点源与名称正则动态匹配节点；source_id 为 None 表示所有源。"""

    kind: Literal["filter"] = "filter"
    source_id: int | None = None
    name_regex: str = ""
    exclude_regex: str | None = None


Member = Annotated[Union[NodeRef, GroupRef, Builtin, Filter], Field(discriminator="kind")]


class ProxyGroup(BaseModel):
    name: str
    type: GroupType = "select"
    members: list[Member] = []
    url: str = "https://www.gstatic.com/generate_204"
    interval: int = 300
    tolerance: int = 50
    strategy: LoadBalanceStrategy = "consistent-hashing"
    timeout: int | None = None
    lazy: bool | None = None
    hidden: bool | None = None
    icon: str | None = None
    disable_udp: bool | None = None
    max_failed_times: int | None = None


class Rule(BaseModel):
    type: RuleType
    value: str = ""
    values: list[str] = []
    target: str
    no_resolve: bool = False

    @model_validator(mode="after")
    def _normalize_values(self) -> "Rule":
        if self.type in MULTI_VALUE_RULE_TYPES:
            if self.value and not self.values:  # 兼容旧数据：单值迁移到 values
                self.values = [self.value]
            self.value = ""
        else:
            self.values = []
        return self

    def items(self) -> list[str]:
        """这条规则的全部匹配值（MATCH 为空列表）。"""
        if self.type == "MATCH":
            return []
        return list(self.values) if self.type in MULTI_VALUE_RULE_TYPES else [self.value]


class RuleProvider(BaseModel):
    name: str
    type: Literal["http", "inline"] = "http"
    behavior: Literal["domain", "ipcidr", "classical"]
    format: Literal["yaml", "text", "mrs"] = "yaml"
    url: str = ""
    interval: int = 86400
    payload: list[str] = Field(default_factory=list)
    proxy: str | None = None


class Chain(BaseModel):
    """落地节点 node 在本方案中经由 via（分组或节点）出站。"""

    node: NodeRef
    via: Annotated[Union[GroupRef, NodeRef], Field(discriminator="kind")]


class Profile(BaseModel):
    name: str
    groups: list[ProxyGroup] = []
    rules: list[Rule] = []
    rule_providers: list[RuleProvider] = []
    chains: list[Chain] = []
    use_jsdelivr: bool = False
    prune_unused_providers: bool = True
    hy2_up: str | None = Field(default=None, max_length=50)
    hy2_down: str | None = Field(default=None, max_length=50)
    hy2_hop_interval: int | None = Field(default=30, ge=1)
    mixed_port: int = Field(default=7890, ge=0, le=65535)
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

    @field_validator("hy2_up", "hy2_down", mode="before")
    @classmethod
    def _normalize_hy2_bandwidth(cls, v):
        if v is None:
            return None
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            v = str(v)
        if isinstance(v, str):
            s = v.strip()
            return s or None
        return v

    @field_validator("hy2_hop_interval", mode="before")
    @classmethod
    def _normalize_hy2_hop_interval(cls, v):
        if v is None or v == "":
            return None
        if isinstance(v, bool):
            raise ValueError("无效的 hop-interval")
        return v
