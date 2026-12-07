import shutil
import subprocess

import pytest
import yaml

from routeforge.ir.node import Hysteria2Node, MieruNode, Reality, SSNode, TLSOptions, Transport, VlessNode
from routeforge.ir.profile import Rule, RuleProvider
from routeforge.ir.resolved import ResolvedGroup, ResolvedProfile
from routeforge.renderers import get_renderer
from routeforge.renderers.mihomo import BASE_CONFIG, MihomoRenderer, ShadowrocketRenderer, to_jsdelivr_url

UUID = "b831381d-6324-4d53-ad4f-8cda48b30811"


def group(name, members, type="select") -> ResolvedGroup:
    return ResolvedGroup(name=name, type=type, members=members,
                         url="https://www.gstatic.com/generate_204", interval=300, tolerance=50)


def sample() -> ResolvedProfile:
    return ResolvedProfile(
        name="我的方案",
        proxies=[
            SSNode(name="香港 01", server="1.2.3.4", port=8388, cipher="aes-128-gcm", password="p"),
            VlessNode(name="落地", server="ex.com", port=443, uuid=UUID, flow="xtls-rprx-vision",
                      tls=TLSOptions(sni="www.apple.com", fingerprint="chrome",
                                     reality=Reality(public_key="PK", short_id="ab")),
                      via="前置"),
        ],
        groups=[
            group("节点选择", ["落地", "前置", "DIRECT"]),
            group("前置", ["香港 01"], type="url-test"),
            group("广告拦截", ["REJECT", "DIRECT"]),
        ],
        rules=[
            Rule(type="RULE-SET", value="ads", target="广告拦截"),
            Rule(type="IP-CIDR", value="10.0.0.0/8", target="DIRECT", no_resolve=True),
            Rule(type="MATCH", target="节点选择"),
        ],
        rule_providers=[RuleProvider(name="ads", behavior="domain", format="mrs",
                                     url="https://github.com/MetaCubeX/meta-rules-dat/raw/meta/geo/geosite/category-ads-all.mrs")],
        source_ids=[1, 2],
    )


def test_render_structure():
    result = MihomoRenderer().render(sample())
    assert result.content_type == "text/yaml; charset=utf-8"
    assert result.file_ext == "yaml"
    assert result.warnings == []
    config = yaml.safe_load(result.content)
    assert list(config) == [*BASE_CONFIG, "proxies", "proxy-groups", "rule-providers", "rules"]
    assert config["dns"]["default-nameserver"] == ["223.5.5.5", "119.29.29.29"]
    assert config["dns"]["proxy-server-nameserver"] == ["https://doh.pub/dns-query", "https://dns.alidns.com/dns-query"]
    assert "+.msftconnecttest.com" in config["dns"]["fake-ip-filter"]
    assert [p["name"] for p in config["proxies"]] == ["香港 01", "落地"]
    assert config["proxies"][1]["dialer-proxy"] == "前置"
    assert config["proxy-groups"] == [
        {"name": "节点选择", "type": "select", "proxies": ["落地", "前置", "DIRECT"]},
        {"name": "前置", "type": "url-test", "proxies": ["香港 01"],
         "url": "https://www.gstatic.com/generate_204", "interval": 300, "tolerance": 50},
        {"name": "广告拦截", "type": "select", "proxies": ["REJECT", "DIRECT"]},
    ]
    assert config["rule-providers"] == {
        "ads": {"type": "http", "behavior": "domain", "format": "mrs",
                "url": "https://github.com/MetaCubeX/meta-rules-dat/raw/meta/geo/geosite/category-ads-all.mrs",
                "interval": 86400, "path": "./ruleset/ads.mrs"},
    }
    assert config["rules"] == ["RULE-SET,ads,广告拦截", "IP-CIDR,10.0.0.0/8,DIRECT,no-resolve", "MATCH,节点选择"]


def test_output_is_deterministic_and_keeps_unicode_literal():
    a = MihomoRenderer().render(sample()).content
    b = MihomoRenderer().render(sample()).content
    assert a == b
    assert "香港 01" in a


def test_no_rule_providers_key_when_none_defined():
    p = sample().model_copy(update={"rule_providers": [], "rules": [Rule(type="MATCH", target="节点选择")]})
    assert "rule-providers" not in yaml.safe_load(MihomoRenderer().render(p).content)


