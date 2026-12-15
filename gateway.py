"""通过当前 Magpie 配置测试本机 Claude Messages 接口。"""

import base64
import http.client
import json
from pathlib import Path
import socket
from threading import Event, Thread
import time
from urllib.parse import urlencode


_HOST = "127.0.0.1"
_PORT = 3425
_BASE_URL = f"http://{_HOST}:{_PORT}"
_TIMEOUT = 600
_MAX_WIRE_BYTES = 64 * 1024 * 1024
_MAX_EVENT_BYTES = 2 * 1024 * 1024
_MAX_TEXT_CHARS = 2 * 1024 * 1024
_MAX_IMAGES = 6
_MAX_IMAGE_BYTES = 5 * 1024 * 1024
_MAX_REQUEST_BYTES = 24 * 1024 * 1024
_MODELS_TIMEOUT = 8
_MODELS_MAX_PAGES = 10
_MODELS_PAGE_BYTES = 1024 * 1024
_EFFORTS = {"default", "low", "medium", "high", "xhigh", "max"}
_TOKEN_STOPS = {"max_tokens", "model_context_window_exceeded"}


class _ConfigurationError(RuntimeError):
    """配置错误仅携带预先定义的中文诊断。"""


def _profile():
    path = Path.home() / ".claude-mom" / "upstreams.json"
    try:
        config = json.loads(path.read_text(encoding="utf-8-sig"))
        active_id = config["activeId"]
        if type(active_id) not in (str, int) or active_id == "":
            raise ValueError
        active = next(
            (
                item
                for item in config["profiles"]
                if item.get("id") == active_id
                and item.get("name") == "Magpie"
                and item.get("baseUrl") == _BASE_URL
            ),
            None,
        )
        if active is None:
            raise _ConfigurationError("请在 Claude Mom 中启用本机 Magpie 配置（127.0.0.1:3425）。")
        key = active["apiKey"]
        aliases = active.get("modelNames", {})
        if not isinstance(key, str) or not key or not key.isascii() or not key.isprintable():
            raise ValueError
        return (aliases if isinstance(aliases, dict) else {}), key
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        raise _ConfigurationError("无法读取本机 Magpie 模型配置，请检查 Claude Mom 中的连接设置。") from None


class _RequestError(Exception):
    """只用于抛出可安全显示的固定诊断。"""


class _ResponseLimit(_RequestError):
    pass


class _DiscoveryError(_RequestError):
    pass


def _headers(key):
    return {
        "x-api-key": key,
        "anthropic-version": "2023-06-01",
        "User-Agent": "claude-cli/2.1 (desktop, cli)",
    }


def _safe_model_string(value, key):
    return (
        isinstance(value, str)
        and bool(value.strip())
        and len(value) <= 512
        and value.isprintable()
        and key not in value
    )


def _model_row(item, key):
    invalid = _DiscoveryError("Magpie 返回的模型列表格式无效。")
    if not isinstance(item, dict):
        raise invalid
    alias = item.get("id")
    if not _safe_model_string(alias, key) or not alias.removesuffix("[1m]").strip():
        raise invalid
    name = item.get("display_name", alias)
    if not _safe_model_string(name, key):
        raise invalid
    modalities = item.get("modalities")
    levels = item.get("supported_reasoning_levels")
    if modalities is None:
        modalities = {}
    if levels is None:
        levels = []
    if not isinstance(modalities, dict) or not isinstance(levels, list):
        raise invalid
    inputs = modalities.get("input", [])
    if not isinstance(inputs, list) or not all(isinstance(value, str) for value in inputs):
        raise invalid
    efforts = []
    for level in levels:
        if not isinstance(level, dict) or not isinstance(level.get("effort"), str):
            raise invalid
        effort = level["effort"]
        if effort in _EFFORTS and effort != "default" and effort not in efforts:
            efforts.append(effort)
    return dict(id=alias, name=name, vision="image" in inputs, efforts=efforts)


