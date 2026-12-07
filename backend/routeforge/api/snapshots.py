"""方案历史快照与回滚。"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from routeforge.api.deps import CacheDep, SessionDep, require_admin
from routeforge.db.models import ProfileRow, ProfileSnapshot, utcnow
from routeforge.ir.profile import Profile

router = APIRouter(
    prefix="/api/profiles/{profile_id}/snapshots",
    tags=["snapshots"],
    dependencies=[Depends(require_admin)],
)


class SnapshotSummary(BaseModel):
    id: int
    profile_id: int
    created_at: datetime
    summary: str


class SnapshotDetail(BaseModel):
    id: int
    profile_id: int
    created_at: datetime
    summary: str
    profile: Profile
    profile_json: str


class ProfileOut(BaseModel):
    id: int
    token: str
    last_good_at: datetime | None
    profile: Profile


def _snapshot_summary(profile: Profile) -> str:
    return f"{len(profile.groups)} 个分组 · {len(profile.rules)} 条规则 · {len(profile.rule_providers)} 个规则集"


def record_snapshot(
    session: Session,
    row: ProfileRow,
    max_keep: int = 20,
    *,
    commit: bool = True,
) -> ProfileSnapshot | None:
    """若方案内容较最新快照发生变化，则记录一条新快照并裁剪超出 max_keep 的旧快照。"""
    if row.id is None:
        return None
    profile = row.to_profile()
    profile_json = profile.model_dump_json()

    latest = session.exec(
        select(ProfileSnapshot)
        .where(ProfileSnapshot.profile_id == row.id)
        .order_by(ProfileSnapshot.id.desc())
        .limit(1)
    ).first()
    if latest is not None and latest.profile_json == profile_json:
        return None

    snap = ProfileSnapshot(
        profile_id=row.id,
        created_at=utcnow(),
        summary=_snapshot_summary(profile),
        profile_json=profile_json,
    )
    session.add(snap)
    session.flush()

    if max_keep > 0:
        all_snaps = session.exec(
            select(ProfileSnapshot)
            .where(ProfileSnapshot.profile_id == row.id)
            .order_by(ProfileSnapshot.id.desc())
        ).all()
        for old in all_snaps[max_keep:]:
            session.delete(old)

    if commit:
        session.commit()
        session.refresh(snap)
    return snap


def _get_profile(session: Session, profile_id: int) -> ProfileRow:
    row = session.get(ProfileRow, profile_id)
    if row is None:
        raise HTTPException(status_code=404, detail="方案不存在")
    return row


def _get_snapshot(session: Session, profile_id: int, snapshot_id: int) -> ProfileSnapshot:
    snap = session.get(ProfileSnapshot, snapshot_id)
    if snap is None or snap.profile_id != profile_id:
        raise HTTPException(status_code=404, detail="快照不存在")
    return snap


@router.get("", response_model=list[SnapshotSummary])
def list_snapshots(profile_id: int, session: SessionDep) -> list[SnapshotSummary]:
    _get_profile(session, profile_id)
    rows = session.exec(
        select(ProfileSnapshot)
        .where(ProfileSnapshot.profile_id == profile_id)
        .order_by(ProfileSnapshot.id.desc())
    ).all()
    return [
        SnapshotSummary(id=r.id, profile_id=r.profile_id, created_at=r.created_at, summary=r.summary)
        for r in rows
    ]


@router.get("/{snapshot_id}", response_model=SnapshotDetail)
def get_snapshot(profile_id: int, snapshot_id: int, session: SessionDep) -> SnapshotDetail:
    _get_profile(session, profile_id)
    snap = _get_snapshot(session, profile_id, snapshot_id)
    return SnapshotDetail(
        id=snap.id,
        profile_id=snap.profile_id,
        created_at=snap.created_at,
        summary=snap.summary,
        profile=Profile.model_validate_json(snap.profile_json),
        profile_json=snap.profile_json,
    )


@router.post("/{snapshot_id}/restore", response_model=ProfileOut)
def restore_snapshot(
    profile_id: int,
    snapshot_id: int,
    session: SessionDep,
    cache: CacheDep,
) -> ProfileOut:
    row = _get_profile(session, profile_id)
    snap = _get_snapshot(session, profile_id, snapshot_id)
    restored = Profile.model_validate_json(snap.profile_json)
    # 恢复前先保存当前版本快照，避免误操作无法回退
    record_snapshot(session, row, commit=False)
    row.set_profile(restored)
    session.add(row)
    session.commit()
    session.refresh(row)
    cache.invalidate()
    return ProfileOut(
        id=row.id,
        token=row.token,
        last_good_at=row.last_good_at,
        profile=row.to_profile(),
    )
