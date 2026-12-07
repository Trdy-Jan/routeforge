import re

import pytest

from routeforge.ir.node import SSNode
from routeforge.ir.profile import (
    Builtin, Chain, Filter, GroupRef, NodeRef, Profile, ProxyGroup, Rule, RuleProvider,
)
from routeforge.resolver import LibraryNode, match_filter, resolve


def ss(name: str) -> SSNode:
    return SSNode(name=name, server="1.1.1.1", port=8388, cipher="aes-128-gcm", password="p")


def lib(*rows: tuple) -> list[LibraryNode]:
    """rows: (id, source_id, name) 或 (id, source_id, name, enabled)"""
    return [LibraryNode(id=r[0], source_id=r[1], enabled=r[3] if len(r) > 3 else True, node=ss(r[2])) for r in rows]


MATCH_PROXY = [Rule(type="MATCH", target="Proxy")]


def make(groups, rules=None, **kw) -> Profile:
    return Profile(name="p", groups=groups, rules=MATCH_PROXY if rules is None else rules, **kw)


def group(name, *members, type="select") -> ProxyGroup:
    return ProxyGroup(name=name, type=type, members=list(members))


def members_of(result, name):
    return next(g.members for g in result.profile.groups if g.name == name)


def test_filter_expands_by_source_and_regex_in_library_order_skipping_disabled():
    library = lib((1, 10, "香港 01"), (2, 10, "日本 01"), (3, 20, "香港 02"), (4, 10, "香港 03", False), (5, 10, "香港 04 x0.1"))
    p = make([group("Proxy", Filter(source_id=10, name_regex="香港|HK", exclude_regex=r"x0\.\d"))])
    result = resolve(p, library)
    assert result.ok, result.errors
    assert members_of(result, "Proxy") == ["香港 01"]
    assert [n.name for n in result.profile.proxies] == ["香港 01"]
    assert result.profile.source_ids == [10]


def test_filter_without_source_matches_all_sources():
    library = lib((1, 10, "HK1"), (2, 20, "HK2"))
    result = resolve(make([group("Proxy", Filter(name_regex="HK"))]), library)
    assert members_of(result, "Proxy") == ["HK1", "HK2"]
    assert result.profile.source_ids == [10, 20]


def test_invalid_regex_is_an_error_not_an_exception():
    result = resolve(make([group("Proxy", Filter(name_regex="("))]), lib((1, 10, "a")))
    assert not result.ok
    assert any("正则" in e for e in result.errors)


def test_match_filter_public_helper():
    library = lib((1, 10, "HK1"), (2, 10, "JP1"))
    assert [ln.id for ln in match_filter(library, Filter(name_regex="HK"))] == [1]
    with pytest.raises(re.error):
        match_filter(library, Filter(name_regex="("))


def test_missing_or_disabled_node_ref_warns_and_empty_group_gets_direct():
    library = lib((1, 10, "a", False))
    result = resolve(make([group("Proxy", NodeRef(node_id=1), NodeRef(node_id=99))]), library)
    assert result.ok
    assert members_of(result, "Proxy") == ["DIRECT"]
    assert len([w for w in result.warnings if "不存在或已禁用" in w]) == 2
    assert any("DIRECT" in w for w in result.warnings)


def test_duplicate_member_listed_once():
    library = lib((1, 10, "a"))
    p = make([group("Proxy", NodeRef(node_id=1), Filter(name_regex="a"))])
    assert members_of(resolve(p, library), "Proxy") == ["a"]


def test_name_collisions_with_nodes_groups_and_builtins_get_suffix():
    library = lib((1, 10, "HK"), (2, 20, "HK"), (3, 10, "Proxy"), (4, 10, "DIRECT"))
    p = make([group("Proxy", NodeRef(node_id=1), NodeRef(node_id=2), NodeRef(node_id=3), NodeRef(node_id=4))])
    result = resolve(p, library)
    assert members_of(result, "Proxy") == ["HK", "HK 2", "Proxy 2", "DIRECT 2"]
    assert [n.name for n in result.profile.proxies] == ["HK", "HK 2", "Proxy 2", "DIRECT 2"]


