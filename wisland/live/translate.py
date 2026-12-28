# -*- coding: utf-8 -*-
"""翻译：DeepSeek API（OpenAI 兼容，流式输出）。"""
from __future__ import annotations

import json
import threading
import time
from typing import Callable, Optional

import httpx

from .http_util import make_client, reset_proxy_cache

OnDelta = Optional[Callable[[str], None]]

DEFAULT_BASE_URL = "https://api.deepseek.com"
MODELS = {"deepseek-chat": "Chat", "deepseek-flash": "Flash", "deepseek-v4-pro": "Pro"}
# 高峰价，美元 / 百万 token：(缓存命中输入, 未命中输入, 输出)。非高峰为半价。
PRICES = {
    "deepseek-chat": (0.028, 0.27, 1.10),
    "deepseek-flash": (0.006, 0.30, 1.20),
    "deepseek-v4-pro": (0.044, 1.32, 3.96),
}
# 被替换下线的连接池延迟关闭时间（秒），需大于单句翻译的最长总时限，避免误杀其他线程正在进行的流式响应
RETIRED_CLIENT_CLOSE_S = 90.0


def usage_cost(model: str, usage: dict) -> float:
    """按高峰价估算一次请求的费用（美元）。"""
    hit, miss, out = PRICES.get(model, PRICES["deepseek-chat"])
    h = int(usage.get("prompt_cache_hit_tokens", 0) or 0)
    m = int(usage.get("prompt_cache_miss_tokens", 0) or 0)
    if not h and not m:
        m = int(usage.get("prompt_tokens", 0) or 0)
    o = int(usage.get("completion_tokens", 0) or 0)
    return (h * hit + m * miss + o * out) / 1e6


class TranslationCancelled(Exception):
    """过时的草稿被取消。"""


class TranslationDeadlineExceeded(TimeoutError):
    pass


class TranslationStream:
    """协作取消 + 总时限。"""
    def __init__(self, callback, cancelled, seconds=45.0, read_timeout=15.0):
        self.callback = callback
        self.cancelled = cancelled
        self.deadline = time.monotonic() + seconds
        self.read_timeout = read_timeout

    def checkpoint(self):
        if self.cancelled():
            raise TranslationCancelled()
        if time.monotonic() >= self.deadline:
            raise TranslationDeadlineExceeded("翻译超时")

    def __call__(self, piece):
        self.checkpoint()
        self.callback(piece)


def _checkpoint(callback):
    if hasattr(callback, "checkpoint"):
        callback.checkpoint()


def _timeout(callback, default):
    read = min(default, float(getattr(callback, "read_timeout", default)))
    return httpx.Timeout(default, connect=min(8.0, default), read=read)


# 固定的系统提示放在最前面，DeepSeek 会命中前缀缓存（输入价格显著降低）
SYSTEM_PROMPT = (
    "你是日语视频与动画的日译中字幕翻译。把用户给出【台词】中的日语译成准确、自然的简体中文字幕。\n"
    "要求：\n"
    "1. 只输出译文，不加解释、注音、原文、引号或说话人标签；若原句中明显包含两个人的问答或接话，用「 / 」将两人的话隔开。\n"
    "2. 口语化、简洁，符合中文字幕习惯；保留语气、情绪、时态、否定和疑问。\n"
    "3. 保留角色口癖与人设语气（如「〜にゃ」→喵、「〜ですわ」大小姐腔、「〜のじゃ」老派口吻、「〜っス」后辈腔），用自然的中文表达，不要抹平。\n"
    "4. 名台词、作品专有名词、招式名使用中文圈通行译法（如「全集中・水の呼吸」→全集中·水之呼吸，「知らない天井だ」→陌生的天花板）。\n"
    "5. 网络用语与俚语按语境意译：草→笑死，エモい→戳心/好有感觉，推し→本命/推，尊い→太神了，ワンチャン→有戏，陰キャ→阴角，"
    "やばい按褒贬选「绝了/不妙」。\n"
    "6. 谐音梗、双关尽量用中文谐音或保留笑点，实在不行就意译。\n"
    "7. 原文省略主语时不擅自补出，句子没说完时保留未完成的语气。\n"
    "8. 【上文】仅用于理解指代和语气，严禁重复翻译或合并【上文】中的内容，只输出【台词】这一句的译文。"
)


def build_messages(text: str, context: list[str]) -> list[dict]:
    parts = []
    ctx = [c for c in context if c]
    if ctx:
        parts.append("【上文】\n" + "\n".join(ctx[-3:]))
    parts.append("【台词】\n" + text)
    return [{"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": "\n\n".join(parts)}]


def friendly_error(e: Exception) -> str:
    if isinstance(e, httpx.HTTPStatusError):
        code = e.response.status_code
        hints = {401: "API Key 无效", 402: "余额不足", 403: "无权限", 404: "模型名不对",
                 422: "请求参数错误", 429: "请求过于频繁", 500: "服务端出错", 503: "服务繁忙"}
        return hints.get(code, f"HTTP {code}")
    if isinstance(e, httpx.TimeoutException):
        return "请求超时"
    if isinstance(e, httpx.ProxyError):
        return "代理服务器连接失败"
    if isinstance(e, httpx.ConnectError):
        return "无法连接 DeepSeek"
    if isinstance(e, (httpx.TransportError, httpx.StreamError)):
        return "网络连接中断"
    return str(e)[:160]


_CLIENTS: dict[tuple[str, bool], httpx.Client] = {}
_CLIENTS_LOCK = threading.Lock()