def _model_page(key, path, cancel, deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0 or cancel.is_set():
        raise _DiscoveryError("未能及时读取 Magpie 的实时模型列表。")
    conn = http.client.HTTPConnection(_HOST, _PORT, timeout=min(remaining, 3))
    finished = Event()
    timed_out = Event()
    watcher = None
    try:
        conn.connect()
        if cancel.is_set():
            raise _DiscoveryError("已取消刷新 Magpie 模型列表。")
        watcher = Thread(target=_watch_socket, args=(conn.sock, finished, cancel, timed_out, deadline), daemon=True)
        watcher.start()
        conn.request("GET", path, headers=_headers(key))
        with conn.getresponse() as response:
            if response.status != 200:
                raise _DiscoveryError(f"读取 Magpie 模型列表失败。{_http_error(response.status)}")
            raw = response.read(_MODELS_PAGE_BYTES + 1)
        if timed_out.is_set() or time.monotonic() >= deadline:
            raise _DiscoveryError("未能及时读取 Magpie 的实时模型列表。")
        if len(raw) > _MODELS_PAGE_BYTES:
            raise _DiscoveryError("Magpie 模型列表单页超过本地接收上限。")
        page = json.loads(raw)
    except (ValueError, RecursionError):
        raise _DiscoveryError("Magpie 返回的模型列表格式无效。") from None
    except (OSError, http.client.HTTPException):
        raise _DiscoveryError("无法读取 Magpie 的实时模型列表，请检查本机网关。") from None
    finally:
        finished.set()
        conn.close()
        if watcher is not None:
            watcher.join()
    if not isinstance(page, dict) or not isinstance(page.get("data"), list):
        raise _DiscoveryError("Magpie 返回的模型列表格式无效。")
    return page


def _live_models(key, cancel, deadline):
    rows = {}
    seen_cursors = set()
    path = "/v1/models"
    deadline = min(deadline, time.monotonic() + _MODELS_TIMEOUT)
    for _ in range(_MODELS_MAX_PAGES):
        page = _model_page(key, path, cancel, deadline)
        for item in page["data"]:
            row = _model_row(item, key)
            if row["id"] in rows:
                raise _DiscoveryError("Magpie 模型列表返回了重复的模型标识。")
            rows[row["id"]] = row
        has_more = page.get("has_more", False)
        if has_more is False:
            return list(rows.values())
        cursor = page.get("last_id")
        if has_more is not True or not _safe_model_string(cursor, key) or cursor in seen_cursors:
            raise _DiscoveryError("Magpie 返回的模型分页信息无效。")
        seen_cursors.add(cursor)
        path = "/v1/models?" + urlencode({"after_id": cursor})
    raise _DiscoveryError("Magpie 模型列表超过本地分页上限。")


def discover() -> dict:
    """获取实时模型。连接失败时，返回仅供显示的本机配置。"""
    try:
        aliases, key = _profile()
    except _ConfigurationError as error:
        return dict(source="fallback", models=[], issue=str(error))
    try:
        rows = _live_models(key, Event(), time.monotonic() + _MODELS_TIMEOUT)
    except _DiscoveryError as error:
        fallback = [
            dict(id=alias, name=name, vision=False, efforts=[])
            for alias, name in aliases.items()
            if _safe_model_string(alias, key)
            and alias.removesuffix("[1m]").strip()
            and _safe_model_string(name, key)
        ]
        return dict(source="fallback", models=fallback, issue=str(error))
    return dict(source="live", models=rows, issue="")


def models() -> list[dict]:
    return discover()["models"]


def _object(value):
    if not isinstance(value, dict):
        raise _RequestError("Magpie 返回了无法解析的作答。")
    return value


def _json_object(raw):
    try:
        return _object(json.loads(raw))
    except (ValueError, RecursionError):
        raise _RequestError("Magpie 返回了无法解析的作答。") from None


def _events(response):
    wire_bytes = 0
    event_bytes = 0
    data = []
    while raw := response.readline(_MAX_EVENT_BYTES + 1):
        wire_bytes += len(raw)
        if wire_bytes > _MAX_WIRE_BYTES or len(raw) > _MAX_EVENT_BYTES:
            raise _ResponseLimit("作答达到本地接收上限。")
        line = raw.rstrip(b"\r\n")
        if not line:
            if data:
                yield _json_object(b"\n".join(data))
                data.clear()
                event_bytes = 0
        elif line.startswith(b"data:"):
            part = line[5:].removeprefix(b" ")
            event_bytes += len(part) + 1
            if event_bytes > _MAX_EVENT_BYTES:
                raise _ResponseLimit("作答达到本地接收上限。")
            data.append(part)
    if data:
        yield _json_object(b"\n".join(data))


def _read_usage(result, value):
    usage = _object(value)
    output_details = usage.get("output_tokens_details")
    for name in ("input_tokens", "output_tokens", "reasoning_tokens"):
        number = usage.get(name)
        if name == "reasoning_tokens" and isinstance(output_details, dict):
            number = usage.get(name, output_details.get(name))
        if type(number) is int and number >= 0:
            result[name] = number


def _read_metadata(result, value):
    if isinstance(value.get("model"), str):
        result["returned"] = _valid_unicode(value["model"])
    if isinstance(value.get("stop_reason"), str):
        result["stop"] = _valid_unicode(value["stop_reason"])
    if "usage" in value:
        _read_usage(result, value["usage"])


def _valid_unicode(value):
    return value.encode("utf-8", errors="replace").decode("utf-8")


def _service_notice(event, fallback):
    # 只记录已知的错误类别，原始响应可能包含认证信息。
    raw = str(event.get('error',''))[:4500].casefold()
    if any(t in raw for t in ('已暂停','暂停使用','暂停服务','is paused','temporarily disabled','suspended')):
        return '渠道已暂停该模型。刷新列表后它仍可能显示，请换模型或等渠道恢复。'
    if any(t in raw for t in ('no available channel','model_not_found','无可用渠道','model not found')):
        return '渠道暂时无法提供该模型，请检查服务状态。'
    if any(t in raw for t in ('insufficient_quota','rate_limit','额度不足','余额不足')):
        return '上游限流或额度不足，请检查渠道用量。'
    return fallback


def _read_stream(response, result, append):
    text_blocks = set()
    for event in _events(response):
        kind = event.get("type")
        index = event.get("index")
        if kind == "message_start":
            _read_metadata(result, _object(event.get("message")))
        elif kind == "content_block_start":
            block = _object(event.get("content_block"))
            if type(index) is int and block.get("type") == "text":
                text_blocks.add(index)
                append(block.get("text", ""))
        elif kind == "content_block_delta" and type(index) is int and index in text_blocks:
            delta = _object(event.get("delta"))
            if delta.get("type") == "text_delta":
                append(delta.get("text"))
        elif kind == "content_block_stop" and type(index) is int:
            text_blocks.discard(index)
        elif kind == "message_delta":
            _read_metadata(result, _object(event.get("delta")))
            if "usage" in event:
                _read_usage(result, event["usage"])
        elif kind == "message_stop":
            return
        elif kind == "error":
            raise _RequestError(_service_notice(event, "Magpie 在生成途中返回错误，请检查本机调用记录。"))
    if result["stop"] not in _TOKEN_STOPS:
        raise _RequestError("Magpie 的作答连接提前结束。")


def _read_message(response, result, append):
    raw = response.read(_MAX_EVENT_BYTES + 1)
    if len(raw) > _MAX_EVENT_BYTES:
        raise _ResponseLimit("作答达到本地接收上限。")
    message = _json_object(raw)
    if message.get("type") == "error":
        raise _RequestError(_service_notice(message, "Magpie 返回了调用错误，请检查本机调用记录。"))
    _read_metadata(result, message)
    blocks = message.get("content")
    if not isinstance(blocks, list):
        raise _RequestError("Magpie 返回了无法解析的作答。")
    for value in blocks:
        block = _object(value)
        if block.get("type") == "text":
            append(block.get("text"))


def _watch_socket(connection_socket, finished, cancel, timed_out, deadline):
    while not finished.wait(0.1):
        if cancel.is_set() or time.monotonic() >= deadline:
            if not cancel.is_set():
                timed_out.set()
            try:
                connection_socket.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            return


def _http_error(status):
    if status in (401, 403):
        return f"Magpie 鉴权失败（HTTP {status}），请检查本机连接授权。"
    if status == 429:
        return "Magpie 限流或额度不足（HTTP 429），请检查渠道状态。"
    return f"Magpie 返回 HTTP {status}，请检查本机调用记录。"


def _message_content(prompt, images):
    if not isinstance(prompt, str):
        raise _RequestError("提示词格式无效。")
    if len(prompt) > _MAX_REQUEST_BYTES:
        raise _RequestError("请求超过本地发送上限。")
    if images is None:
        return prompt
    if not isinstance(images, list) or len(images) > _MAX_IMAGES:
        raise _RequestError("最多可发送 6 张 PNG 或 JPEG 图像。")
    if not images:
        return prompt
    media_types = []
    encoded_size = len(prompt.encode("utf-8"))
    for image in images:
        if not isinstance(image, bytes) or len(image) > _MAX_IMAGE_BYTES:
            raise _RequestError("每张图像须为 PNG 或 JPEG，且不超过 5 MiB。")
        if image.startswith(b"\x89PNG\r\n\x1a\n"):
            media_types.append("image/png")
        elif image.startswith(b"\xff\xd8\xff"):
            media_types.append("image/jpeg")
        else:
            raise _RequestError("图像格式无效，当前支持 PNG 和 JPEG。")
        encoded_size += 4 * ((len(image) + 2) // 3)
        if encoded_size > _MAX_REQUEST_BYTES:
            raise _RequestError("请求超过本地发送上限。")
    content = [{"type": "text", "text": prompt}]
    for image, media_type in zip(images, media_types):
        content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": media_type,
                "data": base64.b64encode(image).decode("ascii"),
            },
        })
    return content


