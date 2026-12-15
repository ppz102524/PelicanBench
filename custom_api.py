"""固定模型列表的 OpenAI Chat Completions 和 Anthropic Messages 适配。"""

import http.client
import ipaddress
import json
import os
import re
from threading import Event, Thread
import time
from urllib.parse import urlsplit

import gateway


_KEY_VAR = "PELICAN_API_KEY"
_LOOPBACK = {"localhost", "127.0.0.1", "::1"}
_TIMEOUT = 600
_MAX_RESPONSE_BYTES = 8 * 1024 * 1024
_HOST_PATTERN = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_PATH_PATTERN = re.compile(r"(?:[/a-zA-Z0-9._~!$&'()*+,;=:@-]|%[0-9a-fA-F]{2})*")
_BAD_URL = "自定义 API 地址无效，请填写不含凭据、查询参数或片段的基础地址。"
_BAD_MODEL = "自定义 API 模型配置无效，请检查模型标识、名称和图像开关。"
_BAD_RESPONSE = "无法解析自定义 API 的作答。"


def _endpoint(value):
    if (
        not isinstance(value, str) or len(value) > 2048 or not value.isascii()
        or any(char.isspace() or not char.isprintable() for char in value)
        or any(char in value for char in "?#\\")
    ):
        raise ValueError(_BAD_URL)
    try:
        address = urlsplit(value)
        host = address.hostname
        port = address.port
        if not host or address.username is not None or port == 0:
            raise ValueError
        if ":" in host:
            ipaddress.IPv6Address(host)
            if "%" in host:
                raise ValueError
            authority = f"[{host}]"
        else:
            labels = host.removesuffix(".").split(".")
            if len(host) > 253 or not all(_HOST_PATTERN.fullmatch(label) for label in labels):
                raise ValueError
            authority = host
        if port is not None:
            authority += f":{port}"
        if authority != address.netloc.lower() or not _PATH_PATTERN.fullmatch(address.path):
            raise ValueError
    except ValueError:
        raise ValueError(_BAD_URL) from None
    if address.scheme != "https" and (address.scheme != "http" or host not in _LOOPBACK):
        raise ValueError("自定义 API 须使用 HTTPS，本机回环地址可以使用 HTTP。")
    return address.scheme, host, port, address.path.rstrip("/")


def _model_string(value, key):
    return (
        isinstance(value, str) and 0 < len(value) <= 512 and bool(value.strip())
        and value.isprintable() and (not key or key not in value)
    )


def _configuration(settings, key):
    if not isinstance(settings, dict):
        raise ValueError("自定义 API 配置格式无效。")
    protocol = settings.get("protocol")
    if protocol not in ("openai", "anthropic"):
        raise ValueError("自定义 API 协议须为 openai 或 anthropic。")
    scheme, host, port, base_path = _endpoint(settings.get("base_url"))
    token_field = settings.get("token_field", "max_tokens")
    if token_field != "max_tokens" and (protocol != "openai" or token_field != "max_completion_tokens"):
        raise ValueError("自定义 API 的输出令牌字段无效。")
    entries = settings.get("models")
    if not isinstance(entries, list) or not entries:
        raise ValueError("请为自定义 API 至少配置一个模型。")
    models = {}
    for item in entries:
        if not isinstance(item, dict):
            raise ValueError(_BAD_MODEL)
        model_id = item.get("id")
        name = item.get("name")
        vision = item.get("vision")
        if not _model_string(model_id, key) or not _model_string(name, key) or type(vision) is not bool:
            raise ValueError(_BAD_MODEL)
        if model_id in models:
            raise ValueError("自定义 API 模型标识重复。")
        models[model_id] = dict(id=model_id, name=name, vision=vision, efforts=[])
    return protocol, scheme, host, port, base_path, token_field, models


def catalog(settings):
    """显示自定义配置中的模型列表。"""
    *_, models = _configuration(settings, os.environ.get(_KEY_VAR, ""))
    return dict(source="configured", models=list(models.values()), issue="")