GEOSITE_BASE = "https://github.com/MetaCubeX/meta-rules-dat/raw/meta/geo/geosite"


def geosite_profile(rules, providers=()) -> ResolvedProfile:
    return ResolvedProfile(name="x", proxies=[], groups=[group("G", ["DIRECT"])],
                           rules=[*rules, Rule(type="MATCH", target="G")],
                           rule_providers=list(providers), source_ids=[])


def test_geosite_rule_becomes_mrs_rule_provider():
    p = geosite_profile([Rule(type="GEOSITE", value="Tencent", target="G")])
    config = yaml.safe_load(MihomoRenderer().render(p).content)
    assert config["rule-providers"] == {
        "geosite-tencent": {"type": "http", "behavior": "domain", "format": "mrs",
                            "url": f"{GEOSITE_BASE}/tencent.mrs",
                            "interval": 86400, "path": "./ruleset/geosite-tencent.mrs"},
    }
    assert config["rules"] == ["RULE-SET,geosite-tencent,G", "MATCH,G"]


def test_geosite_reuses_provider_with_same_url_and_dedupes():
    docker = RuleProvider(name="docker", behavior="domain", format="mrs", url=f"{GEOSITE_BASE}/docker.mrs")
    p = geosite_profile([
        Rule(type="GEOSITE", value="docker", target="G"),
        Rule(type="GEOSITE", value="cn", target="DIRECT"),
        Rule(type="GEOSITE", value="cn", target="G"),
    ], [docker])
    config = yaml.safe_load(MihomoRenderer().render(p).content)
    assert list(config["rule-providers"]) == ["docker", "geosite-cn"]
    assert config["rules"] == ["RULE-SET,docker,G", "RULE-SET,geosite-cn,DIRECT", "RULE-SET,geosite-cn,G", "MATCH,G"]


def test_geosite_provider_name_avoids_collision():
    taken = RuleProvider(name="geosite-cn", behavior="domain", format="yaml", url="https://example.com/cn.yaml")
    p = geosite_profile([Rule(type="GEOSITE", value="cn", target="G")], [taken])
    config = yaml.safe_load(MihomoRenderer().render(p).content)
    assert config["rule-providers"]["geosite-cn-2"]["url"] == f"{GEOSITE_BASE}/cn.mrs"
    assert config["rules"][0] == "RULE-SET,geosite-cn-2,G"


def test_unsupported_node_is_skipped_with_warning_and_removed_from_groups():
    bad = Hysteria2Node(name="坏", server="a.com", port=443, password="pw", transport=Transport(type="ws"))
    p = sample()
    p = p.model_copy(update={
        "proxies": [*p.proxies, bad],
        "groups": [group("节点选择", ["坏"]), *p.groups[1:]],
    })
    result = MihomoRenderer().render(p)
    config = yaml.safe_load(result.content)
    assert "坏" not in [x["name"] for x in config["proxies"]]
    assert config["proxy-groups"][0]["proxies"] == ["DIRECT"]
    assert any("坏" in w for w in result.warnings)
    assert "分组「节点选择」的成员均被跳过，已自动加入 DIRECT" in result.warnings
    assert not any("「前置」" in w and "均被跳过" in w for w in result.warnings)


def test_dialer_proxy_pointing_to_skipped_node_is_dropped():
    bad = Hysteria2Node(name="坏", server="a.com", port=443, password="pw", transport=Transport(type="ws"))
    landing = SSNode(name="L", server="1.1.1.1", port=1, cipher="aes-128-gcm", password="p", via="坏")
    p = ResolvedProfile(name="x", proxies=[landing, bad], groups=[group("G", ["L", "坏"])],
                        rules=[Rule(type="MATCH", target="G")], rule_providers=[], source_ids=[])
    result = MihomoRenderer().render(p)
    config = yaml.safe_load(result.content)
    assert "dialer-proxy" not in config["proxies"][0]
    assert any("L" in w and "前置" in w for w in result.warnings)


def test_registry():
    assert isinstance(get_renderer("mihomo"), MihomoRenderer)
    assert isinstance(get_renderer("shadowrocket"), ShadowrocketRenderer)
    with pytest.raises(KeyError):
        get_renderer("surge")


