import sqlite3

from sqlmodel import Session

from routeforge.auth import ADMIN_HASH_KEY, SESSION_SECRET_KEY
from routeforge.db.models import Setting
from tests.helpers import ADMIN_PASSWORD
from tests.test_api_profiles import GOOD, create_profile, import_hk


def test_backup_requires_login(client):
    assert client.get("/api/backup/export").status_code == 401
    assert client.post("/api/backup/import", json={"version": 1, "sources": [], "nodes": [], "profiles": []}).status_code == 401


def test_export_json_and_import_roundtrip(admin, app):
    import_hk(admin)
    p = create_profile(admin, name="主力方案")
    assert admin.put(f"/api/profiles/{p['id']}", json={**GOOD, "name": "主力方案"}).status_code == 200
    assert admin.put(
        "/api/openclash/settings",
        json={
            "router_url": "http://192.168.1.1",
            "username": "root",
            "password": "secret",
            "config_name": "main",
            "profile_id": p["id"],
            "auto_push": True,
        },
    ).status_code == 200

    resp = admin.get("/api/backup/export?format=json")
    assert resp.status_code == 200
    assert "attachment;" in resp.headers.get("content-disposition", "")
    exported = resp.json()

    assert exported["version"] == 1
    assert exported["exported_at"]
    assert len(exported["sources"]) == 1
    assert len(exported["nodes"]) == 1
    assert len(exported["profiles"]) == 1
    assert "openclash_config" in exported["settings"]
    assert ADMIN_HASH_KEY not in exported["settings"]
    assert SESSION_SECRET_KEY not in exported["settings"]

    # 记录原始认证哈希，确保导入后不被覆盖
    with Session(app.state.engine) as s:
        orig_hash = s.get(Setting, ADMIN_HASH_KEY).value
        orig_secret = s.get(Setting, SESSION_SECRET_KEY).value

    # 修改当前数据，再导入备份恢复
    create_profile(admin, name="临时方案")
    assert len(admin.get("/api/profiles").json()) == 2

    app.state.openclash._dirty.clear()
    imp = admin.post("/api/backup/import", json=exported)
    assert imp.status_code == 200
    assert imp.json() == {"sources": 1, "nodes": 1, "profiles": 1}
    assert app.state.openclash._dirty.is_set()

    profiles = admin.get("/api/profiles").json()
    assert len(profiles) == 1
    assert profiles[0]["name"] == "主力方案"
    assert profiles[0]["token"] == p["token"]

    oc = admin.get("/api/openclash/settings").json()
    assert oc["router_url"] == "http://192.168.1.1"
    assert oc["config_name"] == "main"
    assert oc["auto_push"] is True

    with Session(app.state.engine) as s:
        assert s.get(Setting, ADMIN_HASH_KEY).value == orig_hash
        assert s.get(Setting, SESSION_SECRET_KEY).value == orig_secret

    # 密码仍有效
    assert admin.post("/api/auth/logout", json={}).status_code == 200
    assert admin.post("/api/auth/login", json={"password": ADMIN_PASSWORD}).status_code == 200


def test_export_sqlite_returns_valid_database(admin, tmp_path):
    create_profile(admin, name="SQLite测试")
    resp = admin.get("/api/backup/export?format=sqlite")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/x-sqlite3"
    assert resp.content.startswith(b"SQLite format 3\x00")

    db_file = tmp_path / "downloaded.db"
    db_file.write_bytes(resp.content)
    conn = sqlite3.connect(db_file)
    try:
        names = [row[0] for row in conn.execute("SELECT name FROM profile").fetchall()]
        assert names == ["SQLite测试"]
    finally:
        conn.close()


def test_export_unsupported_format_is_400(admin):
    assert admin.get("/api/backup/export?format=xml").status_code == 400


def test_import_validation_errors(admin):
    # 版本不支持
    assert admin.post("/api/backup/import", json={"version": 99, "sources": [], "nodes": [], "profiles": []}).status_code == 422

    # 节点引用不存在的 source_id
    bad_node_ref = {
        "version": 1,
        "sources": [],
        "nodes": [{"id": 1, "source_id": 999, "name": "n1", "data": {"type": "ss", "name": "n1", "server": "a", "port": 1, "cipher": "aes-128-gcm", "password": "p"}}],
        "profiles": [],
    }
    assert admin.post("/api/backup/import", json=bad_node_ref).status_code == 422

    # 重复的方案 token
    bad_dup_token = {
        "version": 1,
        "sources": [],
        "nodes": [],
        "profiles": [
            {"id": 1, "name": "p1", "token": "same", "data": {"name": "p1"}},
            {"id": 2, "name": "p2", "token": "same", "data": {"name": "p2"}},
        ],
    }
    assert admin.post("/api/backup/import", json=bad_dup_token).status_code == 422

    # 非法的 openclash_config
    bad_oc = {
        "version": 1,
        "sources": [],
        "nodes": [],
        "profiles": [],
        "settings": {"openclash_config": "not-json"},
    }
    assert admin.post("/api/backup/import", json=bad_oc).status_code == 422
