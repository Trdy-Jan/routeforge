"""Mihomo（Clash Meta）YAML 渲染器。"""

import copy
import re
from urllib.parse import quote

import yaml

from routeforge.ir.profile import Rule, RuleProvider
from routeforge.ir.resolved import ResolvedProfile
from routeforge.parsers.clash_proxy import to_clash
from routeforge.parsers.errors import UnsupportedNode
from routeforge.renderers.base import RenderResult

BASE_CONFIG: dict = {
    "mixed-port": 7890,
    "allow-lan": False,
    "mode": "rule",
    "log-level": "info",
    "ipv6": False,
    "dns": {
        "enable": True,
        "enhanced-mode": "fake-ip",
        "fake-ip-range": "198.18.0.1/16",
        "default-nameserver": ["223.5.5.5", "119.29.29.29"],
        "nameserver": ["https://doh.pub/dns-query", "https://dns.alidns.com/dns-query"],
        "proxy-server-nameserver": ["https://doh.pub/dns-query", "https://dns.alidns.com/dns-query"],
        "fake-ip-filter": [
            "*.lan",
            "*.local",
            "+.msftconnecttest.com",
            "+.msftncsi.com",
            "localhost.ptlogin2.qq.com",
        ],
    },
}

_PROVIDER_EXT = {"yaml": "yaml", "text": "list", "mrs": "mrs"}

GEOSITE_MRS_BASE = "https://github.com/MetaCubeX/meta-rules-dat/raw/meta/geo/geosite"

_GITHUB_RAW_RE = re.compile(
    r"^https?://(?:github\.com/(?P<owner1>[^/]+)/(?P<repo1>[^/]+)/(?:raw|blob)/(?:refs/heads/)?(?P<branch1>[^/]+)/(?P<path1>.+)"
    r"|raw\.githubusercontent\.com/(?P<owner2>[^/]+)/(?P<repo2>[^/]+)/(?:refs/heads/)?(?P<branch2>[^/]+)/(?P<path2>.+))$"
)
_JSDELIVR_RE = re.compile(
    r"^https?://cdn\.jsdelivr\.net/gh/(?P<owner>[^/]+)/(?P<repo>[^/@]+)@(?P<branch>[^/]+)/(?P<path>.+)$"
)


def to_jsdelivr_url(url: str) -> str:
    """将 GitHub raw / blob 链接转换为 jsDelivr CDN 链接；非 GitHub 链接原样返回。"""
    m = _GITHUB_RAW_RE.match(url)
    if not m:
        return url
    owner = m.group("owner1") or m.group("owner2")
    repo = m.group("repo1") or m.group("repo2")
    branch = m.group("branch1") or m.group("branch2")
    path = m.group("path1") or m.group("path2")
    return f"https://cdn.jsdelivr.net/gh/{owner}/{repo}@{branch}/{path}"


def _canonical_provider_url(url: str) -> str:
    """将 GitHub raw 与 jsDelivr 统一为同一形式，用于判断两个规则集是否指向同一上游规则。"""
    m = _JSDELIVR_RE.match(url)
    if m:
        return f"https://github.com/{m.group('owner')}/{m.group('repo')}/raw/{m.group('branch')}/{m.group('path')}"
    return url


