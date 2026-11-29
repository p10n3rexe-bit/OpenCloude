import asyncio
import ipaddress
import json
import re
import socket
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import httpx

# Unset endpoints require explicit administrator confirmation.
PROVIDERS = [
    ("relay", "Codex Relay", "", "chat", ""),
    ("openai", "OpenAI", "https://api.openai.com/v1", "chat", "models"),
    ("sense", "SenseTime", "https://token.sensenova.ai/v1", "chat", ""),
    ("modelscope", "ModelScope", "https://api-inference.modelscope.cn/v1", "chat", ""),
    ("qwen", "Alibaba Cloud", "https://dashscope-intl.aliyuncs.com/compatible-mode/v1", "chat", ""),
    ("groq", "Groq", "https://api.groq.com/openai/v1", "chat", "models"),
    ("gemini", "Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "chat", "models"),
    ("cohere", "Cohere", "https://api.cohere.com/v2", "cohere", "../v1/models?endpoint=chat&page_size=1000"),
    ("zai", "Z.ai", "https://api.z.ai/api/paas/v4", "chat", ""),
    ("deepseek", "DeepSeek", "https://api.deepseek.com", "chat", "models"),
    ("openrouter", "OpenRouter", "https://openrouter.ai/api/v1", "chat", "models/user"),
    ("xkiro", "Xkiro", "https://api.xkiro.com/v1", "chat", ""),
    ("mistral", "Mistral AI", "https://api.mistral.ai/v1", "chat", "models"),
]

class ProviderError(Exception):
    def __init__(self, code):
        self.code = code

def base_url(raw):
    url = urlsplit(raw)
    host = url.hostname or ""
    if (url.scheme != "https" or url.netloc.lower() != host.lower()
            or not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", host)
            or host.rsplit(".", 1)[-1].isdigit()
            or host.endswith((".local", ".internal", ".localhost", ".test", ".invalid"))
            or host == "api.anthropic.com"
            or not re.fullmatch(r"(?:/[a-zA-Z0-9_-]+)*/?", url.path)
            or url.query or url.fragment):
        raise ValueError("Требуется подтверждённый публичный HTTPS Base URL")
    return raw.rstrip("/")

def credentials(raw):
    if raw.startswith("{"):
        fields = json.loads(raw)
        return fields["key"], fields.get("headers", {})
    return raw, {}

@asynccontextmanager
async def request(p, path, key, body=None):
    base = base_url(p["base"])
    host = urlsplit(base).hostname
    try:
        records = await asyncio.wait_for(
            asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM), 5
        )
        ips = list(dict.fromkeys(r[4][0] for r in records))
        for ip in ips:
            addr = ipaddress.ip_address(ip)
            if not addr.is_global or addr.is_multicast or addr.is_reserved or getattr(addr, "ipv4_mapped", None):
                raise ProviderError("blocked_address")
        if not ips:
            raise ProviderError("dns")
        ips.sort(key=lambda value: ":" in value)
        # Connect directly to a validated address. Retain host and TLS SNI for certificate validation.
        url = httpx.URL(base + "/" + path).copy_with(host=ips[0])
        headers = {"Host": host, "Accept": "application/json, text/event-stream"}
        auth = p["auth"]
        key, extra = credentials(key)
        headers.update(extra)
        headers["Authorization" if auth == "bearer" else auth] = f"Bearer {key}" if auth == "bearer" else key
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=httpx.Timeout(40, connect=8)) as client:
            async with client.stream("POST" if body else "GET", url, json=body, headers=headers,
                                     extensions={"sni_hostname": host}) as res:
                if res.status_code != 200:
                    retry = res.headers.get("retry-after", "")
                    error = ProviderError(res.status_code)
                    error.retry = min(86400, int(retry)) if retry.isascii() and retry.isdecimal() and len(retry) < 7 else (3600 if res.status_code == 402 else 60)
                    raise error
                yield res
    except (httpx.HTTPError, OSError, TimeoutError) as exc:
        raise ProviderError("network") from exc

async def read_json(res, limit=2_000_000):
    body = bytearray()
    async for chunk in res.aiter_bytes():
        body.extend(chunk)
        if len(body) > limit:
            raise ProviderError("response_limit")
    try:
        return json.loads(body)
    except ValueError as exc:
        raise ProviderError("response_format") from exc