def _client(base: str, use_proxy: bool = True) -> httpx.Client:
    """复用长连接（25s 短空闲回收，避免静音间隙后复用到服务端/代理已断开的死连接）。"""
    cache_key = (base, bool(use_proxy))
    with _CLIENTS_LOCK:
        c = _CLIENTS.get(cache_key)
        if c is None or c.is_closed:
            c = make_client(
                base,
                timeout=30.0,
                use_proxy=use_proxy,
                limits=httpx.Limits(max_connections=8, max_keepalive_connections=6, keepalive_expiry=25),
            )
            _CLIENTS[cache_key] = c
        return c


def _retire_client(c: httpx.Client) -> None:
    """延迟关闭已从缓存摘除的连接池：给同池其他线程正在进行的流式翻译留足收尾时间，不误杀。"""
    t = threading.Timer(RETIRED_CLIENT_CLOSE_S, lambda: _safe_close(c))
    t.daemon = True
    t.start()


def _safe_close(c: httpx.Client) -> None:
    try:
        c.close()
    except Exception:  # noqa: BLE001
        pass


def reset_client(base: str, use_proxy: bool | None = None, failed: httpx.Client | None = None) -> None:
    """发生传输异常时摘除失效的连接池，确保下次重试建立全新连接。

    传入 failed 时仅在缓存中仍是同一实例时才摘除（其他线程已换新连接则不再重复杀）；被摘除的实例延迟关闭。
    """
    retired: list[httpx.Client] = []
    with _CLIENTS_LOCK:
        for k in list(_CLIENTS.keys()):
            if k[0] != base or (use_proxy is not None and k[1] != bool(use_proxy)):
                continue
            cur = _CLIENTS[k]
            if failed is not None and cur is not failed:
                continue
            _CLIENTS.pop(k, None)
            if not cur.is_closed:
                retired.append(cur)
    for c in retired:
        _retire_client(c)


class Translator:
    def __init__(self, config):
        self.config = config
        self.last_provider = "deepseek"
        self.last_error = ""
        self.last_usage: dict = {}
        self.last_status = 0
        self.last_retry_after: str | None = None
        self.last_transport_error = False   # 上一次失败是否属于传输层/代理/超时类（可通过切换代理直连规避）

    @property
    def base_url(self) -> str:
        return str(self.config.get("translate.base_url", "") or DEFAULT_BASE_URL).rstrip("/")

    @property
    def model(self) -> str:
        raw = str(self.config.get("translate.model", "deepseek-chat") or "deepseek-chat").strip()
        if raw in ("deepseek-flash", "deepseek-v4-pro") and "api.deepseek.com" in self.base_url.lower():
            return "deepseek-chat"
        return raw or "deepseek-chat"

    def translate(self, text: str, context: list[str], on_delta: OnDelta = None, use_proxy: bool = True, **_ignored) -> str:
        text = (text or "").strip()
        if not text:
            return ""
        # 纯标点符号直接原样返回，不必请求大模型避免空响应报错
        if not any(ch.isalnum() for ch in text):
            return text
        self.last_status = 0
        self.last_retry_after = None
        self.last_transport_error = False
        key = str(self.config.get("translate.api_key", "") or "").strip()
        if not key:
            raise RuntimeError("未设置 DeepSeek API Key")
        base = self.base_url
        payload = {
            "model": self.model,
            "messages": build_messages(text, context),
            "temperature": 0.3,
            "max_tokens": 320,
            "stream": True,
        }
        if "api.deepseek.com" in base.lower():
            payload["stream_options"] = {"include_usage": True}
        headers = {"Authorization": f"Bearer {key}"}
        parts: list[str] = []
        client: httpx.Client | None = None
        try:
            client = _client(base, use_proxy=use_proxy)
            with client.stream("POST", base + "/chat/completions", json=payload, headers=headers,
                               timeout=_timeout(on_delta, 30)) as r:
                if r.status_code >= 400:
                    r.read()
                    r.raise_for_status()
                for line in r.iter_lines():
                    _checkpoint(on_delta)
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        obj = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    if obj.get("usage"):
                        self.last_usage = obj["usage"]
                    choices = obj.get("choices") or []
                    delta_obj = (choices[0].get("delta") or {}) if choices else {}
                    piece = str(delta_obj.get("content") or "")
                    if not piece and choices and isinstance(choices[0].get("message"), dict):
                        piece = str(choices[0]["message"].get("content") or "")
                    if piece:
                        parts.append(piece)
                        if on_delta:
                            on_delta(piece)
        except TranslationCancelled:
            raise
        except TranslationDeadlineExceeded:
            # 总时限到期多半是代理/网络卡死：标记为传输类错误并摘除当前连接池，让上游重试时切换代理/直连
            self.last_transport_error = True
            reset_client(base, use_proxy=use_proxy, failed=client)
            raise
        except Exception as e:  # noqa: BLE001
            if isinstance(e, httpx.HTTPStatusError):
                self.last_status = int(e.response.status_code)
                self.last_retry_after = e.response.headers.get("retry-after")
            elif isinstance(e, (httpx.TransportError, httpx.StreamError)):
                self.last_transport_error = True
                reset_proxy_cache()
                reset_client(base, use_proxy=use_proxy, failed=client)
            self.last_error = friendly_error(e)
            raise RuntimeError(self.last_error) from e
        out = "".join(parts).strip()
        if not out:
            # 极短感叹/语气词若模型未返回内容：不抛致命错误，也不把日语原文当译文，返回空串由上游保留占位
            if len(text) <= 3:
                return ""
            raise RuntimeError("DeepSeek 未返回译文")
        self.last_error = ""
        return out
