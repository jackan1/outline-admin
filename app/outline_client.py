"""Outline Management API client."""
from __future__ import annotations

import base64
import logging
import os
import re
from typing import Any
from urllib.parse import urlparse, urlunparse

import httpx

logger = logging.getLogger("outline-admin")

_HOST_RE = re.compile(
    r"^(?:"
    r"(?:\d{1,3}\.){3}\d{1,3}"
    r"|"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*"
    r")$"
)


class OutlineError(Exception):
    pass


def validate_public_host(host: str) -> str:
    host = host.strip()
    if not host:
        raise OutlineError("新 IP / 主机名不能为空")
    if "://" in host or "/" in host or "@" in host or " " in host:
        raise OutlineError("请只填 IP 或主机名，不要带 https:// 或路径")
    if not _HOST_RE.fullmatch(host):
        raise OutlineError(f"无效的 IP / 主机名: {host}")
    if re.fullmatch(r"(?:\d{1,3}\.){3}\d{1,3}", host):
        parts = [int(p) for p in host.split(".")]
        if any(p > 255 for p in parts):
            raise OutlineError(f"无效的 IPv4: {host}")
    return host


def replace_api_url_host(api_url: str, new_host: str) -> str:
    parsed = urlparse(api_url.strip())
    if not parsed.scheme or not parsed.netloc:
        raise OutlineError("当前 Outline API URL 格式无效")
    port = parsed.port
    netloc = f"{new_host}:{port}" if port else new_host
    return urlunparse(
        (parsed.scheme, netloc, parsed.path, parsed.params, parsed.query, parsed.fragment)
    ).rstrip("/")


def rewrite_ss_host(access_url: str, new_host: str) -> str:
    if not access_url.startswith("ss://") or "@" not in access_url:
        raise OutlineError("本地密钥不是有效的 ss:// 链接，无法改写主机")
    userinfo, after = access_url[5:].split("@", 1)
    path = ""
    hostport = after
    if "/" in after:
        hostport, rest = after.split("/", 1)
        path = "/" + rest
    if ":" not in hostport:
        raise OutlineError("ss:// 缺少端口，无法改写主机")
    _, port_s = hostport.rsplit(":", 1)
    if not port_s.isdigit():
        raise OutlineError(f"ss:// 端口无效: {port_s}")
    return f"ss://{userinfo}@{new_host}:{port_s}{path}"


def host_from_api_url(url: str) -> str:
    try:
        return url.split("://", 1)[1].split(":", 1)[0]
    except Exception:  # noqa: BLE001
        return ""


def resolve_new_api_url(body_host: str, old_url: str) -> tuple[str, str]:
    raw = body_host.strip()
    if not raw:
        raise OutlineError("新 IP / 主机名不能为空")
    if raw.startswith("http://") or raw.startswith("https://"):
        parsed = urlparse(raw)
        if not parsed.netloc or not parsed.path or parsed.path == "/":
            raise OutlineError("apiUrl 缺少路径（access.txt 里那段随机串），请整段粘贴")
        host = parsed.hostname or ""
        if not host:
            raise OutlineError(f"无法从 URL 解析主机: {raw}")
        return raw.rstrip("/"), host
    new_host = validate_public_host(raw)
    if not old_url:
        raise OutlineError(
            "还没有 Outline API URL，无法只填 IP。"
            "请粘贴 Outline Server access.txt 中的整段 apiUrl"
        )
    return replace_api_url_host(old_url, new_host), new_host


def _in_docker() -> bool:
    return os.path.exists("/.dockerenv")


def _with_host(api: str, host: str) -> str:
    parsed = urlparse(api)
    port = parsed.port
    netloc = f"{host}:{port}" if port else host
    return urlunparse(
        (parsed.scheme, netloc, parsed.path, parsed.params, parsed.query, parsed.fragment)
    ).rstrip("/")


def _candidate_bases(api: str) -> list[str]:
    """Prefer the Docker host gateway; public-IP hairpin often times out on AWS."""
    api = api.rstrip("/")
    host = urlparse(api).hostname or ""
    local = "host.docker.internal" if _in_docker() else "127.0.0.1"
    if host in ("127.0.0.1", "localhost", "host.docker.internal"):
        return [api]
    local_api = _with_host(api, local)
    if _in_docker():
        return [local_api, api]
    return [api, local_api]