def requires_key(settings):
    """判断配置的地址是否需要提供环境变量密钥。"""
    _, _, host, *_ = _configuration(settings, os.environ.get(_KEY_VAR, ""))
    return host not in _LOOPBACK


def _request(protocol, alias, prompt, effort, limit, token_field, images):
    if not isinstance(effort, str) or effort not in gateway._EFFORTS or type(limit) is not int or limit <= 0:
        raise gateway._RequestError("推理档位或最大输出令牌数无效。")
    content = gateway._message_content(prompt, images)
    if protocol == "openai" and isinstance(content, list):
        openai_content = [content[0]]
        for block in content[1:]:
            source = block["source"]
            openai_content.append(dict(type="image_url", image_url={
                "url": f"data:{source['media_type']};base64,{source['data']}"
            }))
        content = openai_content
    payload = dict(model=alias, messages=[dict(role="user", content=content)], stream=False)
    payload[token_field] = limit
    if effort != "default":
        if protocol == "openai":
            payload["reasoning_effort"] = effort
        else:
            payload.update(thinking={"type": "adaptive"}, output_config={"effort": effort})
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if len(body) > gateway._MAX_REQUEST_BYTES:
        raise gateway._RequestError("请求超过本地发送上限。")
    return body


def _response_object(value):
    if not isinstance(value, dict):
        raise gateway._RequestError(_BAD_RESPONSE)
    return value


def _decode(protocol, raw):
    try:
        message = _response_object(json.loads(raw))
    except (ValueError, RecursionError):
        raise gateway._RequestError(_BAD_RESPONSE) from None
    if message.get("error") is not None or message.get("type") == "error":
        raise gateway._RequestError("自定义 API 返回调用错误，请检查服务端日志。")
    usage = _response_object(message.get("usage") or {})
    if protocol == "openai":
        choices = message.get("choices")
        if not isinstance(choices, list) or not choices:
            raise gateway._RequestError(_BAD_RESPONSE)
        choice = _response_object(choices[0])
        answer = _response_object(choice.get("message"))
        text = answer.get("content")
        stop = choice.get("finish_reason")
        if text is None and stop in ("length", "content_filter", "tool_calls", "function_call"):
            text = ""
        usage = dict(input_tokens=usage.get("prompt_tokens"), output_tokens=usage.get("completion_tokens"),
                     reasoning_tokens=usage.get("reasoning_tokens"),
                     output_tokens_details=usage.get("completion_tokens_details"))
        if usage["reasoning_tokens"] is None:
            del usage["reasoning_tokens"]
    else:
        content = message.get("content")
        if not isinstance(content, list):
            raise gateway._RequestError(_BAD_RESPONSE)
        parts = []
        for item in content:
            block = _response_object(item)
            if block.get("type") == "text":
                part = block.get("text")
                if not isinstance(part, str):
                    raise gateway._RequestError(_BAD_RESPONSE)
                parts.append(part)
        text = "".join(parts)
        stop = message.get("stop_reason")
    if not isinstance(text, str) or (stop is not None and not isinstance(stop, str)):
        raise gateway._RequestError(_BAD_RESPONSE)
    returned = message.get("model") or ""
    if not isinstance(returned, str):
        raise gateway._RequestError(_BAD_RESPONSE)
    return gateway._valid_unicode(text), gateway._valid_unicode(returned), gateway._valid_unicode(stop or ""), usage


def _http_error(status):
    if status in (401, 403):
        return f"自定义 API 鉴权失败（HTTP {status}），请检查环境变量中的密钥。"
    if status == 429:
        return "自定义 API 限流或额度不足（HTTP 429）。"
    if 300 <= status < 400:
        return f"自定义 API 请求收到重定向（HTTP {status}），请填写最终基础地址。"
    return f"自定义 API 返回 HTTP {status}，请检查服务端日志。"


