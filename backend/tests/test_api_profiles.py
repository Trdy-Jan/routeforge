from tests.helpers import import_text

SS_HK = "ss://YWVzLTI1Ni1nY206dGVzdA@1.2.3.4:8388#%E9%A6%99%E6%B8%AF%2001"
GOOD = {
    "name": "方案A",
    "groups": [{"name": "Proxy", "members": [{"kind": "filter", "name_regex": "香港"}]}],
    "rules": [{"type": "MATCH", "target": "Proxy"}],
}


def create_profile(admin, name="我的方案") -> dict:
    resp = admin.post("/api/profiles", json={"name": name})
    assert resp.status_code == 201
    return resp.json()


def import_hk(admin) -> None:
    sid = admin.post("/api/sources", json={"kind": "manual", "name": "手动"}).json()["id"]
    import_text(admin, sid, SS_HK)


def test_requires_login(client):
    assert client.get("/api/profiles").status_code == 401
    assert client.get("/api/templates").status_code == 401


def test_create_get_update_delete(admin):
    p = create_profile(admin)
    assert p["profile"] == {
        "name": "我的方案", "groups": [], "rules": [], "rule_providers": [], "chains": [],
        "use_jsdelivr": False, "prune_unused_providers": True,
        "hy2_up": None, "hy2_down": None, "hy2_hop_interval": 30,
        "mixed_port": 7890, "allow_lan": False, "log_level": "info", "ipv6": False,
        "unified_delay": None, "tcp_concurrent": None, "find_process_mode": None,
        "global_client_fingerprint": None, "profile_store_selected": None, "profile_store_fake_ip": None,
        "dns": None, "sniffer": None, "tun": None, "custom_yaml": "",
    }
    assert len(p["token"]) >= 40 and p["last_good_at"] is None

    updated = admin.put(f"/api/profiles/{p['id']}", json=GOOD).json()
    assert updated["profile"]["name"] == "方案A"
    assert updated["profile"]["groups"][0]["type"] == "select"
    assert admin.get(f"/api/profiles/{p['id']}").json() == updated
    assert admin.get("/api/profiles").json() == [{"id": p["id"], "name": "方案A", "token": p["token"]}]

    bad = {"name": "x", "groups": [{"name": "G", "type": "bogus"}]}
    assert admin.put(f"/api/profiles/{p['id']}", json=bad).status_code == 422

    assert admin.delete(f"/api/profiles/{p['id']}").status_code == 204
    assert admin.get(f"/api/profiles/{p['id']}").status_code == 404


def test_clone_profile(admin):
    p = create_profile(admin)
    admin.put(f"/api/profiles/{p['id']}", json=GOOD)

    c = admin.post(f"/api/profiles/{p['id']}/clone", json={})
    assert c.status_code == 201
    c = c.json()
    assert c["id"] != p["id"] and c["token"] != p["token"] and c["last_good_at"] is None
    assert c["profile"]["name"] == "方案A 副本"
    original = admin.get(f"/api/profiles/{p['id']}").json()["profile"]
    assert {**c["profile"], "name": original["name"]} == original

    named = admin.post(f"/api/profiles/{p['id']}/clone", json={"name": "  办公室  "}).json()
    assert named["profile"]["name"] == "办公室"

    # 修改副本不影响原方案
    admin.put(f"/api/profiles/{c['id']}", json={**GOOD, "name": "改过", "rules": []})
    assert admin.get(f"/api/profiles/{p['id']}").json()["profile"]["rules"] != []

    assert admin.post("/api/profiles/9999/clone", json={}).status_code == 404
    assert admin.post(f"/api/profiles/{p['id']}/clone", json={"name": ""}).status_code == 422


def test_templates_list_and_apply(admin):
    templates = admin.get("/api/templates").json()
    assert len(templates) == 8
    assert {"id": "ads", "name": "广告拦截"}.items() <= templates[0].items()

    p = create_profile(admin)
    applied = admin.post(f"/api/profiles/{p['id']}/apply-template", json={"template_id": "ai"}).json()
    assert [g["name"] for g in applied["profile"]["profile"]["groups"]] == ["节点选择", "AI 服务"]
    assert any("节点选择" in n for n in applied["notes"])
    assert admin.get(f"/api/profiles/{p['id']}").json()["profile"] == applied["profile"]["profile"]
    assert admin.post(f"/api/profiles/{p['id']}/apply-template", json={"template_id": "nope"}).status_code == 404


def test_preview_renders_or_reports_errors(admin):
    import_hk(admin)
    p = create_profile(admin)
    admin.put(f"/api/profiles/{p['id']}", json=GOOD)
    preview = admin.get(f"/api/profiles/{p['id']}/preview").json()
    assert preview["ok"] is True and preview["errors"] == []
    assert "香港 01" in preview["content"]

    admin.put(f"/api/profiles/{p['id']}", json={**GOOD, "rules": []})
    broken = admin.get(f"/api/profiles/{p['id']}/preview").json()
    assert broken["ok"] is False and broken["content"] is None
    assert any("MATCH" in e for e in broken["errors"])
    issue = next(i for i in broken["issues"] if "MATCH" in i["message"])
    assert issue["section"] == "rules" and "漏网之鱼" in issue["hint"]

    assert admin.get(f"/api/profiles/{p['id']}/preview", params={"target": "surge"}).status_code == 400


