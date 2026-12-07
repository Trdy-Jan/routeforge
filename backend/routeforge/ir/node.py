"""节点中间模型（IR）。所有输入格式解析到这里，所有渲染器从这里输出。"""

from typing import Annotated, Literal, Union

import re

from pydantic import BaseModel, Field, TypeAdapter, field_validator, model_validator


class Reality(BaseModel):
    public_key: str
    short_id: str = ""


class TLSOptions(BaseModel):
    sni: str | None = None
    alpn: list[str] = []
    insecure: bool = False
    fingerprint: str | None = None
    reality: Reality | None = None


class Transport(BaseModel):
    """非 tcp 传输层；tcp 用 Node.transport = None 表示。"""

    type: Literal["ws", "grpc", "h2", "httpupgrade"]
    path: str | None = None
    host: str | None = None
    service_name: str | None = None


class NodeBase(BaseModel):
    name: str
    server: str
    port: int = Field(ge=1, le=65535)
    udp: bool = True
    tls: TLSOptions | None = None
    transport: Transport | None = None
    # 仅由 resolver 写入：本节点经由哪个分组 / 节点（最终名称）出站
    via: str | None = None
    extra: dict = {}


class SSNode(NodeBase):
    type: Literal["ss"] = "ss"
    cipher: str
    password: str
    plugin: Literal["obfs", "v2ray-plugin"] | None = None
    plugin_opts: dict[str, str | bool] = {}


class VmessNode(NodeBase):
    type: Literal["vmess"] = "vmess"
    uuid: str
    alter_id: int = 0
    cipher: str = "auto"


class VlessNode(NodeBase):
    type: Literal["vless"] = "vless"
    uuid: str
    flow: str | None = None


class TrojanNode(NodeBase):
    type: Literal["trojan"] = "trojan"
    password: str
    tls: TLSOptions | None = Field(default_factory=TLSOptions)


class Hysteria2Node(NodeBase):
    type: Literal["hysteria2"] = "hysteria2"
    password: str
    ports: str | None = None
    obfs: str | None = None
    obfs_password: str | None = None
    up: str | None = None
    down: str | None = None
    hop_interval: int | None = Field(default=None, ge=1)
    tls: TLSOptions | None = Field(default_factory=TLSOptions)

    @field_validator("ports", mode="before")
    @classmethod
    def _normalize_ports(cls, v):
        if v is None:
            return None
        if isinstance(v, int) and not isinstance(v, bool):
            v = str(v)
        if isinstance(v, str):
            s = v.strip()
            return s or None
        return v


class TuicNode(NodeBase):
    type: Literal["tuic"] = "tuic"
    uuid: str
    password: str
    congestion_control: str | None = None
    tls: TLSOptions | None = Field(default_factory=TLSOptions)


_PORT_RANGE = re.compile(r"^(\d+)-(\d+)$")


def port_range_bounds(value: str) -> tuple[int, int]:
    m = _PORT_RANGE.fullmatch(value)
    if not m:
        raise ValueError(f"无效的端口区间：{value}")
    start, end = int(m[1]), int(m[2])
    if not 1 <= start <= end <= 65535:
        raise ValueError(f"无效的端口区间：{value}")
    return start, end


class MieruNode(NodeBase):
    type: Literal["mieru"] = "mieru"
    username: str
    password: str
    protocol: Literal["TCP", "UDP"]
    # 有区间时 port 为区间起始端口，输出时只写 port-range
    port_range: str | None = None
    multiplexing: str | None = None
    handshake_mode: str | None = None
    traffic_pattern: str | None = None

    @field_validator("protocol", mode="before")
    @classmethod
    def _upper_protocol(cls, v):
        return v.upper() if isinstance(v, str) else v

    @field_validator("port_range")
    @classmethod
    def _check_range(cls, v: str | None) -> str | None:
        if v is not None:
            port_range_bounds(v)
        return v

    @model_validator(mode="after")
    def _port_from_range(self) -> "MieruNode":
        if self.port_range is not None:
            start = port_range_bounds(self.port_range)[0]
            if self.port != start:
                object.__setattr__(self, "port", start)
        return self


class SnellNode(NodeBase):
    type: Literal["snell"] = "snell"
    psk: str = Field(min_length=1)
    version: int | None = Field(default=None, ge=1, le=6)
    reuse: bool | None = None
    obfs_opts: dict = {}

    @field_validator("version", mode="before")
    @classmethod
    def _parse_version(cls, v):
        if isinstance(v, bool):
            raise ValueError("无效的 snell version")
        if isinstance(v, str):
            s = v.strip().removeprefix("v").removeprefix("V")
            if not s.isdigit():
                raise ValueError(f"无效的 snell version：{v}")
            return int(s)
        return v


Node = Annotated[
    Union[SSNode, VmessNode, VlessNode, TrojanNode, Hysteria2Node, TuicNode, MieruNode, SnellNode],
    Field(discriminator="type"),
]

NodeAdapter: TypeAdapter[Node] = TypeAdapter(Node)
