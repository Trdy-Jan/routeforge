"""全量数据库备份导出与导入。

安全说明：
- JSON 导出会排除敏感认证键（`admin_password_hash`、`session_secret`），避免管理员密码哈希或会话密钥随备份泄露。
- JSON 导入同样忽略上述敏感键，不会覆盖当前实例的管理员密码与会话密钥。
- SQLite 原始 `.db` 导出使用 SQLite 在线备份 API 生成一致快照，包含完整数据库文件，请妥善保管。
"""

import os
import sqlite3
import tempfile
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ValidationError
from sqlmodel import Session, delete, select

from routeforge.api.deps import CacheDep, SessionDep, require_admin
from routeforge.auth import ADMIN_HASH_KEY, SESSION_SECRET_KEY
from routeforge.db.models import NodeRow, ProfileRow, ProfileSnapshot, Setting, Source, utcnow
from routeforge.ir.node import NodeAdapter
from routeforge.ir.profile import Profile
from routeforge.openclash import CONFIG_KEY as OPENCLASH_CONFIG_KEY
from routeforge.openclash import OpenClashConfig

router = APIRouter(prefix="/api/backup", tags=["backup"], dependencies=[Depends(require_admin)])

BACKUP_VERSION = 1
EXCLUDED_SETTING_KEYS = frozenset({ADMIN_HASH_KEY, SESSION_SECRET_KEY})


class SourceBackup(BaseModel):
    id: int
    kind: Literal["manual", "subscription"]
    name: str = Field(min_length=1, max_length=200)
    url: str | None = None
    refresh_interval: int = Field(default=360, ge=0)
    user_agent: str = "clash.meta"
    last_fetched_at: datetime | None = None
    last_error: str | None = None
    userinfo: dict[str, Any] | None = None


class NodeBackup(BaseModel):
    id: int | None = None
    source_id: int
    name: str = Field(min_length=1, max_length=200)
    data: dict[str, Any]
    enabled: bool = True
    position: int = 0


class ProfileBackup(BaseModel):
    id: int
    name: str = Field(min_length=1, max_length=100)
    token: str = Field(min_length=1, max_length=200)
    data: dict[str, Any]
    last_good: dict[str, Any] | None = None
    last_good_at: datetime | None = None


class BackupPayload(BaseModel):
    version: int = BACKUP_VERSION
    exported_at: datetime | str | None = None
    sources: list[SourceBackup] = Field(default_factory=list)
    nodes: list[NodeBackup] = Field(default_factory=list)
    profiles: list[ProfileBackup] = Field(default_factory=list)
    settings: dict[str, str] = Field(default_factory=dict)


class BackupImportOut(BaseModel):
    sources: int
    nodes: int
    profiles: int


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.isoformat()