def test_group_ref_builtin_and_nested_group():
    library = lib((1, 10, "a"))
    p = make([group("Proxy", GroupRef(name="Auto"), Builtin(name="DIRECT")),
              group("Auto", NodeRef(node_id=1), type="url-test")])
    result = resolve(p, library)
    assert members_of(result, "Proxy") == ["Auto", "DIRECT"]
    auto = next(g for g in result.profile.groups if g.name == "Auto")
    assert auto.type == "url-test" and auto.interval == 300


def test_unknown_group_ref_and_rule_target_are_errors():
    p = make([group("Proxy", GroupRef(name="Nope"))],
             rules=[Rule(type="DOMAIN-SUFFIX", value="a.com", target="Ghost"), *MATCH_PROXY])
    result = resolve(p, lib())
    assert not result.ok
    assert any("Nope" in e for e in result.errors)
    assert any("Ghost" in e for e in result.errors)
    assert [i.message for i in result.issues] == result.errors
    sections = {i.section for i in result.issues}
    assert sections == {"groups", "rules"}
    assert all(i.hint for i in result.issues)


def test_duplicate_or_reserved_group_names_are_errors():
    result = resolve(make([group("Proxy"), group("Proxy"), group("DIRECT")]), lib())
    assert any("重复" in e for e in result.errors)
    assert any("保留" in e for e in result.errors)


def test_group_cycle_is_an_error():
    p = make([group("Proxy", GroupRef(name="B")), group("B", GroupRef(name="Proxy"))])
    result = resolve(p, lib())
    assert not result.ok
    assert any("循环" in e for e in result.errors)


def test_chain_via_group_sets_via_on_landing_node():
    library = lib((1, 10, "落地"), (2, 20, "机场 HK"))
    p = make(
        [group("Proxy", NodeRef(node_id=1)), group("前置", NodeRef(node_id=2))],
        chains=[Chain(node=NodeRef(node_id=1), via=GroupRef(name="前置"))],
    )
    result = resolve(p, library)
    assert result.ok, result.errors
    proxies = {n.name: n for n in result.profile.proxies}
    assert proxies["落地"].via == "前置"
    assert proxies["机场 HK"].via is None


def test_chain_via_node_includes_and_renames_the_dialer():
    library = lib((1, 10, "落地"), (2, 20, "Proxy"))
    p = make([group("Proxy", NodeRef(node_id=1))], chains=[Chain(node=NodeRef(node_id=1), via=NodeRef(node_id=2))])
    result = resolve(p, library)
    proxies = {n.name: n for n in result.profile.proxies}
    assert set(proxies) == {"落地", "Proxy 2"}
    assert proxies["落地"].via == "Proxy 2"


def test_chain_via_group_containing_landing_node_is_a_cycle():
    library = lib((1, 10, "落地"), (2, 20, "HK"))
    p = make([group("Proxy", NodeRef(node_id=1), NodeRef(node_id=2))],
             chains=[Chain(node=NodeRef(node_id=1), via=GroupRef(name="Proxy"))])
    result = resolve(p, library)
    assert not result.ok
    assert any("循环" in e and "落地" in e for e in result.errors)


def test_mutual_node_chains_are_a_cycle():
    library = lib((1, 10, "A"), (2, 10, "B"))
    p = make([group("Proxy", NodeRef(node_id=1), NodeRef(node_id=2))],
             chains=[Chain(node=NodeRef(node_id=1), via=NodeRef(node_id=2)),
                     Chain(node=NodeRef(node_id=2), via=NodeRef(node_id=1))])
    assert any("循环" in e for e in resolve(p, library).errors)


def test_chain_problems():
    library = lib((1, 10, "落地"), (2, 10, "孤立"))
    p = make(
        [group("Proxy", NodeRef(node_id=1))],
        chains=[
            Chain(node=NodeRef(node_id=1), via=GroupRef(name="不存在")),
            Chain(node=NodeRef(node_id=2), via=NodeRef(node_id=1)),
        ],
    )
    result = resolve(p, library)
    assert any("不存在" in e for e in result.errors)
    assert any("孤立" in w and "不会生效" in w for w in result.warnings)


