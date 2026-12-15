import base64
import io
import json
import os
from threading import Event
import unittest
from unittest.mock import Mock, patch

import custom_api


_KEY = "custom-offline-credential"
_MODEL = dict(id="provider-model", name="配置模型", vision=True)
_PNG = b"\x89PNG\r\n\x1a\nmock-image"
_JPEG = b"\xff\xd8\xffmock-image\xff\xd9"


def _settings(protocol="openai", url="https://api.example.test/v1", **changes):
    return dict(protocol=protocol, base_url=url, models=[_MODEL]) | changes


class _Response(io.BytesIO):
    def __init__(self, value, status=200, length=0):
        super().__init__(json.dumps(value).encode("utf-8"))
        self.status = status
        self.length = length


class CustomAPITests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, PELICAN_API_KEY=_KEY)
        secure = patch.object(custom_api.http.client, "HTTPSConnection")
        unencrypted = patch.object(custom_api.http.client, "HTTPConnection")
        env.start()
        self.https = secure.start()
        self.http = unencrypted.start()
        for patcher in (env, secure, unencrypted):
            self.addCleanup(patcher.stop)
        self.conn = self.https.return_value
        self.cancel = Event()
        self.progress = Mock()

    def invoke(self, settings=None, effort="default", *, images=None):
        if settings is None:
            settings = _settings()
        return custom_api.run(settings, _MODEL["id"], "描述图像", effort, 100, self.cancel,
                              self.progress, images=images)

    def test_catalog_is_offline_and_copies_row(self):
        self.assertEqual(custom_api.catalog(_settings()), dict(
            source="configured", issue="", models=[dict(_MODEL, efforts=[])],
        ))
        self.assertTrue(custom_api.requires_key(_settings()))
        for host in ("127.0.0.1", "[::1]", "localhost"):
            self.assertFalse(custom_api.requires_key(_settings(url=f"http://{host}:8123/v1")))
        self.https.assert_not_called()
        self.http.assert_not_called()

    def test_invalid_settings_and_addresses_fail_without_network_or_value_echo(self):
        invalid = [None, [], _settings(protocol="other"), _settings(models=[]),
                   _settings(models=[_MODEL, _MODEL]), _settings(models=[dict(_MODEL, vision=1)]),
                   _settings(models=[dict(_MODEL, name=_KEY)]),
                   _settings(protocol="anthropic", token_field="max_completion_tokens")]
        invalid.extend(_settings(url=url) for url in (
            "http://api.example.test/v1", "http://127.0.0.2/v1", "http://127.1/v1",
            "https://api.example.test/v1?", "https://api.example.test/v1#",
            "https://api.example.test/v1\r\n", "https://api.example.test:99999/v1",
            "https://api.example.test\\evil.example.test/v1", f"https://user:{_KEY}@api.example.test/v1",
        ))
        for settings in invalid:
            with self.subTest(settings=settings):
                with self.assertRaises(ValueError) as error:
                    custom_api.catalog(settings)
                self.assertNotIn(_KEY, str(error.exception))
        self.https.assert_not_called()
        self.http.assert_not_called()

    def test_openai_image_payload_truncation_and_reasoning_usage(self):
        self.conn.getresponse.return_value = _Response(dict(
            model="resolved-openai", choices=[dict(message=dict(content="部分作答"), finish_reason="length")],
            usage=dict(prompt_tokens=9, completion_tokens=11, completion_tokens_details=dict(reasoning_tokens=5)),
        ))
        result = self.invoke(_settings(url="https://api.example.test:8443/router/v1/",
                                       token_field="max_completion_tokens"), "high", images=[_PNG])
        self.assertEqual(result | {"seconds": 0.0}, dict(
            text="部分作答", status="truncated", error="", seconds=0.0, http=200,
            returned="resolved-openai", stop="length", input_tokens=9, output_tokens=11, reasoning_tokens=5,
        ))
        self.https.assert_called_once()
        self.assertEqual(self.https.call_args.args, ("api.example.test", 8443))
        self.conn.request.assert_called_once()
        request = self.conn.request.call_args
        self.assertEqual(request.args, ("POST", "/router/v1/chat/completions"))
        self.assertEqual(request.kwargs["headers"]["Authorization"], f"Bearer {_KEY}")
        self.assertEqual(json.loads(request.kwargs["body"]), dict(
            stream=False, model=_MODEL["id"], reasoning_effort="high", max_completion_tokens=100,
            messages=[dict(role="user", content=[dict(type="text", text="描述图像"), dict(
                type="image_url", image_url=dict(url="data:image/png;base64," + base64.b64encode(_PNG).decode()),
            )])],
        ))
        self.progress.assert_called_once_with(4)

    def test_anthropic_six_image_payload_and_visible_text_only(self):
        self.conn.getresponse.return_value = _Response(dict(
            model="resolved-anthropic", stop_reason="max_tokens",
            content=[dict(type="text", text="第一段"), dict(type="thinking", thinking="hidden"),
                     dict(type="text", text="第二段")],
            usage=dict(input_tokens=9, output_tokens=11),
        ))
        result = self.invoke(_settings("anthropic"), images=[_PNG, _JPEG] * 3)
        self.assertEqual((result["status"], result["stop"], result["text"]), ("truncated", "max_tokens", "第一段第二段"))
        self.assertEqual((result["input_tokens"], result["output_tokens"]), (9, 11))
        self.conn.request.assert_called_once()
        request = self.conn.request.call_args
        self.assertEqual(request.args, ("POST", "/v1/messages"))
        self.assertEqual(request.kwargs["headers"]["x-api-key"], _KEY)
        self.assertEqual(request.kwargs["headers"]["anthropic-version"], "2023-06-01")
        content = [dict(type="text", text="描述图像")]
        for image, media_type in ((_PNG, "image/png"), (_JPEG, "image/jpeg")) * 3:
            content.append(dict(type="image", source=dict(type="base64", media_type=media_type,
                                                          data=base64.b64encode(image).decode())))
        self.assertEqual(json.loads(request.kwargs["body"]), dict(
            stream=False, model=_MODEL["id"], max_tokens=100, messages=[dict(role="user", content=content)],
        ))

    def test_only_loopback_allows_missing_env_key(self):
        del os.environ["PELICAN_API_KEY"]
        self.assertEqual(custom_api.catalog(_settings())["source"], "configured")
        self.assertIn("PELICAN_API_KEY", self.invoke(_settings(api_key=_KEY))["error"])
        self.https.assert_not_called()
        local_connection = self.http.return_value
        local_connection.getresponse.return_value = _Response(dict(
            content=[dict(type="text", text="成功")], stop_reason="end_turn",
        ))
        result = self.invoke(_settings("anthropic", "http://[::1]:1234/v1", api_key=_KEY), "medium")
        self.assertEqual((result["status"], result["text"]), ("ok", "成功"))
        self.assertEqual(self.http.call_args.args, ("::1", 1234))
        request = local_connection.request.call_args.kwargs
        self.assertNotIn("x-api-key", request["headers"])
        payload = json.loads(request["body"])
        self.assertEqual(payload["thinking"], {"type": "adaptive"})
        self.assertEqual(payload["output_config"], {"effort": "medium"})

    def test_response_errors_secrets_redirects_and_body_bounds(self):
        for response in (
            _Response(dict(error=_KEY), status=401),
            _Response(dict(location="https://elsewhere.example.test", error=_KEY), status=307),
            _Response(dict(error=_KEY)),
            _Response(dict(model=_KEY, choices=[dict(message=dict(content="ok"), finish_reason="stop")])),
            _Response(dict(choices=[dict(message=dict(content=_KEY), finish_reason="stop")])),
            _Response(dict(choices=[dict(message=dict(content="ok"), finish_reason="stop")]), length=100),
        ):
            self.conn.request.reset_mock()
            self.conn.getresponse.return_value = response
            result = self.invoke()
            self.assertEqual((result["status"], result["text"]), ("error", ""))
            self.assertNotIn(_KEY, str(result))
            self.conn.request.assert_called_once()
        self.conn.getresponse.return_value = _Response(dict(error=_KEY * 20))
        with patch.object(custom_api, "_MAX_RESPONSE_BYTES", 20):
            result = self.invoke()
        self.assertEqual((result["status"], result["stop"], result["text"]), ("truncated", "local_limit", ""))

    def test_image_capability_and_pre_cancelled_fail_before_connecting(self):
        self.assertIn("未声明支持图像", self.invoke(_settings(models=[dict(_MODEL, vision=False)]), images=[_PNG])["error"])
        self.assertIn("6 张", self.invoke(images=[_PNG] * 7)["error"])
        self.cancel.set()
        result = self.invoke()
        self.assertEqual((result["status"], result["stop"], result["error"]), ("cancelled", "cancelled", ""))
        self.https.assert_not_called()

    def test_cancellation_and_deadline_interrupt_blocked_response(self):
        for cancelled in (True, False):
            with self.subTest(cancelled=cancelled):
                released = Event()
                self.conn.sock.shutdown.reset_mock()
                self.conn.sock.shutdown.side_effect = lambda _: released.set()

                def wait_response():
                    if cancelled:
                        self.cancel.set()
                    if not released.wait(2):
                        raise AssertionError("watchdog did not interrupt the socket")
                    raise ConnectionResetError(_KEY)

                self.conn.getresponse.side_effect = wait_response
                with patch.object(custom_api, "_TIMEOUT", 0.05):
                    result = self.invoke()
                self.assertEqual((result["status"], result["stop"]),
                                 ("cancelled", "cancelled") if cancelled else ("error", "timeout"))
                self.assertNotIn(_KEY, str(result))
                self.conn.sock.shutdown.assert_called_once()
                self.cancel.clear()


if __name__ == "__main__":
    unittest.main()