def test_shadowrocket_rewrites_mrs_providers_and_geosite_to_yaml():
    p = sample().model_copy(update={
        "prune_unused_providers": False,
        "rules": [
            Rule(type="RULE-SET", value="ads", target="广告拦截"),
            Rule(type="GEOSITE", value="cn", target="DIRECT"),
            Rule(type="MATCH", target="节点选择"),
        ],
        "rule_providers": [
            *sample().rule_providers,
            RuleProvider(name="custom-txt", behavior="domain", format="text", url="https://example.com/a.list"),
        ],
    })
    result = ShadowrocketRenderer().render(p)
    assert result.warnings == []
    config = yaml.safe_load(result.content)
    assert config["rule-providers"] == {
        "ads": {
            "type": "http",
            "behavior": "domain",
            "format": "yaml",
            "url": "https://github.com/MetaCubeX/meta-rules-dat/raw/meta/geo/geosite/category-ads-all.yaml",
            "interval": 86400,
            "path": "./ruleset/ads.yaml",
        },
        "custom-txt": {
            "type": "http",
            "behavior": "domain",
            "format": "text",
            "url": "https://example.com/a.list",
            "interval": 86400,
            "path": "./ruleset/custom-txt.list",
        },
        "geosite-cn": {
            "type": "http",
            "behavior": "domain",
            "format": "yaml",
            "url": f"{GEOSITE_BASE}/cn.yaml",
            "interval": 86400,
            "path": "./ruleset/geosite-cn.yaml",
        },
    }
    assert config["rules"] == ["RULE-SET,ads,广告拦截", "RULE-SET,geosite-cn,DIRECT", "MATCH,节点选择"]


def test_shadowrocket_warns_when_mrs_url_cannot_be_rewritten():
    p = geosite_profile(
        [Rule(type="RULE-SET", value="odd", target="G")],
        [RuleProvider(name="odd", behavior="domain", format="mrs", url="https://example.com/ruleset")],
    )
    result = ShadowrocketRenderer().render(p)
    assert any("odd" in w and "Shadowrocket" in w for w in result.warnings)


def test_to_jsdelivr_url_conversion():
    assert (
        to_jsdelivr_url("https://github.com/MetaCubeX/meta-rules-dat/raw/meta/geo/geosite/cn.mrs")
        == "https://cdn.jsdelivr.net/gh/MetaCubeX/meta-rules-dat@meta/geo/geosite/cn.mrs"
    )
    assert (
        to_jsdelivr_url("https://raw.githubusercontent.com/Loyalsoldier/clash-rules/release/direct.txt")
        == "https://cdn.jsdelivr.net/gh/Loyalsoldier/clash-rules@release/direct.txt"
    )
    assert (
        to_jsdelivr_url("https://github.com/MetaCubeX/meta-rules-dat/raw/refs/heads/meta/geo/geoip/cn.mrs")
        == "https://cdn.jsdelivr.net/gh/MetaCubeX/meta-rules-dat@meta/geo/geoip/cn.mrs"
    )
    assert to_jsdelivr_url("https://example.com/rules/custom.yaml") == "https://example.com/rules/custom.yaml"


def test_use_jsdelivr_rewrites_rule_providers_in_mihomo_and_shadowrocket():
    p = sample().model_copy(update={
        "use_jsdelivr": True,
        "rules": [
            Rule(type="RULE-SET", value="ads", target="广告拦截"),
            Rule(type="GEOSITE", value="cn", target="DIRECT"),
            Rule(type="MATCH", target="节点选择"),
        ],
    })
    mihomo_cfg = yaml.safe_load(MihomoRenderer().render(p).content)
    assert (
        mihomo_cfg["rule-providers"]["ads"]["url"]
        == "https://cdn.jsdelivr.net/gh/MetaCubeX/meta-rules-dat@meta/geo/geosite/category-ads-all.mrs"
    )
    assert (
        mihomo_cfg["rule-providers"]["geosite-cn"]["url"]
        == "https://cdn.jsdelivr.net/gh/MetaCubeX/meta-rules-dat@meta/geo/geosite/cn.mrs"
    )

    sr_cfg = yaml.safe_load(ShadowrocketRenderer().render(p).content)
    assert (
        sr_cfg["rule-providers"]["ads"]["url"]
        == "https://cdn.jsdelivr.net/gh/MetaCubeX/meta-rules-dat@meta/geo/geosite/category-ads-all.yaml"
    )
    assert (
        sr_cfg["rule-providers"]["geosite-cn"]["url"]
        == "https://cdn.jsdelivr.net/gh/MetaCubeX/meta-rules-dat@meta/geo/geosite/cn.yaml"
    )


