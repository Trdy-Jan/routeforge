"""配置方案（Profile）中间模型。"""

from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field, field_validator, model_validator

BUILTIN_TARGETS: frozenset[str] = frozenset({"DIRECT", "REJECT"})

GroupType = Literal["select", "url-test", "fallback", "load-balance"]
LoadBalanceStrategy = Literal["consistent-hashing", "round-robin", "sticky-sessions"]
RuleType = Literal[
    "DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "IP-CIDR", "IP-CIDR6",
    "GEOSITE", "GEOIP", "PROCESS-NAME", "RULE-SET", "MATCH",
]
# 这些类型的规则可填多个值（values），渲染时按值展开为多行；其余类型只用单值 value。
MULTI_VALUE_RULE_TYPES: frozenset[str] = frozenset(
    {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "IP-CIDR", "IP-CIDR6", "PROCESS-NAME"}
)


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
    behavior: Literal["domain", "ipcidr", "classical"]
    format: Literal["yaml", "text", "mrs"] = "yaml"
    url: str
    interval: int = 86400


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
    hy2_up: str | None = Field(default=None, max_length=50)
    hy2_down: str | None = Field(default=None, max_length=50)
    hy2_hop_interval: int | None = Field(default=30, ge=1)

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