def test_rule_validation():
    no_match = resolve(make([group("Proxy")], rules=[]), lib())
    assert any("MATCH" in e for e in no_match.errors)

    match_not_last = resolve(make([group("Proxy")], rules=[*MATCH_PROXY, Rule(type="DOMAIN", value="a", target="DIRECT")]), lib())
    assert any("MATCH" in e for e in match_not_last.errors)

    unknown_set = resolve(make([group("Proxy")], rules=[Rule(type="RULE-SET", value="ads", target="REJECT"), *MATCH_PROXY]), lib())
    assert any("ads" in e for e in unknown_set.errors)

    ok = resolve(
        make([group("Proxy")],
             rules=[Rule(type="RULE-SET", value="ads", target="REJECT"), *MATCH_PROXY],
             rule_providers=[RuleProvider(name="ads", behavior="domain", format="mrs", url="https://x/ads.mrs")]),
        lib(),
    )
    assert ok.ok, ok.errors


def test_pathological_regex_overflow_raises_re_error():
    with pytest.raises(re.error):
        match_filter(lib((1, 10, "a")), Filter(name_regex="a{99999999999999999999}"))


def test_pathological_regex_is_an_error_in_resolve():
    result = resolve(make([group("Proxy", Filter(name_regex="a{99999999999999999999}"))]), lib((1, 10, "a")))
    assert not result.ok
    assert any("正则" in e for e in result.errors)


def test_three_hop_node_chain_resolves():
    library = lib((1, 10, "Y"), (2, 10, "X"), (3, 10, "Z"))
    p = make([group("Proxy", NodeRef(node_id=1))],
             chains=[Chain(node=NodeRef(node_id=1), via=NodeRef(node_id=2)),
                     Chain(node=NodeRef(node_id=2), via=NodeRef(node_id=3))])
    result = resolve(p, library)
    assert result.ok, result.errors
    proxies = {n.name: n for n in result.profile.proxies}
    assert [n.name for n in result.profile.proxies] == ["Y", "X", "Z"]
    assert proxies["Y"].via == "X"
    assert proxies["X"].via == "Z"
    assert proxies["Z"].via is None
    assert not any("不会生效" in w for w in result.warnings)


def test_via_only_node_with_group_via_is_effective():
    library = lib((1, 10, "Y"), (2, 10, "X"), (3, 20, "HK"))
    p = make([group("Proxy", NodeRef(node_id=1)), group("前置", NodeRef(node_id=3))],
             chains=[Chain(node=NodeRef(node_id=1), via=NodeRef(node_id=2)),
                     Chain(node=NodeRef(node_id=2), via=GroupRef(name="前置"))])
    result = resolve(p, library)
    assert result.ok, result.errors
    proxies = {n.name: n for n in result.profile.proxies}
    assert proxies["Y"].via == "X"
    assert proxies["X"].via == "前置"
    assert not any("「X」" in w and "不会生效" in w for w in result.warnings)


def test_ineffective_chain_cycle_is_not_reported_as_cycle():
    library = lib((1, 10, "a"), (2, 10, "B"), (3, 10, "C"))
    p = make([group("Proxy", NodeRef(node_id=1))],
             chains=[Chain(node=NodeRef(node_id=2), via=NodeRef(node_id=3)),
                     Chain(node=NodeRef(node_id=3), via=NodeRef(node_id=2))])
    result = resolve(p, library)
    assert result.ok, result.errors
    assert not any("循环" in e for e in result.errors)
    assert any("「B」" in w and "不会生效" in w for w in result.warnings)
    assert any("「C」" in w and "不会生效" in w for w in result.warnings)
    assert [n.name for n in result.profile.proxies] == ["a"]