def run(alias: str, prompt: str, effort: str, limit: int, cancel: Event, progress, *, images=None) -> dict:
    """运行一次调用。仅向进度回调传递累计文本字符数。"""
    start = time.monotonic()
    deadline = start + _TIMEOUT
    result = dict(
        text="", status="error", error="", seconds=0.0, http=None, returned="", stop="",
        input_tokens=None, output_tokens=None, reasoning_tokens=None,
    )
    chunks = []
    count = 0
    last_update = start
    finished = Event()
    timed_out = Event()
    conn = None
    watcher = None
    key = ""

    def append(value):
        nonlocal count, last_update
        if not isinstance(value, str):
            raise _RequestError("Magpie 返回了无法解析的作答。")
        if not value:
            return
        remaining = _MAX_TEXT_CHARS - count
        chunks.append(_valid_unicode(value[:remaining]))
        count += min(len(value), remaining)
        now = time.monotonic()
        if now - last_update >= 0.2 and not cancel.is_set():
            progress(count)
            last_update = now
        if len(value) > remaining:
            raise _ResponseLimit("作答达到本地文本上限。")

    try:
        if cancel.is_set():
            return result
        _, key = _profile()
        if not _safe_model_string(alias, key):
            raise _RequestError("所选模型的标识无效，请刷新模型列表。")
        if effort not in _EFFORTS or type(limit) is not int or limit <= 0:
            raise _RequestError("推理档位或最大输出令牌数无效。")
        content = _message_content(prompt, images)
        payload = dict(
            model=alias.removesuffix("[1m]"), messages=[dict(role="user", content=content)],
            max_tokens=limit, stream=True,
        )
        if effort != "default":
            payload.update(thinking={"type": "adaptive"}, output_config={"effort": effort})
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if len(body) > _MAX_REQUEST_BYTES:
            raise _RequestError("请求超过本地发送上限。")
        live_models = _live_models(key, cancel, deadline)
        selected = next((row for row in live_models if row["id"] == alias), None)
        if selected is None:
            raise _RequestError("所选模型已不在 Magpie 的实时模型列表中，请刷新后重试。")
        if images and not selected["vision"]:
            raise _RequestError("所选模型未声明支持图像输入，请选择支持图像的模型。")
        if cancel.is_set():
            return result
        conn = http.client.HTTPConnection(_HOST, _PORT, timeout=5)
        conn.connect()
        if cancel.is_set():
            return result
        connected_socket = conn.sock
        connected_socket.settimeout(_TIMEOUT)
        watcher = Thread(
            target=_watch_socket,
            args=(connected_socket, finished, cancel, timed_out, deadline),
            daemon=True,
        )
        watcher.start()
        conn.request(
            "POST", "/v1/messages?beta=true", body=body,
            headers=_headers(key) | {
                "content-type": "application/json",
                "anthropic-beta": "context-1m-2025-08-07",
            },
        )
        with conn.getresponse() as response:
            result["http"] = response.status
            if response.status != 200:
                message = _http_error(response.status)
                if response.status in (400, 404, 503):
                    # 只识别受控的状态提示，不将错误原文写入记录。
                    raw = response.read(8192)
                    try:
                        parsed = json.loads(raw)
                    except (ValueError, RecursionError):
                        parsed = raw.decode("utf-8", errors="replace")
                    message = _service_notice({"error": parsed}, message)
                raise _RequestError(message)
            content_type = response.getheader("Content-Type", "")
            if content_type.partition(";")[0].strip().lower() == "text/event-stream":
                _read_stream(response, result, append)
            else:
                _read_message(response, result, append)
        result["status"] = "truncated" if result["stop"] in _TOKEN_STOPS else "ok"
    except _ResponseLimit as error:
        result.update(status="truncated", error=str(error), stop="local_limit")
    except (_RequestError, _ConfigurationError) as error:
        result["error"] = str(error)
    except (OSError, http.client.HTTPException, ValueError):
        result["error"] = "连接本机 Magpie 失败或作答连接中断，请检查网关是否已启动。"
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
            result.update(status="error", error="本次作答超过 10 分钟。", stop="timeout")
        result["text"] = "".join(chunks)
        if key and any(key in result[field] for field in ("text", "returned", "stop")):
            result.update(text="", returned="", stop="", status="error", error="作答包含敏感内容，已丢弃。")
    return result