def test_rotate_token(admin):
    p = create_profile(admin)
    rotated = admin.post(f"/api/profiles/{p['id']}/rotate-token", json={}).json()
    assert rotated["token"] != p["token"] and len(rotated["token"]) >= 40


def test_update_rejects_blank_or_overlong_name(admin):
    p = create_profile(admin)
    for name in ("", "   ", "x" * 101):
        resp = admin.put(f"/api/profiles/{p['id']}", json={**GOOD, "name": name})
        assert resp.status_code == 422
    assert admin.get(f"/api/profiles/{p['id']}").json()["profile"]["name"] == "我的方案"
    assert admin.put(f"/api/profiles/{p['id']}", json={**GOOD, "name": "x" * 100}).status_code == 200


def test_hy2_bandwidth_override_in_preview(admin):
    import yaml

    sid = admin.post("/api/sources", json={"kind": "manual", "name": "手动"}).json()["id"]
    import_text(admin, sid, "hy2://pw@a.example.com:443?sni=a.example.com&mport=11665-11702#HY2-URI")
    import_text(
        admin,
        sid,
        "name: HY2-YAML\ntype: hysteria2\nserver: b.example.com\nport: 443\nports: 11665-11702\npassword: pw\nup: 10 Mbps\ndown: 100 Mbps\nhop-interval: 15\n",
    )

    p = create_profile(admin)
    base_profile = {
        "name": "HY2方案",
        "groups": [{"name": "Proxy", "members": [{"kind": "filter", "name_regex": "HY2"}]}],
        "rules": [{"type": "MATCH", "target": "Proxy"}],
    }
    saved = admin.put(
        f"/api/profiles/{p['id']}",
        json={**base_profile, "hy2_up": " 50 Mbps ", "hy2_down": "500 Mbps"},
    ).json()
    assert saved["profile"]["hy2_up"] == "50 Mbps"
    assert saved["profile"]["hy2_down"] == "500 Mbps"
    assert saved["profile"]["hy2_hop_interval"] == 30

    cfg = yaml.safe_load(admin.get(f"/api/profiles/{p['id']}/preview").json()["content"])
    proxies = {x["name"]: x for x in cfg["proxies"]}
    assert proxies["HY2-URI"]["up"] == "50 Mbps" and proxies["HY2-URI"]["down"] == "500 Mbps"
    assert proxies["HY2-URI"]["hop-interval"] == 30 and proxies["HY2-URI"]["ports"] == "11665-11702"
    assert proxies["HY2-YAML"]["up"] == "50 Mbps" and proxies["HY2-YAML"]["down"] == "500 Mbps"
    assert proxies["HY2-YAML"]["hop-interval"] == 30 and proxies["HY2-YAML"]["ports"] == "11665-11702"

    cleared = admin.put(
        f"/api/profiles/{p['id']}",
        json={**base_profile, "hy2_up": "", "hy2_down": "   ", "hy2_hop_interval": None},
    ).json()
    assert cleared["profile"]["hy2_up"] is None
    assert cleared["profile"]["hy2_down"] is None
    assert cleared["profile"]["hy2_hop_interval"] is None

    cfg2 = yaml.safe_load(admin.get(f"/api/profiles/{p['id']}/preview").json()["content"])
    proxies2 = {x["name"]: x for x in cfg2["proxies"]}
    assert "up" not in proxies2["HY2-URI"] and "down" not in proxies2["HY2-URI"] and "hop-interval" not in proxies2["HY2-URI"]
    assert proxies2["HY2-YAML"]["up"] == "10 Mbps" and proxies2["HY2-YAML"]["down"] == "100 Mbps"
    assert proxies2["HY2-YAML"]["hop-interval"] == 15


def test_preview_draft_does_not_persist(admin):
    import_hk(admin)
    p = create_profile(admin)
    admin.put(f"/api/profiles/{p['id']}", json=GOOD)

    draft = {**GOOD, "mixed_port": 7899, "allow_lan": True}
    resp = admin.post(f"/api/profiles/{p['id']}/preview", json=draft)
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True and body["errors"] == []
    assert "mixed-port: 7899" in body["content"]
    assert "allow-lan: true" in body["content"]

    # Database should remain untouched
    saved = admin.get(f"/api/profiles/{p['id']}").json()["profile"]
    assert saved["mixed_port"] == 7890
    assert saved["allow_lan"] is False

    # Invalid custom_yaml in draft returns ok=False with options issue
    bad_draft = {**GOOD, "custom_yaml": "bad: [yaml"}
    bad_resp = admin.post(f"/api/profiles/{p['id']}/preview", json=bad_draft).json()
    assert bad_resp["ok"] is False and bad_resp["content"] is None
    assert any(i["section"] == "options" for i in bad_resp["issues"])

    # 404 / 400 checks
    assert admin.post("/api/profiles/9999/preview", json=draft).status_code == 404
    assert admin.post(f"/api/profiles/{p['id']}/preview", params={"target": "surge"}, json=draft).status_code == 400