def test_duplicate_chain_for_same_landing_node_is_an_error():
    library = lib((1, 10, "落地"), (2, 10, "A"), (3, 10, "B"))
    p = make([group("Proxy", NodeRef(node_id=1))],
             chains=[Chain(node=NodeRef(node_id=1), via=NodeRef(node_id=2)),
                     Chain(node=NodeRef(node_id=1), via=NodeRef(node_id=3))])
    result = resolve(p, library)
    assert not result.ok
    assert any("落地节点「落地」配置了多条链式代理" in e for e in result.errors)


def _rules_errors(rules, providers=()):
    return resolve(make([group("Proxy")], rules=[*rules, *MATCH_PROXY], rule_providers=list(providers)), lib()).errors


def test_non_match_rule_with_empty_value_is_an_error():
    assert any("规则「DOMAIN」缺少值" in e for e in _rules_errors([Rule(type="DOMAIN", target="DIRECT")]))


def test_rule_value_or_target_with_comma_is_an_error():
    assert any("," in e for e in _rules_errors([Rule(type="DOMAIN", value="a.com,b", target="DIRECT")]))
    errors = resolve(make([group("Proxy"), group("A,B")],
                          rules=[Rule(type="DOMAIN", value="a.com", target="A,B"), *MATCH_PROXY]), lib()).errors
    assert any("A,B" in e and "," in e for e in errors)


@pytest.mark.parametrize("name", ["", "a/b", "a\\b", "a,b", "..x"])
def test_bad_rule_provider_name_is_an_error(name):
    errors = _rules_errors([], [RuleProvider(name=name, behavior="domain", url="https://x/a.yaml")])
    assert any("规则集名称" in e for e in errors), errors


def test_mrs_classical_rule_provider_is_an_error():
    errors = _rules_errors([], [RuleProvider(name="c", behavior="classical", format="mrs", url="https://x/c.mrs")])
    assert any("mrs 格式只支持 domain / ipcidr" in e for e in errors)


@pytest.mark.parametrize("url, behavior", [
    ("https://github.com/MetaCubeX/meta-rules-dat/raw/meta/geo/geoip/telegram.mrs", "domain"),
    ("https://github.com/MetaCubeX/meta-rules-dat/raw/meta/geo/geosite/telegram.mrs", "ipcidr"),
    ("https://cdn.jsdelivr.net/gh/MetaCubeX/meta-rules-dat@meta/geo-lite/geoip/cn.yaml", "domain"),
])
def test_rule_provider_behavior_mismatching_url_is_an_error(url, behavior):
    result = resolve(make([group("Proxy")], rule_providers=[RuleProvider(name="t", behavior=behavior, format="mrs", url=url)]), lib())
    issue = next(i for i in result.issues if "类型" in i.message)
    assert issue.section == "providers"
    assert "「t」" in issue.message
    assert ("ipcidr" if behavior == "domain" else "domain") in issue.hint


@pytest.mark.parametrize("url, behavior", [
    ("https://github.com/MetaCubeX/meta-rules-dat/raw/meta/geo/geoip/telegram.mrs", "ipcidr"),
    ("https://github.com/MetaCubeX/meta-rules-dat/raw/meta/geo/geosite/telegram.mrs", "domain"),
    ("https://example.com/geoip/custom.yaml", "classical"),
    ("https://example.com/rules/telegram.mrs", "domain"),
])
def test_rule_provider_behavior_consistent_with_url_is_ok(url, behavior):
    fmt = "yaml" if behavior == "classical" else "mrs"
    result = resolve(make([group("Proxy")], rule_providers=[RuleProvider(name="t", behavior=behavior, format=fmt, url=url)]), lib())
    assert result.ok, result.errors


def test_legacy_single_value_migrates_to_values_for_multi_types():
    r = Rule(type="DOMAIN-SUFFIX", value="a.com", target="DIRECT")
    assert r.values == ["a.com"] and r.value == ""
    s = Rule(type="RULE-SET", value="ads", target="DIRECT")
    assert s.value == "ads" and s.values == []


