"""Contract tests without network requests, model accounts or CLI installations."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from ari.providers import ProviderError, complete, validate_provider


def cloud(kind):
    return {"kind": kind, "model": "example", "key_env": f"{kind.upper()}_API_KEY"}


class ProviderConfigTests(unittest.TestCase):
    def test_credentials_are_only_read_on_invocation(self):
        with patch.dict(os.environ, clear=True):
            validate_provider(cloud("openai"))
            with self.assertRaisesRegex(ProviderError, "credential"):
                complete(cloud("openai"), "request")

    def test_custom_gateway_requires_dedicated_credentials(self):
        gateway = {**cloud("openai"), "base_url": "https://gateway.example/v1"}
        with self.assertRaisesRegex(ProviderError, "key_env"):
            validate_provider(gateway)
        validate_provider({**gateway, "key_env": "ARI_GATEWAY_KEY"})

    def test_invalid_configs(self):
        for changes in (
            {"kind": []},
            {"kind": "other"},
            {"kind": "codex"},
            {"model": "--option"},
            {"api_key": "example"},
            {"key_env": "HOME"},
            {"key_env": "ARI_STUDY_KEY\n"},
            {"timeout": False},
            {"timeout": 0},
            {"timeout": 1801},
        ):
            with self.subTest(changes=changes), self.assertRaises(ProviderError):
                validate_provider({**cloud("gemini"), **changes})

    def test_invalid_api_bases(self):
        for base in (
            "https://bad:port/v1",
            "https://good.example/v1?key=value",
            "https://user:pass@good.example",
            "https://good.example/v1#token",
            "http://localhost.example/v1",
            "http://127.0.0.1@outside.example/v1",
            "ftp://127.0.0.1",
            "https://example.com/v1\n",
            "https://[::1",
            "",
        ):
            with self.subTest(base=base), self.assertRaises(ProviderError):
                validate_provider(
                    {
                        "kind": "openai",
                        "model": "example",
                        "base_url": base,
                        "key_env": "ARI_TEST_KEY",
                    }
                )


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.https = self.enterContext(
            patch("ari.providers.http.client.HTTPSConnection")
        )
        self.http = self.enterContext(patch("ari.providers.http.client.HTTPConnection"))
        self.key = "synthetic-credential"
        values = {
            cloud(k)["key_env"]: self.key for k in ("openai", "anthropic", "gemini")
        }
        self.enterContext(patch.dict(os.environ, values))
        for factory in (self.https, self.http):
            response = factory.return_value.getresponse.return_value
            response.__enter__.return_value = response
            response.status = 200
        self.response = self.https.return_value.getresponse.return_value

    def request(self, factory):
        client = factory.return_value
        client.request.assert_called_once()
        client.close.assert_called_once()
        method, path, body, headers = client.request.call_args.args
        self.assertEqual(method, "POST")
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertNotIn(self.key, path + body.decode())
        return path, json.loads(body), headers

    def test_openai(self):
        self.response.read.return_value = b'{"choices":[{"message":{"content":"{}"}}]}'
        self.assertEqual(complete(cloud("openai"), "test"), "{}")
        self.https.assert_called_once_with("api.openai.com", None, timeout=120)
        path, body, headers = self.request(self.https)
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(headers["Authorization"], "Bearer " + self.key)
        self.assertEqual(body["messages"], [{"role": "user", "content": "test"}])
        self.assertEqual(body["model"], "example")

    def test_openai_structured_response(self):
        self.response.read.return_value = b'{"choices":[{"message":{"content":"{}"}}]}'
        config = {**cloud("openai"), "structured": True}
        schema = {"type": "object"}
        complete(config, "test", schema=schema)
        _, body, _ = self.request(self.https)
        self.assertEqual(body["response_format"]["json_schema"]["schema"], schema)
        self.assertTrue(body["response_format"]["json_schema"]["strict"])

    def test_anthropic_filters_thinking(self):
        self.response.read.return_value = (
            b'{"content":[{"type":"thinking","thinking":"internal"},'
            b'{"type":"text","text":"{"},{"type":"text","text":"}"}]}'
        )
        self.assertEqual(complete(cloud("anthropic"), "test"), "{}")
        self.https.assert_called_once_with("api.anthropic.com", None, timeout=120)
        path, body, headers = self.request(self.https)
        self.assertEqual(path, "/v1/messages")
        self.assertEqual(headers["x-api-key"], self.key)
        self.assertIn("anthropic-version", headers)
        self.assertEqual(body["messages"], [{"role": "user", "content": "test"}])
        self.assertGreater(body["max_tokens"], 0)

    def test_gemini_filters_thoughts(self):
        self.response.read.return_value = (
            b'{"candidates":[{"content":{"parts":[{"thought":true,"text":"internal"},'
            b'{"text":"{}"}]}}]}'
        )
        self.assertEqual(complete(cloud("gemini"), "test"), "{}")
        self.https.assert_called_once_with(
            "generativelanguage.googleapis.com", None, timeout=120
        )
        path, body, headers = self.request(self.https)
        self.assertEqual(path, "/v1beta/models/example:generateContent")
        self.assertEqual(headers["x-goog-api-key"], self.key)
        self.assertEqual(body["contents"][0]["parts"], [{"text": "test"}])

    def test_loopback_does_not_receive_cloud_keys(self):
        config = {
            "kind": "openai",
            "model": "local:small",
            "timeout": 15,
            "base_url": "http://127.0.0.1:11434/v1/",
        }
        response = self.http.return_value.getresponse.return_value
        response.read.return_value = b'{"choices":[{"message":{"content":"{}"}}]}'
        self.assertEqual(complete(config, "検証"), "{}")
        self.http.assert_called_once_with("127.0.0.1", 11434, timeout=15)
        path, body, headers = self.request(self.http)
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(body["messages"][0]["content"], "検証")
        self.assertNotIn("Authorization", headers)

    def test_redirect_and_timeout(self):
        self.response.status = 307
        with self.assertRaisesRegex(ProviderError, "HTTP 307"):
            complete(cloud("openai"), "test")
        self.https.assert_called_once()
        self.response.read.assert_not_called()
        self.https.return_value.request.side_effect = TimeoutError(self.key)
        with self.assertRaisesRegex(ProviderError, "^Provider timed out$"):
            complete(cloud("openai"), "test")

    def test_invalid_responses_are_rejected_without_exposing_content(self):
        for raw in (
            b"invalid json",
            b"{}",
            b'{"choices":[]}',
            b'{"choices":[{"message":{"content":""}}]}',
            b'{"choices":[{"message":{"content":"{}"},"finish_reason":"length"}]}',
            b'{"choices":[{"message":{"content":"synthetic-credential"}}]}',
            b" " * (1_048_576 + 1),
        ):
            self.response.read.return_value = raw
            with self.assertRaises(ProviderError) as error:
                complete(cloud("openai"), "private request")
            self.assertNotIn(self.key, str(error.exception))
            self.assertNotIn("private request", str(error.exception))


class CodexTests(unittest.TestCase):
    def test_codex_runs_in_empty_ephemeral_directory(self):
        config = {"kind": "codex", "model": "example"}

        def fake_run(args, **kwargs):
            self.assertEqual(list(Path(kwargs["cwd"]).iterdir()), [])
            self.assertNotIn("OPENAI_API_KEY", kwargs["env"])
            self.assertFalse(kwargs["shell"])
            self.assertEqual(kwargs["input"], b"private request")
            self.assertNotIn("private request", args)
            self.assertEqual(args[1], "exec")
            self.assertIn("--ephemeral", args)
            self.assertIn("--ignore-user-config", args)
            self.assertIn("read-only", args)
            self.assertIn("shell_tool", args)
            self.assertEqual(args[-1], "-")
            kwargs["stdout"].write(b"{}\n")

        with (
            patch("ari.providers.shutil.which", return_value=sys.executable),
            patch("ari.providers.subprocess.run", side_effect=fake_run) as run,
            patch.dict(os.environ, {"OPENAI_API_KEY": "synthetic-credential"}),
        ):
            self.assertEqual(complete(config, "private request"), "{}")
            self.assertFalse(Path(run.call_args.kwargs["cwd"]).exists())
            run.side_effect = subprocess.CalledProcessError(1, "private command")
            with self.assertRaises(ProviderError) as error:
                complete(config, "private request")
            self.assertNotIn("private", str(error.exception))