async def discover(p, key):
    if not p["list_path"]:
        raise ProviderError("manual_catalog")
    async with request(p, p["list_path"], key) as res:
        doc = await read_json(res)
    if not isinstance(doc, dict):
        raise ProviderError("response_format")
    rows = doc.get("models" if p["adapter"] == "cohere" else "data")
    if not isinstance(rows, list):
        raise ProviderError("response_format")
    result = {row.get("id") or row.get("name") for row in rows if isinstance(row, dict) and not row.get("is_deprecated")
              and isinstance(row.get("id") or row.get("name"), str)}
    if doc.get("next_page_token") or doc.get("has_more"):
        raise ProviderError("catalog_paginated")
    return result

def usage(obj):
    if not isinstance(obj, dict):
        return None
    values = obj.get("billed_units") or obj.get("tokens") or obj
    if not isinstance(values, dict):
        return None
    a = values.get("input_tokens", values.get("prompt_tokens"))
    b = values.get("output_tokens", values.get("completion_tokens"))
    if type(a) is int and type(b) is int and 0 <= a <= 100_000_000 and 0 <= b <= 100_000_000:
        return a, b
    return None

def completion_input(messages):
    return [{"role": m["role"], "content": [
        {"type": "input_image", "image_url": part["image_url"]["url"]} if part["type"] == "image_url"
        else {"type": "output_text" if m["role"] == "assistant" else "input_text", "text": part["text"]}
        for part in (m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}])
    ]} for m in messages]

async def generate(p, route, key, messages, effort):
    adapter, stream = p["adapter"], bool(route["stream"])
    payload = {"model": route["api_id"], "stream": stream}
    if adapter == "responses":
        payload.update(input=completion_input(messages), max_output_tokens=route["max_output"], store=False)
        if effort and route["reasoning"]:
            payload["reasoning"] = {"effort": effort}
        path = "responses"
    else:
        output_field = "max_completion_tokens" if p["id"] == "openai" else "max_tokens"
        payload.update(messages=messages)
        payload[output_field] = route["max_output"]
        if effort and route["reasoning"] and adapter == "chat":
            payload["reasoning_effort"] = effort
        if stream and adapter == "chat" and p["id"] in {"openai", "openrouter"}:
            payload["stream_options"] = {"include_usage": True}
        if p["id"] == "openrouter":
            payload["provider"] = {"allow_fallbacks": False}
        path = "chat" if adapter == "cohere" else "chat/completions"
    async with request(p, path, key, payload) as res:
        if not stream:
            obj = await read_json(res)
            if adapter == "cohere":
                value = "".join(part.get("text", "") for part in obj["message"]["content"] if part.get("type") == "text")
            elif adapter == "responses":
                if obj.get("status") not in {"completed", "incomplete"}:
                    raise ProviderError("upstream_error")
                value = "".join(part.get("text", "") for item in obj.get("output", []) if item.get("type") == "message"
                                for part in item.get("content", []) if part.get("type") == "output_text")
            else:
                value = obj["choices"][0]["message"]["content"]
            yield value, usage(obj.get("usage"))
            return
        if not res.headers.get("content-type", "").startswith("text/event-stream"):
            raise ProviderError("response_format")
        finished = False
        async for line in res.aiter_lines():
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                finished = True
                break
            if len(data) > 1_000_000:
                raise ProviderError("response_limit")
            obj = json.loads(data)
            kind = obj.get("type")
            if obj.get("error") or kind in {"error", "response.failed"}:
                raise ProviderError("upstream_error")
            if adapter == "cohere":
                delta = obj.get("delta") or {}
                value = delta.get("message", {}).get("content", {}).get("text") if kind == "content-delta" else None
                tokens = usage(delta.get("usage")) if kind == "message-end" else None
                finished = finished or kind == "message-end"
            elif adapter == "responses":
                value = obj.get("delta") if kind == "response.output_text.delta" else None
                tokens = usage(obj.get("response", {}).get("usage"))
                finished = finished or kind in {"response.completed", "response.incomplete"}
            else:
                choice = (obj.get("choices") or [{}])[0]
                value = (choice.get("delta") or {}).get("content")
                tokens = usage(obj.get("usage"))
                finished = finished or bool(choice.get("finish_reason"))
            if isinstance(value, str) or tokens:
                yield value if isinstance(value, str) else None, tokens
        if not finished:
            raise ProviderError("stream_interrupted")