def test_multi_value_rule_validation():
    assert any("缺少值" in e for e in _rules_errors([Rule(type="DOMAIN-SUFFIX", values=[], target="DIRECT")]))
    assert any("," in e for e in _rules_errors([Rule(type="DOMAIN", values=["a.com", "b,c"], target="DIRECT")]))
    assert any("缺少值" in e for e in _rules_errors([Rule(type="DOMAIN", values=["a.com", " "], target="DIRECT")]))
    assert _rules_errors([Rule(type="DOMAIN", values=["a.com", "b.com"], target="DIRECT")]) == []


def test_hy2_bandwidth_override_applies_to_hysteria2_nodes_only():
    from routeforge.ir.node import Hysteria2Node, SSNode

    hy2_with_bw = LibraryNode(
        id=1, source_id=10, enabled=True,
        node=Hysteria2Node(name="HY2-有带宽", server="a.com", port=443, password="pw",
                           up="10 Mbps", down="100 Mbps", hop_interval=15),
    )
    hy2_bare = LibraryNode(
        id=2, source_id=10, enabled=True,
        node=Hysteria2Node(name="HY2-无带宽", server="b.com", port=443, password="pw"),
    )
    ss_node = LibraryNode(
        id=3, source_id=10, enabled=True,
        node=SSNode(name="SS", server="1.2.3.4", port=8388, cipher="aes-128-gcm", password="p"),
    )
    library = [hy2_with_bw, hy2_bare, ss_node]
    members = [NodeRef(node_id=1), NodeRef(node_id=2), NodeRef(node_id=3)]

    both = resolve(make([group("Proxy", *members)], hy2_up="50 Mbps", hy2_down="500 Mbps"), library)
    assert both.ok
    by_name = {n.name: n for n in both.profile.proxies}
    assert by_name["HY2-有带宽"].up == "50 Mbps" and by_name["HY2-有带宽"].down == "500 Mbps"
    assert by_name["HY2-有带宽"].hop_interval == 30
    assert by_name["HY2-无带宽"].up == "50 Mbps" and by_name["HY2-无带宽"].down == "500 Mbps"
    assert by_name["HY2-无带宽"].hop_interval == 30
    assert by_name["SS"].type == "ss"

    up_only = resolve(make([group("Proxy", *members)], hy2_up="50 Mbps", hy2_down="   ", hy2_hop_interval=60), library)
    assert up_only.ok
    by_name = {n.name: n for n in up_only.profile.proxies}
    assert by_name["HY2-有带宽"].up == "50 Mbps" and by_name["HY2-有带宽"].down == "100 Mbps"
    assert by_name["HY2-有带宽"].hop_interval == 60
    assert by_name["HY2-无带宽"].up == "50 Mbps" and by_name["HY2-无带宽"].down is None
    assert by_name["HY2-无带宽"].hop_interval == 60

    none = resolve(make([group("Proxy", *members)], hy2_up="", hy2_down=None, hy2_hop_interval=None), library)
    assert none.ok
    by_name = {n.name: n for n in none.profile.proxies}
    assert by_name["HY2-有带宽"].up == "10 Mbps" and by_name["HY2-有带宽"].down == "100 Mbps"
    assert by_name["HY2-有带宽"].hop_interval == 15
    assert by_name["HY2-无带宽"].up is None and by_name["HY2-无带宽"].down is None
    assert by_name["HY2-无带宽"].hop_interval is None


def test_load_balance_strategy_propagates_and_defaults():
    g_default = ProxyGroup(name="LB1", type="load-balance", members=[NodeRef(node_id=1)])
    g_rr = ProxyGroup(name="LB2", type="load-balance", members=[NodeRef(node_id=1)], strategy="round-robin")
    result = resolve(make([g_default, g_rr], rules=[Rule(type="MATCH", target="LB1")]), lib((1, 10, "A")))
    assert result.ok, result.errors
    by_name = {g.name: g for g in result.profile.groups}
    assert by_name["LB1"].strategy == "consistent-hashing"
    assert by_name["LB2"].strategy == "round-robin"