@pytest.mark.skipif(shutil.which("mihomo") is None, reason="mihomo 不在 PATH 中")
def test_mihomo_binary_accepts_config(tmp_path):
    p = sample().model_copy(update={"rule_providers": [], "rules": [Rule(type="MATCH", target="节点选择")]})
    path = tmp_path / "config.yaml"
    path.write_text(MihomoRenderer().render(p).content, encoding="utf-8")
    proc = subprocess.run(["mihomo", "-t", "-d", str(tmp_path), "-f", str(path)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_multi_value_rule_expands_to_one_line_per_value():
    p = sample().model_copy(update={"rule_providers": [], "rules": [
        Rule(type="DOMAIN-SUFFIX", values=["github.com", "github.io"], target="DIRECT"),
        Rule(type="IP-CIDR", values=["10.0.0.0/8", "192.168.0.0/16"], target="DIRECT", no_resolve=True),
        Rule(type="MATCH", target="节点选择"),
    ]})
    config = yaml.safe_load(MihomoRenderer().render(p).content)
    assert config["rules"] == [
        "DOMAIN-SUFFIX,github.com,DIRECT",
        "DOMAIN-SUFFIX,github.io,DIRECT",
        "IP-CIDR,10.0.0.0/8,DIRECT,no-resolve",
        "IP-CIDR,192.168.0.0/16,DIRECT,no-resolve",
        "MATCH,节点选择",
    ]


def test_render_mieru_with_dialer_proxy_and_port_range():
    profile = sample().model_copy(update={"proxies": [
        *sample().proxies,
        MieruNode(name="M", server="203.0.113.10", port=2090, port_range="2090-2099", protocol="TCP",
                  username="user1", password="pass1", via="前置"),
    ]})
    result = MihomoRenderer().render(profile)
    assert result.warnings == []
    m = next(p for p in yaml.safe_load(result.content)["proxies"] if p["name"] == "M")
    assert (m["type"], m["dialer-proxy"], m["port-range"]) == ("mieru", "前置", "2090-2099")
    assert "port" not in m


@pytest.mark.parametrize("strategy", ["consistent-hashing", "round-robin", "sticky-sessions"])
def test_render_load_balance_strategy(strategy):
    lb = ResolvedGroup(
        name="均衡", type="load-balance", members=["香港 01"],
        url="https://www.gstatic.com/generate_204", interval=300, tolerance=50, strategy=strategy,
    )
    p = sample().model_copy(update={"groups": [*sample().groups, lb]})
    config = yaml.safe_load(MihomoRenderer().render(p).content)
    by_name = {g["name"]: g for g in config["proxy-groups"]}
    assert by_name["均衡"] == {
        "name": "均衡",
        "type": "load-balance",
        "proxies": ["香港 01"],
        "url": "https://www.gstatic.com/generate_204",
        "interval": 300,
        "strategy": strategy,
    }
    assert "strategy" not in by_name["节点选择"]
    assert "strategy" not in by_name["前置"]


def test_prune_unused_providers_default_and_dns_refs():
    from routeforge.ir.profile import DnsConfig

    providers = [
        RuleProvider(name="used-rule", behavior="domain", format="mrs", url="https://example.com/used.mrs"),
        RuleProvider(name="used-fakeip", behavior="domain", format="mrs", url="https://example.com/fakeip.mrs"),
        RuleProvider(name="used-policy-a", behavior="domain", format="mrs", url="https://example.com/pa.mrs"),
        RuleProvider(name="used-policy-b", behavior="domain", format="mrs", url="https://example.com/pb.mrs"),
        RuleProvider(name="unused", behavior="domain", format="mrs", url="https://example.com/unused.mrs"),
    ]
    p = sample().model_copy(update={
        "rules": [
            Rule(type="RULE-SET", value="used-rule", target="DIRECT"),
            Rule(type="GEOSITE", value="cn", target="DIRECT"),
            Rule(type="MATCH", target="节点选择"),
        ],
        "rule_providers": providers,
        "dns": DnsConfig(
            fake_ip_filter=["*.lan", "rule-set:used-fakeip"],
            nameserver_policy={"rule-set:used-policy-a,used-policy-b": "223.5.5.5"},
        ),
    })
    pruned = yaml.safe_load(MihomoRenderer().render(p).content)
    assert set(pruned["rule-providers"]) == {"used-rule", "used-fakeip", "used-policy-a", "used-policy-b", "geosite-cn"}
    assert "unused" not in pruned["rule-providers"]

    kept = yaml.safe_load(MihomoRenderer().render(p.model_copy(update={"prune_unused_providers": False})).content)
    assert "unused" in kept["rule-providers"]

    # 当所有规则集均未被引用时，rule-providers 键本身不输出
    all_unused = sample().model_copy(update={"rules": [Rule(type="MATCH", target="节点选择")]})
    assert "rule-providers" not in yaml.safe_load(MihomoRenderer().render(all_unused).content)


def test_high_priority_mihomo_options_and_custom_yaml():
    from routeforge.ir.profile import DnsConfig, SnifferConfig, TunConfig

    p = sample().model_copy(update={
        "mixed_port": 7893,
        "allow_lan": True,
        "log_level": "warning",
        "ipv6": True,
        "unified_delay": True,
        "tcp_concurrent": True,
        "find_process_mode": "strict",
        "global_client_fingerprint": "chrome",
        "profile_store_selected": True,
        "profile_store_fake_ip": True,
        "dns": DnsConfig(
            enhanced_mode="redir-host",
            direct_nameserver=["223.5.5.5"],
            respect_rules=True,
            nameserver_policy={"geosite:cn": ["223.5.5.5", "119.29.29.29"]},
        ),
        "sniffer": SnifferConfig(enable=True, sniff_quic=True, skip_domain=["Mijia Cloud"]),
        "tun": TunConfig(enable=True, stack="system", strict_route=True, mtu=1500),
        "custom_yaml": "external-controller: 127.0.0.1:9090\ndns:\n  listen: 0.0.0.0:1053\n",
    })
    cfg = yaml.safe_load(MihomoRenderer().render(p).content)
    assert cfg["mixed-port"] == 7893
    assert cfg["allow-lan"] is True
    assert cfg["log-level"] == "warning"
    assert cfg["ipv6"] is True
    assert cfg["unified-delay"] is True
    assert cfg["tcp-concurrent"] is True
    assert cfg["find-process-mode"] == "strict"
    assert cfg["global-client-fingerprint"] == "chrome"
    assert cfg["profile"] == {"store-selected": True, "store-fake-ip": True}
    assert cfg["dns"]["enhanced-mode"] == "redir-host"
    assert cfg["dns"]["direct-nameserver"] == ["223.5.5.5"]
    assert cfg["dns"]["respect-rules"] is True
    assert cfg["dns"]["nameserver-policy"] == {"geosite:cn": ["223.5.5.5", "119.29.29.29"]}
    assert cfg["dns"]["listen"] == "0.0.0.0:1053"  # deep-merged from custom_yaml
    assert cfg["external-controller"] == "127.0.0.1:9090"
    assert cfg["sniffer"]["enable"] is True
    assert "QUIC" in cfg["sniffer"]["sniff"]
    assert cfg["sniffer"]["skip-domain"] == ["Mijia Cloud"]
    assert cfg["tun"] == {
        "enable": True,
        "stack": "system",
        "auto-route": True,
        "auto-detect-interface": True,
        "dns-hijack": ["any:53"],
        "strict-route": True,
        "mtu": 1500,
    }


def test_sniffer_and_tun_omitted_when_disabled():
    from routeforge.ir.profile import SnifferConfig, TunConfig

    p = sample().model_copy(update={
        "sniffer": SnifferConfig(enable=False),
        "tun": TunConfig(enable=False),
    })
    cfg = yaml.safe_load(MihomoRenderer().render(p).content)
    assert "sniffer" not in cfg
    assert "tun" not in cfg


def test_medium_priority_rules_providers_and_group_options():
    g = ResolvedGroup(
        name="高级组", type="url-test", members=["香港 01"],
        url="https://www.gstatic.com/generate_204", interval=300, tolerance=50,
        timeout=5000, lazy=True, hidden=True, icon="https://example.com/i.png",
        disable_udp=True, max_failed_times=3,
    )
    p = sample().model_copy(update={
        "use_jsdelivr": True,
        "groups": [*sample().groups, g],
        "rule_providers": [
            RuleProvider(
                name="http-proxied", type="http", behavior="domain", format="mrs",
                url="https://github.com/MetaCubeX/meta-rules-dat/raw/meta/geo/geosite/cn.mrs",
                proxy="节点选择",
            ),
            RuleProvider(
                name="my-inline", type="inline", behavior="domain",
                payload=["+.example.com", "foo.bar"],
            ),
        ],
        "rules": [
            Rule(type="RULE-SET", value="http-proxied", target="DIRECT"),
            Rule(type="RULE-SET", value="my-inline", target="节点选择"),
            Rule(type="DOMAIN-REGEX", values=[r"^ad\..*\.com$", r"^track\."], target="REJECT"),
            Rule(type="DOMAIN-WILDCARD", values=["*.example.org"], target="DIRECT"),
            Rule(type="DST-PORT", values=["443", "8443"], target="节点选择"),
            Rule(type="SRC-IP-CIDR", values=["192.168.1.0/24"], target="DIRECT"),
            Rule(type="IP-ASN", values=["13335"], target="节点选择", no_resolve=True),
            Rule(type="NETWORK", value="udp", target="DIRECT"),
            Rule(type="AND", value="((DOMAIN,baidu.com),(NETWORK,UDP))", target="DIRECT"),
            Rule(type="OR", value="((DST-PORT,80),(DST-PORT,443))", target="节点选择"),
            Rule(type="NOT", value="((DOMAIN-SUFFIX,cn))", target="节点选择"),
            Rule(type="MATCH", target="节点选择"),
        ],
    })
    cfg = yaml.safe_load(MihomoRenderer().render(p).content)
    by_name = {x["name"]: x for x in cfg["proxy-groups"]}
    assert by_name["高级组"]["timeout"] == 5000
    assert by_name["高级组"]["lazy"] is True
    assert by_name["高级组"]["hidden"] is True
    assert by_name["高级组"]["icon"] == "https://example.com/i.png"
    assert by_name["高级组"]["disable-udp"] is True
    assert by_name["高级组"]["max-failed-times"] == 3

    assert cfg["rule-providers"]["http-proxied"]["proxy"] == "节点选择"
    assert cfg["rule-providers"]["http-proxied"]["url"].startswith("https://cdn.jsdelivr.net/")
    assert cfg["rule-providers"]["my-inline"] == {
        "type": "inline",
        "behavior": "domain",
        "payload": ["+.example.com", "foo.bar"],
    }
    assert "DOMAIN-REGEX,^ad\\..*\\.com$,REJECT" in cfg["rules"]
    assert "DOMAIN-WILDCARD,*.example.org,DIRECT" in cfg["rules"]
    assert "DST-PORT,443,节点选择" in cfg["rules"]
    assert "DST-PORT,8443,节点选择" in cfg["rules"]
    assert "SRC-IP-CIDR,192.168.1.0/24,DIRECT" in cfg["rules"]
    assert "IP-ASN,13335,节点选择,no-resolve" in cfg["rules"]
    assert "NETWORK,udp,DIRECT" in cfg["rules"]
    assert "AND,((DOMAIN,baidu.com),(NETWORK,UDP)),DIRECT" in cfg["rules"]
    assert "OR,((DST-PORT,80),(DST-PORT,443)),节点选择" in cfg["rules"]
    assert "NOT,((DOMAIN-SUFFIX,cn)),节点选择" in cfg["rules"]

    # ShadowrocketRenderer should also handle inline providers without error
    sr_cfg = yaml.safe_load(ShadowrocketRenderer().render(p).content)
    assert sr_cfg["rule-providers"]["my-inline"]["type"] == "inline"
