"""Stateless, single-turn text adapters. No optional Python dependencies."""

import http.client
import json
import os
import re
import shutil
import subprocess
import tempfile
from urllib.parse import SplitResult, urlsplit

_BASES = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta",
}
_LOOPBACK = {"localhost", "127.0.0.1", "::1"}
_LIMIT = 1_048_576


class ProviderError(ValueError):
    """An error whose message may be shown without exposing the request or response."""


def _endpoint(config: dict) -> SplitResult:
    kind = config["kind"]
    base = config.get("base_url", _BASES[kind])
    if not isinstance(base, str) or not re.fullmatch(r"[a-zA-Z0-9.\[\]:/_-]+", base):
        raise ProviderError("Invalid API base URL")
    try:
        url = urlsplit(base.rstrip("/"))
        if not url.hostname or url.port == 0 or url.netloc.endswith(":"):
            raise ValueError
    except ValueError:
        raise ProviderError("Invalid API host or port") from None
    local = url.hostname in _LOOPBACK
    if url.scheme != "https" and not (local and url.scheme == "http"):
        raise ProviderError("Use HTTPS outside loopback")
    if not local or "key_env" in config:
        key = config.get("key_env")
        vendor = f"{kind.upper()}_API_KEY"
        if not isinstance(key, str) or not (
            (key == vendor and url.geturl() == _BASES[kind])
            or re.fullmatch(r"ARI_[A-Z0-9_]+_KEY", key)
        ):
            raise ProviderError(
                "Use the vendor key_env at its default URL or ARI_*_KEY"
            )
    return url


def validate_provider(config: dict) -> None:
    """Check the public settings without reading credentials or starting a client."""
    if not isinstance(config, dict) or config.get("kind") not in (*_BASES, "codex"):
        raise ProviderError("Unknown provider kind")
    kind, model = config["kind"], config.get("model")
    if not isinstance(model, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}", model
    ):
        raise ProviderError("Expected a model identifier")
    if kind == "gemini" and ("/" in model or ":" in model):
        raise ProviderError("Use a bare Gemini model name")
    timeout = config.get("timeout", 120)
    if type(timeout) is not int or not 1 <= timeout <= 1800:
        raise ProviderError("Timeout must be an integer from 1 to 1800 seconds")
    fields = {"kind", "model", "timeout"}
    if kind == "openai":
        fields.add("structured")
        if not isinstance(config.get("structured", False), bool):
            raise ProviderError("structured must be a boolean")
    if kind != "codex":
        fields.update({"base_url", "key_env"})
        _endpoint(config)
    if config.keys() - fields:
        raise ProviderError("Unexpected provider fields")


def _reply(kind: str, data: dict) -> str:
    if kind == "openai":
        choice = data["choices"][0]
        if choice.get("finish_reason", "stop") == "stop":
            return choice["message"]["content"]
    elif kind == "anthropic":
        if data.get("stop_reason", "end_turn") == "end_turn":
            return "".join(b["text"] for b in data["content"] if b["type"] == "text")
    else:
        choice = data["candidates"][0]
        if choice.get("finishReason", "STOP") == "STOP":
            parts = choice["content"]["parts"]
            return "".join(p["text"] for p in parts if not p.get("thought"))
    raise ProviderError("Provider did not finish normally")