class MihomoRenderer:
    target = "mihomo"

    def render(self, profile: ResolvedProfile) -> RenderResult:
        warnings: list[str] = []
        proxies: list[dict] = []
        skipped: set[str] = set()
        for node in profile.proxies:
            try:
                proxies.append(to_clash(node))
            except UnsupportedNode as e:
                warnings.append(f"节点「{node.name}」无法用于 Mihomo，已跳过：{e}")
                skipped.add(node.name)
        for p in proxies:
            if p.get("dialer-proxy") in skipped:
                warnings.append(f"节点「{p['name']}」的前置「{p['dialer-proxy']}」已被跳过，链式代理已移除")
                del p["dialer-proxy"]

        groups = []
        for g in profile.groups:
            members = [m for m in g.members if m not in skipped]
            if not members:
                warnings.append(f"分组「{g.name}」的成员均被跳过，已自动加入 DIRECT")
                members = ["DIRECT"]
            entry: dict = {"name": g.name, "type": g.type, "proxies": members}
            if g.type != "select":
                entry["url"] = g.url
                entry["interval"] = g.interval
            if g.type == "url-test":
                entry["tolerance"] = g.tolerance
            if g.type == "load-balance":
                entry["strategy"] = g.strategy
            if g.timeout is not None:
                entry["timeout"] = g.timeout
            if g.lazy is not None:
                entry["lazy"] = g.lazy
            if g.hidden is not None:
                entry["hidden"] = g.hidden
            if g.icon:
                entry["icon"] = g.icon
            if g.disable_udp is not None:
                entry["disable-udp"] = g.disable_udp
            if g.max_failed_times is not None:
                entry["max-failed-times"] = g.max_failed_times
            groups.append(entry)

        config = _build_base_config(profile)

        custom_override: dict | None = None
        if profile.custom_yaml and profile.custom_yaml.strip():
            parsed = yaml.safe_load(profile.custom_yaml)
            if isinstance(parsed, dict):
                custom_override = parsed

        rules, providers = _geosite_to_rule_sets(profile.rules, profile.rule_providers)
        if profile.prune_unused_providers:
            referenced = {r.value for r in rules if r.type == "RULE-SET"}
            referenced |= _extract_dns_rule_set_refs(config.get("dns"))
            if custom_override and isinstance(custom_override.get("dns"), dict):
                referenced |= _extract_dns_rule_set_refs(custom_override.get("dns"))
            providers = [p for p in providers if p.name in referenced]

        providers = self._adapt_providers(providers, warnings)
        if profile.use_jsdelivr:
            providers = [
                p.model_copy(update={"url": to_jsdelivr_url(p.url)}) if p.type == "http" else p
                for p in providers
            ]

        config["proxies"] = proxies
        config["proxy-groups"] = groups
        if providers:
            config["rule-providers"] = {p.name: _provider(p) for p in providers}
        config["rules"] = [line for r in rules for line in _rule_lines(r)]

        if custom_override:
            _deep_merge(config, custom_override)

        content = yaml.safe_dump(config, allow_unicode=True, sort_keys=False, default_flow_style=False)
        return RenderResult(content=content, content_type="text/yaml; charset=utf-8", file_ext="yaml", warnings=warnings)

    def _adapt_providers(self, providers: list[RuleProvider], warnings: list[str]) -> list[RuleProvider]:
        return providers


class ShadowrocketRenderer(MihomoRenderer):
    """Shadowrocket 兼容的 Clash YAML 渲染器：将 .mrs 二进制规则集转换为 .yaml。"""

    target = "shadowrocket"

    def _adapt_providers(self, providers: list[RuleProvider], warnings: list[str]) -> list[RuleProvider]:
        out: list[RuleProvider] = []
        for p in providers:
            if p.type != "http" or p.format != "mrs":
                out.append(p)
                continue
            if p.url.lower().endswith(".mrs"):
                out.append(p.model_copy(update={"format": "yaml", "url": p.url[:-4] + ".yaml"}))
            else:
                warnings.append(f"规则集「{p.name}」为 mrs 格式且 URL 不以 .mrs 结尾，Shadowrocket 可能无法加载")
                out.append(p)
        return out


def _build_base_config(profile: ResolvedProfile) -> dict:
    config: dict = {
        "mixed-port": profile.mixed_port,
        "allow-lan": profile.allow_lan,
        "mode": "rule",
        "log-level": profile.log_level,
        "ipv6": profile.ipv6,
    }
    if profile.unified_delay is not None:
        config["unified-delay"] = profile.unified_delay
    if profile.tcp_concurrent is not None:
        config["tcp-concurrent"] = profile.tcp_concurrent
    if profile.find_process_mode is not None:
        config["find-process-mode"] = profile.find_process_mode
    if profile.global_client_fingerprint and profile.global_client_fingerprint.strip():
        config["global-client-fingerprint"] = profile.global_client_fingerprint.strip()
    if profile.profile_store_selected is not None or profile.profile_store_fake_ip is not None:
        profile_block: dict = {}
        if profile.profile_store_selected is not None:
            profile_block["store-selected"] = profile.profile_store_selected
        if profile.profile_store_fake_ip is not None:
            profile_block["store-fake-ip"] = profile.profile_store_fake_ip
        config["profile"] = profile_block

    if profile.dns is None:
        config["dns"] = copy.deepcopy(BASE_CONFIG["dns"])
    else:
        d = profile.dns
        dns_cfg: dict = {
            "enable": d.enable,
            "enhanced-mode": d.enhanced_mode,
            "fake-ip-range": d.fake_ip_range,
            "default-nameserver": list(d.default_nameserver),
            "nameserver": list(d.nameserver),
        }
        if d.proxy_server_nameserver:
            dns_cfg["proxy-server-nameserver"] = list(d.proxy_server_nameserver)
        if d.direct_nameserver:
            dns_cfg["direct-nameserver"] = list(d.direct_nameserver)
        if d.respect_rules is not None:
            dns_cfg["respect-rules"] = d.respect_rules
        if d.nameserver_policy:
            dns_cfg["nameserver-policy"] = copy.deepcopy(d.nameserver_policy)
        if d.fake_ip_filter:
            dns_cfg["fake-ip-filter"] = list(d.fake_ip_filter)
        config["dns"] = dns_cfg

    if profile.sniffer is not None and profile.sniffer.enable:
        s = profile.sniffer
        sniff_protocols: dict = {}
        if s.sniff_http:
            sniff_protocols["HTTP"] = {"ports": [80, "8080-8880"], "override-destination": s.override_destination}
        if s.sniff_tls:
            sniff_protocols["TLS"] = {"ports": [443, 8443]}
        if s.sniff_quic:
            sniff_protocols["QUIC"] = {"ports": [443, 8443]}
        sniffer_cfg: dict = {
            "enable": True,
            "parse-pure-ip": s.parse_pure_ip,
            "force-dns-mapping": s.force_dns_mapping,
            "override-destination": s.override_destination,
            "sniff": sniff_protocols,
        }
        if s.skip_domain:
            sniffer_cfg["skip-domain"] = list(s.skip_domain)
        config["sniffer"] = sniffer_cfg

    if profile.tun is not None and profile.tun.enable:
        t = profile.tun
        tun_cfg: dict = {
            "enable": True,
            "stack": t.stack,
            "auto-route": t.auto_route,
            "auto-detect-interface": t.auto_detect_interface,
            "dns-hijack": list(t.dns_hijack),
            "strict-route": t.strict_route,
        }
        if t.mtu is not None:
            tun_cfg["mtu"] = t.mtu
        config["tun"] = tun_cfg

    return config


