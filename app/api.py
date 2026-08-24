from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import crypto, outline_client as outline_svc
from app.auth import make_token, require_admin
from app.config import get_settings
from app.db import AccessKey, Setting, get_session
from app.outline_client import OutlineError

logger = logging.getLogger("outline-admin")

router = APIRouter(prefix="/api/v1")


class LoginBody(BaseModel):
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class OutlineKeyCreate(BaseModel):
    name: str = Field(default="", max_length=64)
    port: int | None = Field(default=None, ge=1, le=65535)


class OutlineKeyOut(BaseModel):
    id: uuid.UUID
    outline_key_id: str
    name: str
    port: int
    method: str
    access_url: str
    created_at: datetime
    updated_at: datetime


class OutlineStatusOut(BaseModel):
    configured: bool
    ok: bool = False
    message: str = ""
    api_url_host: str | None = None
    remote_key_count: int | None = None


class OutlineHostUpdate(BaseModel):
    host: str = Field(..., min_length=1, max_length=512)


class OutlineHostUpdateOut(BaseModel):
    old_host: str
    new_host: str
    keys_updated: int
    remote_hostname_ok: bool
    remote_hostname_message: str = ""
    ping_ok: bool
    ping_message: str = ""
    keys: list[OutlineKeyOut]


async def _get_api_url(session: AsyncSession) -> str:
    row = await session.get(Setting, "outline_api_url")
    if row is not None:
        return crypto.decrypt(row.value_encrypted).rstrip("/")
    return (get_settings().outline_api_url or "").rstrip("/")


async def _set_api_url(session: AsyncSession, url: str) -> None:
    row = await session.get(Setting, "outline_api_url")
    blob = crypto.encrypt(url.rstrip("/"))
    if row is None:
        session.add(Setting(key="outline_api_url", value_encrypted=blob))
    else:
        row.value_encrypted = blob


def _to_out(row: AccessKey) -> OutlineKeyOut:
    return OutlineKeyOut(
        id=row.id,
        outline_key_id=row.outline_key_id,
        name=row.name,
        port=row.port,
        method=row.method,
        access_url=crypto.decrypt(row.access_url_encrypted),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_out_safe(row: AccessKey) -> OutlineKeyOut:
    try:
        return _to_out(row)
    except Exception:
        return OutlineKeyOut(
            id=row.id,
            outline_key_id=row.outline_key_id,
            name=row.name,
            port=row.port,
            method=row.method,
            access_url="（解密失败：APP_MASTER_KEY 不匹配或数据损坏，可同步或删除）",
            created_at=row.created_at,
            updated_at=row.updated_at,
        )


@router.post("/auth/login", response_model=TokenOut)
async def login(body: LoginBody) -> TokenOut:
    if body.password != get_settings().admin_password:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "密码错误")
    return TokenOut(access_token=make_token())