def test_custom_yaml_validation_in_resolver():
    bad_syntax = resolve(make([group("Proxy")], custom_yaml="dns:\n  enable: [unclosed"), lib())
    assert not bad_syntax.ok
    assert any(i.section == "options" and "语法错误" in i.message for i in bad_syntax.issues)

    not_dict = resolve(make([group("Proxy")], custom_yaml="- a\n- b\n"), lib())
    assert not not_dict.ok
    assert any(i.section == "options" and "映射" in i.message for i in not_dict.issues)

    scalar = resolve(make([group("Proxy")], custom_yaml="just-a-string"), lib())
    assert not scalar.ok
    assert any(i.section == "options" for i in scalar.issues)

    comment_only = resolve(make([group("Proxy")], custom_yaml="# only comment\n"), lib())
    assert comment_only.ok

    valid = resolve(make([group("Proxy")], custom_yaml="external-controller: 127.0.0.1:9090\n"), lib())
    assert valid.ok and valid.profile.custom_yaml == "external-controller: 127.0.0.1:9090\n"


def test_rule_provider_inline_and_proxy_validation():
    empty_inline = resolve(
        make([group("Proxy")], rule_providers=[RuleProvider(name="inl", type="inline", behavior="domain", payload=[])]),
        lib(),
    )
    assert not empty_inline.ok
    assert any(i.section == "providers" and "payload" in i.message for i in empty_inline.issues)

    ok_inline = resolve(
        make(
            [group("Proxy")],
            rules=[Rule(type="RULE-SET", value="inl", target="Proxy"), *MATCH_PROXY],
            rule_providers=[RuleProvider(name="inl", type="inline", behavior="domain", payload=["+.example.com"])],
        ),
        lib(),
    )
    assert ok_inline.ok, ok_inline.errors

    empty_http_url = resolve(
        make([group("Proxy")], rule_providers=[RuleProvider(name="h", type="http", behavior="domain", url="  ")]),
        lib(),
    )
    assert not empty_http_url.ok
    assert any(i.section == "providers" and "url" in i.message for i in empty_http_url.issues)

    bad_proxy = resolve(
        make([group("Proxy")], rule_providers=[
            RuleProvider(name="h", type="http", behavior="domain", url="https://x/a.yaml", proxy="NoSuchGroup"),
        ]),
        lib(),
    )
    assert not bad_proxy.ok
    assert any(i.section == "providers" and "NoSuchGroup" in i.message for i in bad_proxy.issues)

    ok_proxy = resolve(
        make([group("Proxy")], rule_providers=[
            RuleProvider(name="h1", type="http", behavior="domain", url="https://x/a.yaml", proxy="Proxy"),
            RuleProvider(name="h2", type="http", behavior="domain", url="https://x/b.yaml", proxy="DIRECT"),
        ]),
        lib(),
    )
    assert ok_proxy.ok, ok_proxy.errors


def test_logic_and_new_multi_value_rules_validation():
    rules = [
        Rule(type="DOMAIN-REGEX", values=[r"^foo\.com$"], target="Proxy"),
        Rule(type="DOMAIN-WILDCARD", values=["*.bar.com"], target="DIRECT"),
        Rule(type="DST-PORT", values=["443", "8443"], target="Proxy"),
        Rule(type="SRC-IP-CIDR", values=["10.0.0.0/8"], target="DIRECT"),
        Rule(type="IP-ASN", values=["13335"], target="Proxy"),
        Rule(type="NETWORK", value="udp", target="DIRECT"),
        Rule(type="AND", value="((DOMAIN,baidu.com),(NETWORK,UDP))", target="DIRECT"),
        Rule(type="OR", value="((DST-PORT,80),(DST-PORT,443))", target="Proxy"),
        Rule(type="NOT", value="((DOMAIN-SUFFIX,cn))", target="Proxy"),
        *MATCH_PROXY,
    ]
    res = resolve(make([group("Proxy")], rules=rules), lib())
    assert res.ok, res.errors

    # Target with comma is still rejected even for logic rules
    bad_target = resolve(
        make([group("Proxy"), group("A,B")], rules=[Rule(type="AND", value="((NETWORK,UDP))", target="A,B"), *MATCH_PROXY]),
        lib(),
    )
    assert not bad_target.ok
    assert any("," in e for e in bad_target.errors)