def _extract_dns_rule_set_refs(dns_cfg: dict | None) -> set[str]:
    """从 dns.fake-ip-filter 和 dns.nameserver-policy 中提取 rule-set:<name> 引用的规则集名。"""
    refs: set[str] = set()
    if not isinstance(dns_cfg, dict):
        return refs

    def _collect(expr: str) -> None:
        s = expr.strip()
        if s.startswith("rule-set:"):
            for name in s[len("rule-set:"):].split(","):
                name = name.strip()
                if name:
                    refs.add(name)
        elif "rule-set:" in s:
            for part in s.split(","):
                part = part.strip()
                if part.startswith("rule-set:"):
                    name = part[len("rule-set:"):].strip()
                    if name:
                        refs.add(name)

    fake_ip_filter = dns_cfg.get("fake-ip-filter")
    if isinstance(fake_ip_filter, list):
        for item in fake_ip_filter:
            if isinstance(item, str):
                _collect(item)

    nameserver_policy = dns_cfg.get("nameserver-policy")
    if isinstance(nameserver_policy, dict):
        for key in nameserver_policy:
            if isinstance(key, str):
                _collect(key)

    return refs


def _deep_merge(base: dict, override: dict) -> dict:
    for k, v in override.items():
        if k in base and isinstance(base[k], dict) and isinstance(v, dict):
            _deep_merge(base[k], v)
        else:
            base[k] = copy.deepcopy(v)
    return base


def _geosite_to_rule_sets(rules: list[Rule], providers: list[RuleProvider]) -> tuple[list[Rule], list[RuleProvider]]:
    """GEOSITE 依赖客户端本地 GeoSite.dat，各客户端自带的版本分类不全（如 ShellCrash 精简版缺 tencent），
    因此改写为引用 meta-rules-dat 按分类编译的 .mrs 规则集；已有同 URL 的规则集直接复用。"""
    providers = list(providers)
    by_url = {_canonical_provider_url(p.url): p.name for p in providers if p.type == "http" and p.url}
    names = {p.name for p in providers}
    out: list[Rule] = []
    for r in rules:
        if r.type != "GEOSITE":
            out.append(r)
            continue
        category = r.value.strip().lower()
        url = f"{GEOSITE_MRS_BASE}/{quote(category, safe='@!-_.')}.mrs"
        name = by_url.get(_canonical_provider_url(url))
        if name is None:
            name = base = f"geosite-{category}"
            n = 2
            while name in names:
                name, n = f"{base}-{n}", n + 1
            providers.append(RuleProvider(name=name, behavior="domain", format="mrs", url=url))
            by_url[_canonical_provider_url(url)] = name
            names.add(name)
        out.append(r.model_copy(update={"type": "RULE-SET", "value": name}))
    return out, providers


def _provider(p: RuleProvider) -> dict:
    if p.type == "inline":
        return {
            "type": "inline",
            "behavior": p.behavior,
            "payload": [line.strip() for line in p.payload if line.strip()],
        }
    d: dict = {
        "type": "http",
        "behavior": p.behavior,
        "format": p.format,
        "url": p.url,
        "interval": p.interval,
        "path": f"./ruleset/{p.name}.{_PROVIDER_EXT[p.format]}",
    }
    if p.proxy and p.proxy.strip():
        d["proxy"] = p.proxy.strip()
    return d


def _rule_lines(r: Rule) -> list[str]:
    """一条规则按值展开为多行（mihomo 每行只能写一个值），顺序与目标不变。"""
    if r.type == "MATCH":
        return [f"MATCH,{r.target}"]
    suffix = [r.target, "no-resolve"] if r.no_resolve else [r.target]
    return [",".join([r.type, v, *suffix]) for v in r.items()]