async def _request(method: str, api: str, path: str, **kwargs: Any) -> httpx.Response:
    timeout = httpx.Timeout(15.0, connect=3.0)
    last_err = "unknown"
    async with httpx.AsyncClient(verify=False, timeout=timeout) as client:
        for base in _candidate_bases(api):
            url = f"{base.rstrip('/')}{path}"
            try:
                return await client.request(method, url, **kwargs)
            except httpx.RequestError as e:
                last_err = f"{type(e).__name__}: {e}"
                logger.info("outline %s %s: %s", method, url, last_err)
    raise OutlineError(
        f"无法连接 Outline API（{last_err}）。"
        "请确认 shadowbox 已启动；若在同一台机器，API 端口需对本机开放。"
    )


async def list_remote_keys(api: str) -> list[dict[str, Any]]:
    resp = await _request("GET", api, "/access-keys")
    if resp.status_code >= 400:
        raise OutlineError(f"列出密钥失败 HTTP {resp.status_code}: {resp.text[:300]}")
    data = resp.json()
    return list(data.get("accessKeys") or data if isinstance(data, list) else [])


async def create_remote_key(
    api: str, name: str = "", port: int | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {}
    if name:
        body["name"] = name
    if port is not None and port > 0:
        body["port"] = port

    resp = await _request("POST", api, "/access-keys", json=body if body else None)
    if resp.status_code >= 400 and port is not None and port > 0:
        r_port = await _request(
            "PUT", api, "/server/port-for-new-access-keys", json={"port": port},
        )
        if r_port.status_code >= 400:
            raise OutlineError(
                f"设置新密钥端口 {port} 失败 HTTP {r_port.status_code}: "
                f"{r_port.text[:300]}"
            )
        create_body = {"name": name} if name else None
        resp = await _request("POST", api, "/access-keys", json=create_body)

    if resp.status_code >= 400:
        raise OutlineError(f"创建密钥失败 HTTP {resp.status_code}: {resp.text[:300]}")

    key = resp.json()
    kid = str(key.get("id", ""))
    if name and str(key.get("name") or "") != name:
        r2 = await _request("PUT", api, f"/access-keys/{kid}/name", json={"name": name})
        if r2.status_code >= 400:
            logger.warning("rename outline key %s failed: %s", kid, r2.text[:200])
        else:
            key["name"] = name

    if port is not None and port > 0:
        actual = int(key.get("port") or 0)
        if actual != port:
            raise OutlineError(
                f"请求端口 {port}，但 Outline 实际分配了 {actual}。"
            )
        key["port"] = port
        key["accessUrl"] = rebuild_access_url(key)

    return key


async def delete_remote_key(api: str, outline_key_id: str) -> None:
    resp = await _request("DELETE", api, f"/access-keys/{outline_key_id}")
    if resp.status_code not in (200, 204, 404) and resp.status_code >= 400:
        raise OutlineError(f"删除密钥失败 HTTP {resp.status_code}: {resp.text[:300]}")


async def ping_url(api_url: str) -> dict[str, Any]:
    api = api_url.rstrip("/")
    resp = await _request("GET", api, "/access-keys")
    if resp.status_code >= 400:
        raise OutlineError(f"连接失败 HTTP {resp.status_code}: {resp.text[:300]}")
    keys = resp.json().get("accessKeys") or []
    return {"ok": True, "api_url_host": api.split("/")[2], "remote_key_count": len(keys)}


async def set_remote_hostname(hostname: str, api_url: str) -> None:
    resp = await _request(
        "PUT", api_url, "/server/hostname-for-access-keys", json={"hostname": hostname},
    )
    if resp.status_code >= 400:
        raise OutlineError(
            f"设置 Outline 服务端 hostname 失败 HTTP {resp.status_code}: "
            f"{resp.text[:300]}"
        )


def access_url_from_key(key: dict[str, Any], host: str | None = None) -> str:
    password = str(key.get("password") or "")
    port = int(key.get("port") or 0)
    if password and port and host:
        return rebuild_access_url(key, host=host)
    url = key.get("accessUrl")
    if url and isinstance(url, str) and url.startswith("ss://"):
        return url
    return rebuild_access_url(key, host=host)


def rebuild_access_url(key: dict[str, Any], host: str | None = None) -> str:
    method = str(key.get("method") or "chacha20-ietf-poly1305")
    password = str(key.get("password") or "")
    port = int(key.get("port") or 0)
    if not password or not port:
        raise OutlineError("密钥缺少 password/port，无法生成 ss://")
    if not host:
        existing = key.get("accessUrl") or ""
        if "@" in existing:
            try:
                host = existing.split("@", 1)[1].split(":", 1)[0]
            except Exception:  # noqa: BLE001
                host = "127.0.0.1"
        else:
            host = "127.0.0.1"
    userinfo = base64.urlsafe_b64encode(f"{method}:{password}".encode()).decode().rstrip("=")
    return f"ss://{userinfo}@{host}:{port}/?outline=1"