def _normalize_dt(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def _export_json(session: Session) -> dict[str, Any]:
    sources = session.exec(select(Source).order_by(Source.id)).all()
    nodes = session.exec(select(NodeRow).order_by(NodeRow.id)).all()
    profiles = session.exec(select(ProfileRow).order_by(ProfileRow.id)).all()
    settings_rows = session.exec(select(Setting).order_by(Setting.key)).all()

    return {
        "version": BACKUP_VERSION,
        "exported_at": utcnow().isoformat(),
        "sources": [
            {
                "id": s.id,
                "kind": s.kind,
                "name": s.name,
                "url": s.url,
                "refresh_interval": s.refresh_interval,
                "user_agent": s.user_agent,
                "last_fetched_at": _iso(s.last_fetched_at),
                "last_error": s.last_error,
                "userinfo": s.userinfo,
            }
            for s in sources
        ],
        "nodes": [
            {
                "id": n.id,
                "source_id": n.source_id,
                "name": n.name,
                "data": n.data,
                "enabled": n.enabled,
                "position": n.position,
            }
            for n in nodes
        ],
        "profiles": [
            {
                "id": p.id,
                "name": p.name,
                "token": p.token,
                "data": p.data,
                "last_good": p.last_good,
                "last_good_at": _iso(p.last_good_at),
            }
            for p in profiles
        ],
        "settings": {
            row.key: row.value
            for row in settings_rows
            if row.key not in EXCLUDED_SETTING_KEYS
        },
    }


def _export_sqlite_bytes(request: Request) -> bytes:
    db_url = request.app.state.settings.database_url
    if not db_url.startswith("sqlite:"):
        raise HTTPException(status_code=400, detail="当前数据库不是 SQLite，不支持导出 .db 文件")

    fd, tmp_path = tempfile.mkstemp(suffix=".db", prefix="routeforge-backup-")
    os.close(fd)
    try:
        raw_conn = request.app.state.engine.raw_connection()
        try:
            src = raw_conn.driver_connection
            dst = sqlite3.connect(tmp_path)
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            raw_conn.close()
        with open(tmp_path, "rb") as f:
            return f.read()
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


@router.get("/export")
def export_backup(
    request: Request,
    session: SessionDep,
    format: str = Query(default="json"),
) -> Response:
    fmt = format.lower().strip()
    ts = utcnow().strftime("%Y%m%d-%H%M%S")
    if fmt == "json":
        payload = _export_json(session)
        return JSONResponse(
            content=payload,
            headers={"Content-Disposition": f'attachment; filename="routeforge-backup-{ts}.json"'},
        )
    if fmt == "sqlite":
        data = _export_sqlite_bytes(request)
        return Response(
            content=data,
            media_type="application/x-sqlite3",
            headers={"Content-Disposition": f'attachment; filename="routeforge-backup-{ts}.db"'},
        )
    raise HTTPException(status_code=400, detail=f"不支持的备份格式：{format}（仅支持 json 或 sqlite）")


def _validate_payload(body: BackupPayload) -> None:
    if body.version != BACKUP_VERSION:
        raise HTTPException(status_code=422, detail=f"不支持的备份版本：{body.version}")

    source_ids: set[int] = set()
    for src in body.sources:
        if src.id in source_ids:
            raise HTTPException(status_code=422, detail=f"存在重复的来源 ID：{src.id}")
        source_ids.add(src.id)

    for idx, node in enumerate(body.nodes):
        if node.source_id not in source_ids:
            raise HTTPException(
                status_code=422,
                detail=f"节点 #{idx + 1}（{node.name}）引用了不存在的来源 ID：{node.source_id}",
            )
        try:
            NodeAdapter.validate_python(node.data)
        except ValidationError as e:
            raise HTTPException(status_code=422, detail=f"节点「{node.name}」数据无效：{e.errors()[0]['msg']}") from e

    profile_ids: set[int] = set()
    profile_tokens: set[str] = set()
    for prof in body.profiles:
        if prof.id in profile_ids:
            raise HTTPException(status_code=422, detail=f"存在重复的方案 ID：{prof.id}")
        if prof.token in profile_tokens:
            raise HTTPException(status_code=422, detail=f"存在重复的方案订阅令牌：{prof.name}")
        profile_ids.add(prof.id)
        profile_tokens.add(prof.token)
        try:
            Profile.model_validate({**prof.data, "name": prof.name})
        except ValidationError as e:
            raise HTTPException(status_code=422, detail=f"方案「{prof.name}」数据无效：{e.errors()[0]['msg']}") from e

    if OPENCLASH_CONFIG_KEY in body.settings:
        try:
            OpenClashConfig.model_validate_json(body.settings[OPENCLASH_CONFIG_KEY])
        except ValidationError as e:
            raise HTTPException(status_code=422, detail=f"OpenClash 配置格式无效：{e.errors()[0]['msg']}") from e


@router.post("/import", response_model=BackupImportOut)
def import_backup(body: BackupPayload, session: SessionDep, cache: CacheDep) -> BackupImportOut:
    _validate_payload(body)

    try:
        session.exec(delete(ProfileSnapshot))
        session.exec(delete(NodeRow))
        session.exec(delete(ProfileRow))
        session.exec(delete(Source))
        session.exec(delete(Setting).where(Setting.key.notin_(EXCLUDED_SETTING_KEYS)))
        session.flush()

        for src in body.sources:
            session.add(
                Source(
                    id=src.id,
                    kind=src.kind,
                    name=src.name,
                    url=src.url,
                    refresh_interval=src.refresh_interval,
                    user_agent=src.user_agent,
                    last_fetched_at=_normalize_dt(src.last_fetched_at),
                    last_error=src.last_error,
                    userinfo=src.userinfo,
                )
            )
        session.flush()

        for node in body.nodes:
            session.add(
                NodeRow(
                    id=node.id,
                    source_id=node.source_id,
                    name=node.name,
                    data=node.data,
                    enabled=node.enabled,
                    position=node.position,
                )
            )

        for prof in body.profiles:
            session.add(
                ProfileRow(
                    id=prof.id,
                    name=prof.name,
                    token=prof.token,
                    data=prof.data,
                    last_good=prof.last_good,
                    last_good_at=_normalize_dt(prof.last_good_at),
                )
            )

        for key, value in body.settings.items():
            if key in EXCLUDED_SETTING_KEYS:
                continue
            session.add(Setting(key=key, value=value))

        session.commit()
    except Exception:
        session.rollback()
        raise

    cache.invalidate()
    return BackupImportOut(
        sources=len(body.sources),
        nodes=len(body.nodes),
        profiles=len(body.profiles),
    )
