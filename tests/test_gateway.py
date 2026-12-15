import base64
import io
import json
from pathlib import Path
import tempfile
from threading import Event
import unittest
from unittest.mock import Mock, call, patch

import gateway


_ALIAS = "claude-example[1m]"
_DISPLAY = "Example 渠道 Claude"
_TEST_KEY = "demo-token-for-offline-tests"
_STALE_ALIAS = "claude-stale[1m]"
_NEW_ALIAS = "claude-new[1m]"
_PNG = b"\x89PNG\r\n\x1a\nmock-frame"
_JPEG = b"\xff\xd8\xffmock-frame\xff\xd9"


class _Response(io.BytesIO):
    def __init__(self, body=b"", status=200, content_type="text/event-stream"):
        super().__init__(body)
        self.status = status
        self.content_type = content_type

    def getheader(self, name, default=""):
        return self.content_type if name.lower() == "content-type" else default


def _stream(*events):
    lines = []
    for event in events:
        lines.append(f'event: {event["type"]}\r\ndata: {json.dumps(event)}\r\n\r\n')
    return "".join(lines).encode()


def _model(alias=_ALIAS, *, vision=True):
    return dict(
        id=alias,
        display_name=_DISPLAY,
        modalities={"input": ["text", "image", "pdf"] if vision else ["text", "pdf"]},
        supported_reasoning_levels=[{"effort": "high"}, {"effort": "xhigh"}],
    )


def _models_response(*items, has_more=False, last_id=None):
    return _Response(json.dumps(dict(data=list(items), has_more=has_more, last_id=last_id)).encode(),
                     content_type="application/json")