def run(settings, alias, prompt, effort, limit, cancel, progress, *, images=None):
    """发送一次非流式请求并返回通用作答结果。"""
    start = time.monotonic()
    deadline = start + _TIMEOUT
    result = dict(text="", status="error", error="", seconds=0.0, http=None, returned="", stop="",
                  input_tokens=None, output_tokens=None, reasoning_tokens=None)
    finished = Event()
    timed_out = Event()
    conn = watcher = None
    try:
        if cancel.is_set():
            return result
        key = os.environ.get(_KEY_VAR, "")
        try:
            protocol, scheme, host, port, base_path, token_field, models = _configuration(settings, key)
        except ValueError as error:
            raise gateway._RequestError(str(error)) from None
        if not key and host not in _LOOPBACK:
            raise gateway._RequestError(f"请设置环境变量 {_KEY_VAR} 后再调用自定义 API。")
        if key and (not key.isascii() or not key.isprintable() or any(char.isspace() for char in key)):
            raise gateway._RequestError(f"环境变量 {_KEY_VAR} 的密钥格式无效。")
        if not isinstance(alias, str) or alias not in models:
            raise gateway._RequestError("所选模型未列在自定义 API 配置中。")
        if images and not models[alias]["vision"]:
            raise gateway._RequestError("所选模型未声明支持图像输入。")
        body = _request(protocol, alias, prompt, effort, limit, token_field, images)
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if protocol == "openai":
            path = base_path + "/chat/completions"
            if key:
                headers["Authorization"] = f"Bearer {key}"
        else:
            path = base_path + "/messages"
            headers["anthropic-version"] = "2023-06-01"
            if key:
                headers["x-api-key"] = key
        remaining = deadline - time.monotonic()
        if cancel.is_set() or remaining <= 0:
            return result
        connection = http.client.HTTPSConnection if scheme == "https" else http.client.HTTPConnection
        conn = connection(host, port, timeout=min(5, remaining))
        conn.connect()
        if cancel.is_set() or time.monotonic() >= deadline:
            return result
        conn.sock.settimeout(_TIMEOUT)
        watcher = Thread(target=gateway._watch_socket,
                         args=(conn.sock, finished, cancel, timed_out, deadline), daemon=True)
        watcher.start()
        conn.request("POST", path, body=body, headers=headers)
        with conn.getresponse() as response:
            result["http"] = response.status
            if response.status != 200:
                raise gateway._RequestError(_http_error(response.status))
            raw = response.read(_MAX_RESPONSE_BYTES + 1)
            if len(raw) > _MAX_RESPONSE_BYTES:
                raise gateway._ResponseLimit("作答达到本地接收上限。")
            if response.length:
                raise gateway._RequestError("自定义 API 的作答连接提前结束。")
        text, returned, stop, usage = _decode(protocol, raw)
        if key and any(key in value for value in (text, returned, stop)):
            raise gateway._RequestError("作答包含敏感内容，已丢弃。")
        result.update(text=text[:gateway._MAX_TEXT_CHARS], returned=returned[:512], stop=stop[:128])
        gateway._read_usage(result, usage)
        if len(text) > gateway._MAX_TEXT_CHARS:
            raise gateway._ResponseLimit("作答达到本地文本上限。")
        result["status"] = "truncated" if stop in gateway._TOKEN_STOPS or stop == "length" else "ok"
    except gateway._ResponseLimit as error:
        result.update(status="truncated", error=str(error), stop="local_limit")
    except gateway._RequestError as error:
        result["error"] = str(error)
    except (OSError, http.client.HTTPException, ValueError, OverflowError):
        result["error"] = "自定义 API 连接失败或作答中断，请检查连接设置。"
    finally:
        finished.set()
        if conn is not None:
            conn.close()
        if watcher is not None:
            watcher.join()
        result["seconds"] = round(time.monotonic() - start, 3)
        if cancel.is_set():
            result.update(status="cancelled", error="", stop="cancelled")
        elif timed_out.is_set() or time.monotonic() >= deadline:
            result.update(status="error", error="自定义 API 作答超时。", stop="timeout")
    if result["text"] and not cancel.is_set():
        progress(len(result["text"]))
    return result