@router.get("/outline/status", response_model=OutlineStatusOut)
async def outline_status(
    _: Annotated[str, Depends(require_admin)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OutlineStatusOut:
    url = await _get_api_url(session)
    if not url:
        return OutlineStatusOut(
            configured=False,
            message="未配置 Outline API URL，请点右上「配置服务器」粘贴 access.txt 的 apiUrl",
        )
    try:
        info = await outline_svc.ping_url(url)
        return OutlineStatusOut(
            configured=True,
            ok=True,
            message="已连接 Outline 服务器",
            api_url_host=info.get("api_url_host"),
            remote_key_count=info.get("remote_key_count"),
        )
    except OutlineError as e:
        return OutlineStatusOut(configured=True, ok=False, message=str(e))
    except Exception as e:  # noqa: BLE001
        return OutlineStatusOut(
            configured=True, ok=False, message=f"检查失败：{type(e).__name__}: {e}",
        )


@router.get("/outline/keys", response_model=list[OutlineKeyOut])
async def list_keys(
    _: Annotated[str, Depends(require_admin)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[OutlineKeyOut]:
    rows = (
        await session.execute(select(AccessKey).order_by(AccessKey.created_at.desc()))
    ).scalars().all()
    return [_to_out_safe(r) for r in rows]


@router.post("/outline/keys", response_model=OutlineKeyOut, status_code=status.HTTP_201_CREATED)
async def create_key(
    body: OutlineKeyCreate,
    _: Annotated[str, Depends(require_admin)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OutlineKeyOut:
    url = await _get_api_url(session)
    if not url:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "请先配置 Outline API URL")
    try:
        remote = await outline_svc.create_remote_key(
            url, name=body.name.strip(), port=body.port,
        )
        host = outline_svc.host_from_api_url(url) or "127.0.0.1"
        access_url = outline_svc.access_url_from_key(remote, host=host)
    except OutlineError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e)) from e

    row = AccessKey(
        outline_key_id=str(remote["id"]),
        name=str(remote.get("name") or body.name or ""),
        port=int(remote["port"]),
        method=str(remote.get("method") or "chacha20-ietf-poly1305"),
        access_url_encrypted=crypto.encrypt(access_url),
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _to_out(row)


@router.delete("/outline/keys/{kid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_key(
    kid: uuid.UUID,
    _: Annotated[str, Depends(require_admin)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    row = await session.get(AccessKey, kid)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "密钥不存在")
    url = await _get_api_url(session)
    if url:
        try:
            await outline_svc.delete_remote_key(url, row.outline_key_id)
        except OutlineError as e:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e)) from e
    await session.delete(row)
    await session.commit()


@router.post("/outline/sync", response_model=list[OutlineKeyOut])
async def sync_keys(
    _: Annotated[str, Depends(require_admin)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[OutlineKeyOut]:
    url = await _get_api_url(session)
    if not url:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "请先配置 Outline API URL")
    try:
        remote_keys = await outline_svc.list_remote_keys(url)
        host = outline_svc.host_from_api_url(url) or "127.0.0.1"
    except OutlineError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e)) from e

    existing = {
        r.outline_key_id: r
        for r in (await session.execute(select(AccessKey))).scalars().all()
    }
    for rk in remote_keys:
        oid = str(rk["id"])
        access_url = outline_svc.access_url_from_key(rk, host=host)
        if oid in existing:
            row = existing[oid]
            row.name = str(rk.get("name") or row.name)
            row.port = int(rk["port"])
            row.method = str(rk.get("method") or row.method)
            row.access_url_encrypted = crypto.encrypt(access_url)
        else:
            session.add(
                AccessKey(
                    outline_key_id=oid,
                    name=str(rk.get("name") or ""),
                    port=int(rk["port"]),
                    method=str(rk.get("method") or "chacha20-ietf-poly1305"),
                    access_url_encrypted=crypto.encrypt(access_url),
                )
            )
    await session.commit()
    rows = (
        await session.execute(select(AccessKey).order_by(AccessKey.created_at.desc()))
    ).scalars().all()
    return [_to_out_safe(r) for r in rows]


@router.put("/outline/host", response_model=OutlineHostUpdateOut)
async def update_host(
    body: OutlineHostUpdate,
    _: Annotated[str, Depends(require_admin)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OutlineHostUpdateOut:
    old_url = await _get_api_url(session)
    old_host = outline_svc.host_from_api_url(old_url)
    try:
        new_url, new_host = outline_svc.resolve_new_api_url(body.host, old_url)
    except OutlineError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e

    ping_ok = False
    ping_message = ""
    try:
        info = await outline_svc.ping_url(new_url)
        ping_ok = True
        ping_message = f"已连通，远端 {info.get('remote_key_count', 0)} 把密钥"
    except OutlineError as e:
        ping_message = str(e)
    except Exception as e:  # noqa: BLE001
        ping_message = f"{type(e).__name__}: {e}"

    remote_ok = False
    remote_msg = ""
    try:
        await outline_svc.set_remote_hostname(new_host, api_url=new_url)
        remote_ok = True
        remote_msg = "已更新 Outline 服务端 hostname"
    except OutlineError as e:
        remote_msg = str(e)
    except Exception as e:  # noqa: BLE001
        remote_msg = f"{type(e).__name__}: {e}"

    await _set_api_url(session, new_url)

    rows = (await session.execute(select(AccessKey))).scalars().all()
    updated = 0
    skipped = 0
    for row in rows:
        try:
            old_ss = crypto.decrypt(row.access_url_encrypted)
            new_ss = outline_svc.rewrite_ss_host(old_ss, new_host)
        except Exception:  # noqa: BLE001
            skipped += 1
            continue
        if new_ss != old_ss:
            row.access_url_encrypted = crypto.encrypt(new_ss)
            updated += 1
    await session.commit()
    if skipped:
        logger.warning("outline host update: skipped %d undecryptable keys", skipped)

    out_rows = (
        await session.execute(select(AccessKey).order_by(AccessKey.created_at.desc()))
    ).scalars().all()
    return OutlineHostUpdateOut(
        old_host=old_host,
        new_host=new_host,
        keys_updated=updated,
        remote_hostname_ok=remote_ok,
        remote_hostname_message=remote_msg,
        ping_ok=ping_ok,
        ping_message=ping_message,
        keys=[_to_out_safe(r) for r in out_rows],
    )