def _http(config: dict, prompt: str, timeout: int, schema: dict | None) -> str:
    kind, model = config["kind"], config["model"]
    url = _endpoint(config)
    headers = {"Content-Type": "application/json"}
    key = os.getenv(config["key_env"], "") if "key_env" in config else ""
    if "key_env" in config and not re.fullmatch(r"[!-~]+", key):
        raise ProviderError("Missing or invalid provider credential")
    if key:
        if kind == "openai":
            headers["Authorization"] = f"Bearer {key}"
        elif kind == "anthropic":
            headers["x-api-key"] = key
        else:
            headers["x-goog-api-key"] = key
    body: dict
    if kind == "gemini":
        route = f"/models/{model}:generateContent"
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json"},
        }
    else:
        body = {"model": model, "messages": [{"role": "user", "content": prompt}]}
        if kind == "anthropic":
            route = "/messages"
            headers["anthropic-version"] = "2023-06-01"
            body["max_tokens"] = 4096
        else:
            route = "/chat/completions"
            if config.get("structured"):
                if not schema:
                    raise ProviderError("Missing response schema")
                body["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "research_response",
                        "strict": True,
                        "schema": schema,
                    },
                }

    # Direct connections keep credentials out of redirects and environment proxies.
    connection = (
        http.client.HTTPSConnection
        if url.scheme == "https"
        else http.client.HTTPConnection
    )
    if url.hostname is None:
        raise ProviderError("Missing API host")
    client = connection(url.hostname, url.port, timeout=timeout)
    try:
        client.request("POST", url.path + route, json.dumps(body).encode(), headers)
        with client.getresponse() as response:
            if response.status != 200:
                raise ProviderError(f"Provider returned HTTP {response.status}")
            raw = response.read(_LIMIT + 1)
    finally:
        client.close()
    if len(raw) > _LIMIT:
        raise ProviderError("Response exceeds 1 MiB")
    try:
        result = _reply(kind, json.loads(raw))
    except (
        AttributeError,
        TypeError,
        KeyError,
        IndexError,
        json.JSONDecodeError,
        RecursionError,
    ):
        raise ProviderError("Malformed provider response") from None
    if key and isinstance(result, str) and key in result:
        raise ProviderError("Response contains the provider credential")
    return result


def _codex(model: str, prompt: str, timeout: int) -> str:
    # Require the native Windows executable, as batch shims can invoke a shell.
    exe = shutil.which("codex.exe" if os.name == "nt" else "codex")
    if not exe or not os.path.isabs(exe):
        raise ProviderError("Install Codex CLI on an absolute PATH entry")
    args = [
        exe,
        "exec",
        "--ephemeral",
        "--ignore-user-config",
        "--skip-git-repo-check",
        "--sandbox",
        "read-only",
        "-c",
        'approval_policy="never"',
        "-c",
        'web_search="disabled"',
    ]
    for feature in (
        "shell_tool",
        "apps",
        "plugins",
        "hooks",
        "computer_use",
        "multi_agent",
    ):
        args.extend(["--disable", feature])
    args.extend(["--model", model, "-"])
    # Keep the CLI login, but don't forward other providers' API keys.
    allowed = {
        "HOME",
        "PATH",
        "USERPROFILE",
        "SYSTEMROOT",
        "LOCALAPPDATA",
        "APPDATA",
        "TMP",
        "TEMP",
        "TMPDIR",
        "CODEX_HOME",
        "LANG",
        "LC_ALL",
    }
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    with tempfile.TemporaryDirectory() as work, tempfile.TemporaryFile() as out:
        subprocess.run(
            args,
            input=prompt.encode(),
            stdout=out,
            stderr=subprocess.DEVNULL,
            env=env,
            cwd=work,
            timeout=timeout,
            check=True,
            shell=False,
        )
        out.seek(0)
        raw = out.read(_LIMIT + 1)
    if len(raw) > _LIMIT:
        raise ProviderError("Response exceeds 1 MiB")
    return raw.decode()


def complete(config: dict, prompt: str, *, schema: dict | None = None) -> str:
    """Make one call. Never retry automatically or include provider text in errors."""
    validate_provider(config)
    timeout = config.get("timeout", 120)
    try:
        if config["kind"] == "codex":
            text = _codex(config["model"], prompt, timeout)
        else:
            text = _http(config, prompt, timeout, schema)
        if not isinstance(text, str) or not text.strip():
            raise ProviderError("Expected a non-empty text response")
        text.encode("utf-8")  # Reject unpaired surrogates before storing the reply.
        return text.strip()
    except ProviderError:
        raise
    except (TimeoutError, subprocess.TimeoutExpired):
        raise ProviderError("Provider timed out") from None
    except (OSError, http.client.HTTPException, subprocess.SubprocessError, ValueError):
        raise ProviderError(
            "Provider call failed. Check connectivity, login and model"
        ) from None