class ProfileTests(unittest.TestCase):
    def test_only_exact_active_loopback_profile_is_accepted(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            config_path = home / ".claude-mom" / "upstreams.json"
            config_path.parent.mkdir()
            active = dict(id="1", name="Magpie", baseUrl="http://127.0.0.1:3425",
                          modelNames={_ALIAS: _DISPLAY}, apiKey=_TEST_KEY)
            config = dict(activeId="1", profiles=[dict(active, id="2"), active])
            with patch.object(gateway.Path, "home", return_value=home):
                config_path.write_text(json.dumps(config), encoding="utf-8-sig")
                self.assertEqual(gateway._profile(), ({_ALIAS: _DISPLAY}, _TEST_KEY))
                del active["modelNames"]
                config_path.write_text(json.dumps(config), encoding="utf-8-sig")
                self.assertEqual(gateway._profile(), ({}, _TEST_KEY))
                active["baseUrl"] += "/"
                config_path.write_text(json.dumps(config), encoding="utf-8-sig")
                with self.assertRaisesRegex(RuntimeError, "本机 Magpie"):
                    gateway._profile()
                config_path.write_text(_TEST_KEY, encoding="utf-8-sig")
                with self.assertRaises(RuntimeError) as failure:
                    gateway._profile()
                self.assertNotIn(_TEST_KEY, str(failure.exception))


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.conn = Mock()
        profile = patch.object(gateway, "_profile", return_value=({_STALE_ALIAS: "旧渠道"}, _TEST_KEY))
        connection = patch.object(gateway.http.client, "HTTPConnection", return_value=self.conn)
        profile.start()
        self.connection = connection.start()
        self.addCleanup(profile.stop)
        self.addCleanup(connection.stop)

    def test_live_models_replace_stale_aliases_and_include_metadata(self):
        self.conn.getresponse.return_value = _models_response(_model(_NEW_ALIAS))
        result = gateway.discover()
        self.assertEqual(result, dict(
            source="live", issue="",
            models=[dict(id=_NEW_ALIAS, name=_DISPLAY, vision=True, efforts=["high", "xhigh"])],
        ))
        self.conn.request.assert_called_once_with(
            "GET", "/v1/models",
            headers={"x-api-key": _TEST_KEY, "anthropic-version": "2023-06-01",
                     "User-Agent": "claude-cli/2.1 (desktop, cli)"},
        )
        self.connection.assert_called_once_with("127.0.0.1", 3425, timeout=3)
        self.conn.getresponse.return_value = _models_response(_model(_NEW_ALIAS))
        self.assertEqual(gateway.models(), result["models"])

    def test_live_empty_never_restores_stale_aliases(self):
        self.conn.getresponse.return_value = _models_response()
        self.assertEqual(gateway.discover(), dict(source="live", models=[], issue=""))

    def test_pagination_stays_on_loopback_and_encodes_cursor(self):
        cursor = "example[1m]/&"
        self.conn.getresponse.side_effect = [
            _models_response(_model(), has_more=True, last_id=cursor),
            _models_response(_model(_NEW_ALIAS, vision=False)),
        ]
        discovered = gateway.discover()
        self.assertEqual([row["id"] for row in discovered["models"]], [_ALIAS, _NEW_ALIAS])
        self.assertFalse(discovered["models"][1]["vision"])
        self.assertEqual(self.conn.request.call_args.args, ("GET", "/v1/models?after_id=example%5B1m%5D%2F%26"))
        self.assertEqual(self.connection.call_args_list, [call("127.0.0.1", 3425, timeout=3)] * 2)

    def test_failed_pages_and_offline_responses_only_return_stale_display_rows(self):
        cases = [
            [_Response(_TEST_KEY.encode(), status=401)],
            [ConnectionError(_TEST_KEY)],
            [_models_response(_model(), has_more=True, last_id=_ALIAS),
             _models_response({"id": _NEW_ALIAS, "display_name": _TEST_KEY})],
            [_models_response(_model(), has_more=True, last_id=_ALIAS),
             _models_response(_model(_NEW_ALIAS), has_more=True, last_id=_ALIAS)],
            [_Response(b'{"data": {}}')],
        ]
        for responses in cases:
            with self.subTest(case=cases.index(responses)):
                self.conn.getresponse.side_effect = responses
                result = gateway.discover()
                self.assertEqual(result["source"], "fallback")
                self.assertTrue(result["issue"])
                self.assertNotIn(_TEST_KEY, str(result))
                self.assertEqual(result["models"], [dict(id=_STALE_ALIAS, name="旧渠道", vision=False, efforts=[])])


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.conn = Mock()
        self.models_conn = Mock()
        self.cancel = Event()
        self.progress = Mock()
        profile = patch.object(gateway, "_profile", return_value=({_ALIAS: _DISPLAY}, _TEST_KEY))
        connection = patch.object(gateway.http.client, "HTTPConnection")
        profile.start()
        self.connection = connection.start()
        self.connection.side_effect = [self.models_conn, self.conn]
        self.addCleanup(profile.stop)
        self.addCleanup(connection.stop)

    def run_response(self, response, effort="default", *, alias=_ALIAS, live=None, images=None):
        self.connection.side_effect = [self.models_conn, self.conn]
        self.models_conn.getresponse.return_value = live if live is not None else _models_response(_model())
        self.conn.getresponse.return_value = response
        return gateway.run(alias, "你好", effort, 1234, self.cancel, self.progress, images=images)

    def test_stream_reports_text_and_usage(self):
        body = _stream(
            {"type": "message_start", "message": {"model": "resolved", "usage": {"input_tokens": 7}}},
            {"type": "content_block_start", "index": 0,
             "content_block": {"type": "thinking", "thinking": "hidden"}},
            {"type": "content_block_delta", "index": 0,
             "delta": {"type": "text_delta", "text": "ignored"}},
            {"type": "content_block_start", "index": 1,
             "content_block": {"type": "text", "text": "你"}},
            {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": "好"}},
            {"type": "content_block_stop", "index": 1},
            {"type": "content_block_start", "index": 2,
             "content_block": {"type": "tool_use", "input": {"secret": "ignored"}}},
            {"type": "message_delta", "delta": {"stop_reason": "end_turn"},
             "usage": {"output_tokens": 10, "output_tokens_details": {"reasoning_tokens": 4}}},
            {"type": "message_stop"},
        )
        result = self.run_response(_Response(body), "xhigh")
        expected = dict(text="你好", status="ok", error="", returned="resolved",
                        stop="end_turn", http=200, input_tokens=7, output_tokens=10, reasoning_tokens=4)
        self.assertEqual({key: result[key] for key in expected}, expected)
        request = self.conn.request.call_args
        self.assertEqual(request.args, ("POST", "/v1/messages?beta=true"))
        self.assertEqual(
            json.loads(request.kwargs["body"]),
            dict(model="claude-example", messages=[{"role": "user", "content": "你好"}],
                 max_tokens=1234, stream=True, thinking={"type": "adaptive"}, output_config={"effort": "xhigh"}),
        )
        self.assertEqual(request.kwargs["headers"]["User-Agent"], "claude-cli/2.1 (desktop, cli)")
        self.assertEqual(request.kwargs["headers"]["x-api-key"], _TEST_KEY)
        self.assertEqual(self.connection.call_args_list, [
            call("127.0.0.1", 3425, timeout=3), call("127.0.0.1", 3425, timeout=5),
        ])

    def test_new_alias_can_send_without_local_entry(self):
        result = self.run_response(_Response(_stream({"type": "message_stop"})),
                                   alias=_NEW_ALIAS, live=_models_response(_model(_NEW_ALIAS)))
        self.assertEqual(result["status"], "ok")
        self.assertEqual(json.loads(self.conn.request.call_args.kwargs["body"])["model"], "claude-new")

    def test_no_post_when_live_alias_is_missing_or_discovery_failed(self):
        responses = [_models_response(), _models_response(_model(_NEW_ALIAS)),
                     _Response(_TEST_KEY.encode(), status=403), _models_response(_model(_ALIAS + "2"))]
        for live in responses:
            with self.subTest(status=live.status):
                result = self.run_response(_Response(), live=live)
                self.assertEqual(result["status"], "error")
                self.assertNotIn(_TEST_KEY, str(result))
                self.conn.request.assert_not_called()

    def test_vision_png_and_jpeg_use_base64_blocks_with_text(self):
        result = self.run_response(_Response(_stream({"type": "message_stop"})), images=[_PNG, _JPEG])
        self.assertEqual(result["status"], "ok")
        content = json.loads(self.conn.request.call_args.kwargs["body"])["messages"][0]["content"]
        self.assertEqual(content, [
            dict(type="text", text="你好"),
            dict(type="image", source=dict(type="base64", media_type="image/png",
                 data=base64.b64encode(_PNG).decode("ascii"))),
            dict(type="image", source=dict(type="base64", media_type="image/jpeg",
                 data=base64.b64encode(_JPEG).decode("ascii"))),
        ])

    def test_vision_validates_count_type_size_and_model_capability(self):
        for images in [[_PNG] * 7, [b"not an image"], [_PNG + b"x" * gateway._MAX_IMAGE_BYTES]]:
            result = self.run_response(_Response(), images=images)
            self.assertEqual(result["status"], "error")
            self.models_conn.request.assert_not_called()
        with patch.object(gateway, "_MAX_REQUEST_BYTES", 15):
            result = self.run_response(_Response(), images=[_PNG])
        self.assertIn("本地发送上限", result["error"])
        self.models_conn.request.assert_not_called()
        result = self.run_response(_Response(), images=[_JPEG], live=_models_response(_model(vision=False)))
        self.assertIn("未声明支持图像", result["error"])
        self.conn.request.assert_not_called()

    def test_nonstream_truncation_and_default_effort(self):
        message = dict(content=[dict(type="text", text="partial"), dict(type="thinking", thinking="hidden")],
                       stop_reason="max_tokens")
        result = self.run_response(_Response(json.dumps(message).encode(), content_type="application/json"))
        self.assertEqual((result["status"], result["stop"], result["text"]), ("truncated", "max_tokens", "partial"))
        payload = json.loads(self.conn.request.call_args.kwargs["body"])
        self.assertNotIn("thinking", payload)
        self.assertNotIn("output_config", payload)

    def test_sse_multiline_events(self):
        body = (
            b': keepalive\r\nevent: content_block_start\r\n'
            b'data: {"type": "content_block_start", "index": 0,\r\n'
            b'data: "content_block": {"type": "text", "text": "ok"}}\r\n\r\n'
            b'data: {"type": "message_stop"}\r\n\r\n'
        )
        result = self.run_response(_Response(body))
        self.assertEqual((result["status"], result["text"]), ("ok", "ok"))

    def test_incomplete_response_and_stream_errors(self):
        initial = {"type": "content_block_start", "index": 0,
                   "content_block": {"type": "text", "text": "partial"}}
        for events in [(initial,), (initial, {"type": "error", "error": {"message": _TEST_KEY}})]:
            with self.subTest(events=len(events)):
                result = self.run_response(_Response(_stream(*events)))
                self.assertEqual((result["status"], result["text"]), ("error", "partial"))
                self.assertNotIn(_TEST_KEY, str(result))

    def test_paused_upstream_redacted(self):
        error = dict(type="error", error={"message": "模型已暂停使用 " + _TEST_KEY})
        for response in (_Response(json.dumps(error).encode(), status=400), _Response(_stream(error))):
            result = self.run_response(response)
            self.assertEqual(result["status"],"error")
            self.assertIn("暂停",result["error"])
            self.assertNotIn(_TEST_KEY,str(result))

    def test_auth_body_is_not_exposed(self):
        result = self.run_response(_Response(_TEST_KEY.encode(), status=401))
        self.assertEqual((result["status"], result["http"], result["text"]), ("error", 401, ""))
        self.assertIn("鉴权失败", result["error"])
        self.assertNotIn(_TEST_KEY, str(result))

    def test_secret_in_split_text_is_discarded(self):
        body = _stream(
            {"type": "content_block_start", "index": 0,
             "content_block": {"type": "text", "text": _TEST_KEY[:9]}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": _TEST_KEY[9:]}},
            {"type": "message_stop"},
        )
        result = self.run_response(_Response(body))
        self.assertEqual((result["status"], result["text"]), ("error", ""))
        self.assertNotIn(_TEST_KEY, str(result))

    def test_text_size_limit(self):
        body = _stream({"type": "content_block_start", "index": 0,
                        "content_block": {"type": "text", "text": "abcdef"}})
        with patch.object(gateway, "_MAX_TEXT_CHARS", 3):
            result = self.run_response(_Response(body))
        self.assertEqual((result["status"], result["stop"], result["text"]), ("truncated", "local_limit", "abc"))

    def test_pre_cancelled_does_not_connect(self):
        self.cancel.set()
        result = self.run_response(_Response())
        self.assertEqual(result["status"], "cancelled")
        self.connection.assert_not_called()

    def test_cancellation_interrupts_blocked_response(self):
        released = Event()
        self.conn.sock.shutdown.side_effect = lambda _: released.set()

        def wait_for_response():
            self.cancel.set()
            if not released.wait(2):
                raise AssertionError("watchdog did not interrupt the socket")
            raise ConnectionResetError

        self.conn.getresponse.side_effect = wait_for_response
        result = self.run_response(_Response())
        self.assertEqual((result["status"], result["error"]), ("cancelled", ""))
        self.conn.sock.shutdown.assert_called_once()
        self.conn.close.assert_called_once()

    def test_deadline_interrupts_blocked_response(self):
        released = Event()
        self.conn.sock.shutdown.side_effect = lambda _: released.set()

        def wait_for_response():
            if not released.wait(2):
                raise AssertionError("watchdog did not interrupt the socket")
            raise ConnectionResetError

        self.conn.getresponse.side_effect = wait_for_response
        self.connection.side_effect = [self.conn]
        with patch.object(gateway, "_TIMEOUT", 0.05), patch.object(
            gateway, "_live_models", return_value=[dict(id=_ALIAS, name=_DISPLAY, vision=True, efforts=[])]
        ):
            result = gateway.run(_ALIAS, "你好", "default", 1234, self.cancel, self.progress)
        self.assertEqual((result["status"], result["stop"]), ("error", "timeout"))
        self.conn.sock.shutdown.assert_called_once()


if __name__ == "__main__":
    unittest.main()
