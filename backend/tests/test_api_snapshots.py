from sqlmodel import Session

from routeforge.api.snapshots import record_snapshot
from routeforge.db.models import ProfileRow
from tests.test_api_profiles import GOOD, create_profile


def test_snapshots_requires_login(client):
    assert client.get("/api/profiles/1/snapshots").status_code == 401


def test_record_snapshot_dedup_and_prune(admin, app):
    p = create_profile(admin, name="快照方案")
    pid = p["id"]

    with Session(app.state.engine) as s:
        row = s.get(ProfileRow, pid)
        s1 = record_snapshot(s, row, max_keep=3)
        assert s1 is not None
        # 内容未变，不重复记录
        assert record_snapshot(s, row, max_keep=3) is None

        for i in range(4):
            prof = row.to_profile().model_copy(update={"name": f"版本-{i}"})
            row.set_profile(prof)
            s.add(row)
            s.commit()
            s.refresh(row)
            assert record_snapshot(s, row, max_keep=3) is not None

    items = admin.get(f"/api/profiles/{pid}/snapshots").json()
    assert len(items) == 3
    # 按最新优先排序
    assert items[0]["id"] > items[1]["id"] > items[2]["id"]
    assert "个分组" in items[0]["summary"]


def test_get_and_restore_snapshot(admin, app):
    p = create_profile(admin, name="原始名称")
    pid = p["id"]

    assert admin.put(f"/api/profiles/{pid}", json={**GOOD, "name": "版本一"}).status_code == 200
    with Session(app.state.engine) as s:
        row = s.get(ProfileRow, pid)
        snap1 = record_snapshot(s, row)
        assert snap1 is not None
        snap1_id = snap1.id

    assert admin.put(
        f"/api/profiles/{pid}",
        json={**GOOD, "name": "版本二", "rules": [{"type": "MATCH", "target": "DIRECT"}]},
    ).status_code == 200

    # 查看快照详情
    detail = admin.get(f"/api/profiles/{pid}/snapshots/{snap1_id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["id"] == snap1_id
    assert body["profile"]["name"] == "版本一"
    assert '"版本一"' in body["profile_json"]

    # 回滚到版本一
    app.state.openclash._dirty.clear()
    restored = admin.post(f"/api/profiles/{pid}/snapshots/{snap1_id}/restore", json={})
    assert restored.status_code == 200
    assert restored.json()["profile"]["name"] == "版本一"
    assert len(restored.json()["profile"]["rules"]) == len(GOOD["rules"])
    assert app.state.openclash._dirty.is_set()

    # 恢复前自动保存了「版本二」快照，列表现在应有 2 条
    snaps = admin.get(f"/api/profiles/{pid}/snapshots").json()
    assert len(snaps) == 2


def test_snapshot_not_found_cases(admin):
    p = create_profile(admin, name="A")
    p2 = create_profile(admin, name="B")
    assert admin.get("/api/profiles/9999/snapshots").status_code == 404
    assert admin.get(f"/api/profiles/{p['id']}/snapshots/9999").status_code == 404
    assert admin.post(f"/api/profiles/{p2['id']}/snapshots/9999/restore", json={}).status_code == 404
