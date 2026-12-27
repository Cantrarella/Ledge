# -*- coding: utf-8 -*-
"""HTTP 客户端工具：本地地址自动绕过系统代理（避免 Clash 等代理拦截 127.0.0.1）。"""
from __future__ import annotations

import ipaddress
import threading
from urllib.parse import urlsplit

import httpx

_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "0.0.0.0"}
_UNSET = object()
_SYS_PROXY: object = _UNSET
_EXPLICIT_PROXY: object = _UNSET
_PROXY_LOCK = threading.Lock()


def _normalize_proxy(server: str) -> str | None:
    """把代理字符串规范成 httpx 可用的 http(s):// 形式；socks 等当前未安装支持库的协议直接忽略，避免拼出非法 URL。"""
    s = str(server or "").strip()
    if not s:
        return None
    if "://" in s:
        scheme = s.split("://", 1)[0].lower()
        return s if scheme in ("http", "https") else None
    return "http://" + s


def _read_explicit_proxy() -> str | None:
    """读取显式配置的 Windows 系统代理或环境变量代理（不含盲扫本地端口）。"""
    value: str | None = None
    try:
        import winreg

        key_path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as k:
            enable, _ = winreg.QueryValueEx(k, "ProxyEnable")
            if enable:
                server, _ = winreg.QueryValueEx(k, "ProxyServer")
                server = str(server or "").strip()
                if "=" in server and "://" not in server:      # 形如 http=127.0.0.1:7897;https=127.0.0.1:7897;socks=...
                    parts = dict(p.split("=", 1) for p in server.split(";") if "=" in p)
                    server = (parts.get("https") or parts.get("http") or "").strip()
                value = _normalize_proxy(server)
    except Exception:  # noqa: BLE001
        value = None
    return value or _env_proxy()


def system_proxy(probe_local: bool = True) -> str | None:
    """读 Windows 的「系统代理」（Clash / v2ray 之类），没有就返回 None。

    - probe_local=True：适用于下载海外模型（GitHub / HuggingFace），无显式代理时尝试常见本地代理端口；
    - probe_local=False：适用于常规翻译 API（如国内可直连的 DeepSeek），仅在用户显式启用了系统/环境代理时才走代理。
    """
    global _SYS_PROXY, _EXPLICIT_PROXY
    with _PROXY_LOCK:
        if _EXPLICIT_PROXY is _UNSET:
            _EXPLICIT_PROXY = _read_explicit_proxy()
        explicit = _EXPLICIT_PROXY if isinstance(_EXPLICIT_PROXY, str) else None
        if not probe_local:
            return explicit
        if _SYS_PROXY is _UNSET:
            _SYS_PROXY = explicit or _probe_local_proxy()
        return _SYS_PROXY if isinstance(_SYS_PROXY, str) else None


def _env_proxy() -> str | None:
    import os

    for name in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY"):
        v = _normalize_proxy(os.environ.get(name) or "")
        if v:
            return v
    return None

def _probe_local_proxy() -> str | None:
    """很多代理软件（Clash / v2rayN 等）只在本地监听端口、不写系统代理，按常见端口试一下。"""
    import socket

    for port in (7897, 7890, 7891, 10809, 10808, 1080, 2080):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.15):
                return f"http://127.0.0.1:{port}"
        except Exception:  # noqa: BLE001
            continue
    return None


def is_local_url(url: str) -> bool:
    try:
        host = (urlsplit(url).hostname or "").lower()
    except Exception:  # noqa: BLE001
        return False
    if host in _LOCAL_HOSTS or host.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip.is_link_local    # 本机与局域网（手机）不走代理


def reset_proxy_cache() -> None:
    """重置缓存的系统代理状态，供网络环境切换或代理重连时刷新。"""
    global _SYS_PROXY, _EXPLICIT_PROXY
    with _PROXY_LOCK:
        _SYS_PROXY = _UNSET
        _EXPLICIT_PROXY = _UNSET


def make_client(url: str = "", timeout=30.0, use_proxy: bool = True, **kwargs) -> httpx.Client:
    """创建 httpx 客户端；本地地址不使用代理，远程地址自动识别 Windows 系统代理与环境变量代理（忽略不兼容协议）。"""
    kwargs.setdefault("follow_redirects", True)
    local = is_local_url(url)
    if local or not use_proxy:
        return httpx.Client(timeout=timeout, trust_env=False, **kwargs)
    if "proxy" not in kwargs:
        explicit = system_proxy(probe_local=False)
        if explicit:
            kwargs["proxy"] = explicit
    return httpx.Client(timeout=timeout, trust_env=False, **kwargs)
