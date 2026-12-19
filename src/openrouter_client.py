"""OpenRouter chat client for the Sac API command feature.

Calls the OpenRouter chat/completions endpoint with the same qwen Flash model
the summaries feature uses, returning shell commands the user can paste into a
terminal. The client is deliberately dependency-free (stdlib urllib only) so
it runs unchanged inside the apps uv environment where third-party HTTP
libraries are not installed.

The OpenRouter API key is read from OPENROUTER_API_KEY in the environment or
from a .env file at the repository root (the same file the summaries feature
and the installer copy the key into). Loading never overrides an already
exported key.

Components:
    - OpenRouterClient: Stateless caller returning a structured result.
    - parse_commands: Extract runnable commands from a model response (handles
      fenced bash blocks, line continuation, and trailing comments).

Usage example:
    from src.openrouter_client import OpenRouterClient
    result = OpenRouterClient().generate_commands(
        "list the largest files in the current directory tree"
    )
    if result.ok:
        print(result.commands)
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any, NamedTuple
from urllib import error, request

DEFAULT_MODEL = "qwen/qwen3.7-flash"
OPENROUTER_ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
HTTP_REFERER = "https://github.com/mikaeltorni/linux_keyboard_workflows"
X_TITLE = "Phrase Automation Sac"

DEFAULT_CACHE_TTL_SECONDS = 6 * 60 * 60

STATUS_OK = "ok"
STATUS_NO_KEY = "no_key"
STATUS_RATE_LIMITED = "rate_limited"
STATUS_OUT_OF_CREDITS = "out_of_credits"
STATUS_HTTP_ERROR = "http_error"
STATUS_REQUEST_FAILED = "request_failed"
STATUS_BAD_RESPONSE = "bad_response"
STATUS_EMPTY = "empty"

SYSTEM_PROMPT = (
    "You are a shell-command generator. Respond with terminal commands that "
    "accomplish the users request, and nothing else. Use a single bash fenced "
    "block when there is more than one command. Prefer standard POSIX and GNU "
    "coreutils. Do not explain, do not add prose, and do not ask questions. If "
    "the request is unsafe or impossible, return an empty block."
)


class CommandResult(NamedTuple):
    """Outcome of a command-generation attempt."""

    status: str
    commands: list[str]
    detail: str = ""


class TextResult(NamedTuple):
    """Outcome of a plain-text generation request."""

    status: str
    text: str
    detail: str = ""


def _state_dir() -> Path:
    """Return the repository-local state directory for the cache."""
    override = (os.environ.get("PHRASE_AUTOMATION_STATE_DIR") or "").strip()
    if override:
        return Path(override).expanduser()
    return Path(__file__).resolve().parent.parent / ".cache"


def _cache_dir() -> Path:
    return _state_dir() / "api-command"


def _resolve_model() -> str:
    """Return the configured model id, falling back to the qwen Flash default."""
    return (os.environ.get("OPENROUTER_API_COMMAND_MODEL") or "").strip() or DEFAULT_MODEL


def _resolve_timeout() -> float:
    """Return the request timeout in seconds, defaulting to 20.0."""
    raw = (os.environ.get("OPENROUTER_API_COMMAND_TIMEOUT") or "").strip()
    try:
        value = float(raw)
    except ValueError:
        return 20.0
    return value if value > 0 else 20.0


def _resolve_cache_ttl() -> float:
    """Return the command cache TTL in seconds, defaulting to six hours."""
    raw = (os.environ.get("OPENROUTER_API_COMMAND_CACHE_TTL") or "").strip()
    if not raw:
        return float(DEFAULT_CACHE_TTL_SECONDS)
    try:
        return float(raw)
    except ValueError:
        return float(DEFAULT_CACHE_TTL_SECONDS)


def _env_file_candidates() -> list[Path]:
    """Return .env paths to probe for the OpenRouter key, most specific first."""
    candidates: list[Path] = []
    override = (os.environ.get("OPENROUTER_ENV_FILE") or "").strip()
    if override:
        candidates.append(Path(override).expanduser())
    config_home = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    candidates.append(
        Path(config_home) / "linux-kitty-terminal-description" / "openrouter.env"
    )
    here = Path(__file__).resolve()
    candidates.append(here.parent.parent / ".env")
    candidates.append(here.parent / ".env")
    return candidates


def _load_dotenv(path: Path | None = None) -> None:
    """Load KEY=VALUE lines from the first readable env file into the env.

    Existing os.environ keys are never overwritten so an exported key always
    wins. export prefixes and wrapping quotes are stripped.
    """
    paths = [path] if path is not None else _env_file_candidates()
    for env_path in paths:
        try:
            text = Path(env_path).read_text(encoding="utf-8")
        except (OSError, ValueError):
            continue
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            if key.startswith("export "):
                key = key[len("export "):].strip()
            if key and key not in os.environ:
                os.environ[key] = value.strip().strip('"').strip("'")
        return


def api_key() -> str:
    """Return the OpenRouter API key, loading env files on demand.

    Prefers an exported OPENROUTER_API_KEY; otherwise probes the repository
    .env files (see _env_file_candidates).
    """
    key = (os.environ.get("OPENROUTER_API_KEY") or "").strip()
    if key:
        return key
    _load_dotenv()
    return (os.environ.get("OPENROUTER_API_KEY") or "").strip()


def _cache_path(prompt: str, model: str) -> Path:
    digest = hashlib.sha256(f"{model}\n{prompt}".encode("utf-8")).hexdigest()
    return _cache_dir() / f"{digest}.txt"


def _read_cache(prompt: str, model: str) -> str | None:
    """Return a fresh cached command blob, or None when disabled/missing/stale."""
    ttl = _resolve_cache_ttl()
    if ttl <= 0:
        return None
    path = _cache_path(prompt, model)
    try:
        if not path.is_file() or (time.time() - path.stat().st_mtime) > ttl:
            return None
        data = path.read_text(encoding="utf-8")
    except OSError:
        return None
    return data or None


def _write_cache(prompt: str, model: str, blob: str) -> None:
    """Persist a command blob atomically; no-ops on errors or empty content."""
    if not blob:
        return
    ttl = _resolve_cache_ttl()
    if ttl <= 0:
        return
    try:
        path = _cache_path(prompt, model)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(blob, encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass


_FENCE_RE = re.compile(r"```(?:\w*)\n(.*?)```", re.DOTALL)
_TRAILING_COMMENT_RE = re.compile(r"(?<!\\)#.*$")
_CONTINUATION_RE = re.compile(r"\\\s*$")


def parse_commands(text: str) -> list[str]:
    """Extract runnable shell commands from a model response.

    Handles three shapes:
    - A single bash fenced block -> one or more commands.
    - Multiple fenced blocks -> all commands concatenated in order.
    - No fences (raw command lines) -> the trimmed lines as commands.

    Each command has trailing comments and surrounding blank/whitespace removed,
    and backslash line-continuations are joined so a multi-line sed/find
    invocation becomes one pasteable command. Empty results yield [].
    """
    if not text:
        return []
    blocks = _FENCE_RE.findall(text)
    if blocks:
        raw = "\n".join(blocks)
    else:
        raw = text
    commands: list[str] = []
    buffer = ""
    for line in raw.splitlines():
        stripped = _TRAILING_COMMENT_RE.sub("", line).rstrip()
        if _CONTINUATION_RE.search(stripped):
            buffer += stripped[:-1] + " "
            continue
        if buffer:
            buffer += stripped
            joined = buffer.strip()
            if joined:
                commands.append(joined)
            buffer = ""
            continue
        if stripped.strip():
            commands.append(stripped.strip())
    if buffer.strip():
        commands.append(buffer.strip())
    # Collapse internal whitespace left by line-continuation joins (each
    # continuation appended a single space), so a `find \n  -mtime` join does
    # not paste with a doubled space.
    commands = [re.sub(r"\s+", " ", command) for command in commands]
    seen: set[str] = set()
    unique: list[str] = []
    for command in commands:
        if command not in seen:
            seen.add(command)
            unique.append(command)
    return unique


def _classify_http_error(code: int, body: str) -> str:
    """Map an OpenRouter HTTP failure to a coarse status string."""
    lowered = (body or "").lower()
    if code == 429 or "rate limit" in lowered:
        return STATUS_RATE_LIMITED
    if code == 402 or "credit" in lowered or "quota" in lowered or "insufficient" in lowered:
        return STATUS_OUT_OF_CREDITS
    return STATUS_HTTP_ERROR


def _emit_log(logger: Any, level: str, source: str, **fields: Any) -> None:
    """Log through either :class:`DebugLogger` or a stdlib :class:`logging.Logger`."""
    if hasattr(logger, "log_entry"):
        method_name = "warn" if level == "warning" else level
        method = getattr(logger, method_name, logger.info)
        method(source, **fields)
        return
    if isinstance(logger, logging.Logger):
        suffix = " | ".join(f"{key}={value}" for key, value in fields.items())
        message = f"[{source}] {suffix}" if suffix else f"[{source}]"
        logger.log(getattr(logging, level.upper(), logging.INFO), message)


def _chat_payload(model, cleaned_system, cleaned_user, max_tokens, temperature, provider_reasoning):
    """Prepare a chat request without overriding mandatory model reasoning.
    Parameters: model - slug, cleaned_system - instructions, cleaned_user - private input,
        max_tokens - output ceiling, temperature - sampling setting, provider_reasoning - use provider defaults.
    Returns: JSON-ready request fields.
    """
    print(f"{model=} cleaned_system=<private> cleaned_user=<private> {max_tokens=} "
          f"{temperature=} {provider_reasoning=}")
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": cleaned_system},
            {"role": "user", "content": cleaned_user},
        ],
        "max_tokens": max(1, int(max_tokens)),
        "temperature": float(temperature),
    }
    if not provider_reasoning:
        payload["reasoning"] = {"enabled": False}
    print("payload=<private>")
    return payload


class OpenRouterClient:
    """Generate shell commands for a natural-language prompt via OpenRouter."""

    def __init__(self, logger=None, *, model: str | None = None, key: str | None = None):
        """Initialize the client.

        Args:
            logger: Optional caller-supplied logger; a local module logger is
                used when omitted so diagnostics still reach .log.
            model: Override model id; defaults to _resolve_model.
            key: Override API key; defaults to api_key.
        """
        if logger is not None:
            self.logger = logger
        else:
            from .debug_logger import get_logger

            self.logger = get_logger(
                "openrouter_client",
                "openrouter_client.log",
                stream=True,
            )
        self._model = model
        self._key = key

    def generate_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int,
        temperature: float = 0.2,
        event: str = "generate_text",
        model: str | None = None,
        provider_reasoning: bool = False,
    ) -> TextResult:
        """Request plain text through the shared OpenRouter transport.

        This is the common dependency-free request path used by both the §ac
        shell-command generator and project-system-prompt generation.

        Parameters: self - configured client, system_prompt - instructions, user_prompt - context,
            max_tokens - output limit, temperature - sampling setting, event - diagnostic name,
            model - optional request model, provider_reasoning - leave reasoning to the endpoint.
        Returns: TextResult with the private reply or failure status.
        """
        print(f"self={object.__repr__(self)} system_prompt=<private> user_prompt=<private> "
              f"{max_tokens=} {temperature=} {event=} {model=} {provider_reasoning=}")
        cleaned_system = (system_prompt or "").strip()
        cleaned_user = (user_prompt or "").strip()
        if not cleaned_system or not cleaned_user:
            _emit_log(
                self.logger,
                "warning",
                "openrouter_client.py_generate_text",
                event=event,
                detail="empty prompt",
            )
            outcome = TextResult(STATUS_EMPTY, "", "empty prompt")
            print(f"status={outcome.status} text=<private length={len(outcome.text)}> detail=<private>")
            return outcome

        resolved_model = model or self._model or _resolve_model()
        key = (self._key or "").strip() or api_key()
        if not key:
            _emit_log(
                self.logger,
                "warning",
                "openrouter_client.py_generate_text",
                event=event,
                detail="no OPENROUTER_API_KEY",
            )
            outcome = TextResult(STATUS_NO_KEY, "", "no OPENROUTER_API_KEY")
            print(f"status={outcome.status} text=<private length={len(outcome.text)}> detail=<private>")
            return outcome

        payload = _chat_payload(resolved_model, cleaned_system, cleaned_user, max_tokens,
                                temperature, provider_reasoning)
        data = json.dumps(payload).encode("utf-8")
        req = request.Request(OPENROUTER_ENDPOINT, data=data, method="POST")
        req.add_header("Authorization", f"Bearer {key}")
        req.add_header("Content-Type", "application/json")
        req.add_header("HTTP-Referer", HTTP_REFERER)
        req.add_header("X-Title", X_TITLE)

        _emit_log(
            self.logger,
            "info",
            "openrouter_client.py_generate_text",
            event=event,
            model=resolved_model,
            phase="request",
        )
        try:
            with request.urlopen(req, timeout=_resolve_timeout()) as resp:
                body = resp.read().decode("utf-8", "replace")
        except error.HTTPError as exc:
            try:
                err_body = exc.read().decode("utf-8", "replace")
            except (OSError, ValueError):
                err_body = ""
            status = _classify_http_error(exc.code, err_body)
            _emit_log(
                self.logger,
                "warning",
                "openrouter_client.py_generate_text",
                event=event,
                http_code=exc.code,
                status=status,
            )
            outcome = TextResult(status, "", f"HTTP {exc.code}: {err_body[:200]}")
            print(f"status={outcome.status} text=<private length={len(outcome.text)}> detail=<private>")
            return outcome
        except (error.URLError, TimeoutError, OSError) as exc:
            _emit_log(
                self.logger,
                "warning",
                "openrouter_client.py_generate_text",
                event=event,
                error=str(exc),
            )
            outcome = TextResult(STATUS_REQUEST_FAILED, "", f"request failed: {exc}")
            print(f"status={outcome.status} text=<private length={len(outcome.text)}> detail=<private>")
            return outcome

        try:
            parsed = json.loads(body)
            content = parsed["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            _emit_log(
                self.logger,
                "warning",
                "openrouter_client.py_generate_text",
                event=event,
                error=str(exc),
            )
            outcome = TextResult(STATUS_BAD_RESPONSE, "", f"bad response: {exc}")
            print(f"status={outcome.status} text=<private length={len(outcome.text)}> detail=<private>")
            return outcome
        if not isinstance(content, str) or not content.strip():
            _emit_log(
                self.logger,
                "warning",
                "openrouter_client.py_generate_text",
                event=event,
                detail="empty response",
            )
            outcome = TextResult(STATUS_EMPTY, "", "empty response")
            print(f"status={outcome.status} text=<private length={len(outcome.text)}> detail=<private>")
            return outcome
        _emit_log(
            self.logger,
            "info",
            "openrouter_client.py_generate_text",
            event=event,
            model=resolved_model,
            characters=len(content),
            phase="ok",
        )
        outcome = TextResult(STATUS_OK, content, "")
        print(f"status={outcome.status} text=<private length={len(outcome.text)}> detail=<private>")
        return outcome

    def generate_text_streaming(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int,
        temperature: float = 0.2,
        event: str = "generate_text_streaming",
        model: str | None = None,
        token_callback: Any = None,
        log_interval_seconds: float = 5.0,
    ) -> TextResult:
        """Stream plain text from OpenRouter, reporting live token progress.

        Identical in contract to :meth:`generate_text` but consumes a
        server-sent-events response so callers can observe generation while it
        happens. The socket timeout applies per read rather than to the whole
        response, so a stalled upstream is detected instead of hanging until the
        full-response deadline.

        Args:
            system_prompt: Instruction message defining the response contract.
            user_prompt: Task/context message supplied to the model.
            max_tokens: Positive response-token ceiling.
            temperature: Sampling temperature sent to OpenRouter.
            event: Diagnostic event label distinguishing callers.
            model: Optional per-request model override.
            token_callback: Optional callable invoked as
                ``(tokens, characters, elapsed_seconds)`` at most once per
                ``log_interval_seconds``. Callback errors are swallowed so a
                faulty progress sink can never abort generation.
            log_interval_seconds: Throttle window for progress callbacks and
                structured progress logs.

        Returns:
            A :class:`TextResult` with the accumulated text on ``STATUS_OK``.
        """
        cleaned_system = (system_prompt or "").strip()
        cleaned_user = (user_prompt or "").strip()
        if not cleaned_system or not cleaned_user:
            _emit_log(
                self.logger,
                "warning",
                "openrouter_client.py_generate_text_streaming",
                event=event,
                detail="empty prompt",
            )
            return TextResult(STATUS_EMPTY, "", "empty prompt")

        resolved_model = model or self._model or _resolve_model()
        key = (self._key or "").strip() or api_key()
        if not key:
            _emit_log(
                self.logger,
                "warning",
                "openrouter_client.py_generate_text_streaming",
                event=event,
                detail="no OPENROUTER_API_KEY",
            )
            return TextResult(STATUS_NO_KEY, "", "no OPENROUTER_API_KEY")

        payload = {
            "model": resolved_model,
            "messages": [
                {"role": "system", "content": cleaned_system},
                {"role": "user", "content": cleaned_user},
            ],
            "max_tokens": max(1, int(max_tokens)),
            "temperature": float(temperature),
            "reasoning": {"enabled": False},
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        data = json.dumps(payload).encode("utf-8")
        req = request.Request(OPENROUTER_ENDPOINT, data=data, method="POST")
        req.add_header("Authorization", f"Bearer {key}")
        req.add_header("Content-Type", "application/json")
        req.add_header("HTTP-Referer", HTTP_REFERER)
        req.add_header("X-Title", X_TITLE)
        req.add_header("Accept", "text/event-stream")

        started = time.monotonic()
        _emit_log(
            self.logger,
            "info",
            "openrouter_client.py_generate_text_streaming",
            event=event,
            model=resolved_model,
            phase="request",
        )

        chunks: list[str] = []
        delta_count = 0
        usage_tokens = 0
        last_report = started

        def _report(force: bool = False) -> None:
            """Emit a throttled progress log and progress callback."""
            nonlocal last_report
            now = time.monotonic()
            if not force and (now - last_report) < max(0.0, float(log_interval_seconds)):
                return
            last_report = now
            elapsed = now - started
            characters = sum(len(chunk) for chunk in chunks)
            tokens = usage_tokens or delta_count
            _emit_log(
                self.logger,
                "info",
                "openrouter_client.py_generate_text_streaming",
                event=event,
                model=resolved_model,
                phase="progress",
                tokens=tokens,
                characters=characters,
                elapsed_seconds=round(elapsed, 1),
                tokens_per_second=round(tokens / elapsed, 2) if elapsed > 0 else 0.0,
            )
            if callable(token_callback):
                try:
                    token_callback(tokens, characters, elapsed)
                except Exception as exc:  # never let a progress sink break generation
                    _emit_log(
                        self.logger,
                        "warning",
                        "openrouter_client.py_generate_text_streaming",
                        event=event,
                        detail="token_callback failed",
                        error=str(exc),
                    )

        try:
            with request.urlopen(req, timeout=_resolve_timeout()) as resp:
                for raw_line in resp:
                    line = raw_line.decode("utf-8", "replace").strip()
                    if not line or line.startswith(":"):
                        # Blank separators and ": OPENROUTER PROCESSING" keepalives.
                        continue
                    if not line.startswith("data:"):
                        continue
                    body_line = line[len("data:"):].strip()
                    if body_line == "[DONE]":
                        break
                    try:
                        event_obj = json.loads(body_line)
                    except ValueError:
                        continue
                    usage = event_obj.get("usage")
                    if isinstance(usage, dict):
                        completion = usage.get("completion_tokens")
                        if isinstance(completion, int) and completion > 0:
                            usage_tokens = completion
                    choices = event_obj.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    piece = delta.get("content")
                    if isinstance(piece, str) and piece:
                        chunks.append(piece)
                        delta_count += 1
                        _report()
        except error.HTTPError as exc:
            try:
                err_body = exc.read().decode("utf-8", "replace")
            except (OSError, ValueError):
                err_body = ""
            status = _classify_http_error(exc.code, err_body)
            _emit_log(
                self.logger,
                "warning",
                "openrouter_client.py_generate_text_streaming",
                event=event,
                code=exc.code,
                error=err_body[:200],
            )
            return TextResult(status, "", f"HTTP {exc.code}: {err_body[:200]}")
        except (error.URLError, TimeoutError, OSError, ValueError) as exc:
            elapsed = time.monotonic() - started
            _emit_log(
                self.logger,
                "warning",
                "openrouter_client.py_generate_text_streaming",
                event=event,
                error=str(exc),
                phase="stream_failed",
                tokens=usage_tokens or delta_count,
                elapsed_seconds=round(elapsed, 1),
            )
            return TextResult(STATUS_REQUEST_FAILED, "", f"request failed: {exc}")

        content = "".join(chunks)
        if not content.strip():
            _emit_log(
                self.logger,
                "warning",
                "openrouter_client.py_generate_text_streaming",
                event=event,
                detail="empty response",
            )
            return TextResult(STATUS_EMPTY, "", "empty response")
        _report(force=True)
        elapsed = time.monotonic() - started
        _emit_log(
            self.logger,
            "info",
            "openrouter_client.py_generate_text_streaming",
            event=event,
            model=resolved_model,
            characters=len(content),
            tokens=usage_tokens or delta_count,
            elapsed_seconds=round(elapsed, 1),
            phase="ok",
        )
        return TextResult(STATUS_OK, content, "")

    def generate_commands(self, prompt: str, *, use_cache: bool = True) -> CommandResult:
        """Request shell commands for prompt from the OpenRouter model.

        Network and parsing failures are reported as structured statuses rather
        than raised. Successful responses are cached (keyed by model + prompt)
        so repeated prompts reuse the result.

        Args:
            prompt: Free-form natural-language description of the task.
            use_cache: When False, skip reading/writing the command cache.

        Returns:
            A CommandResult; commands is populated on STATUS_OK.
        """
        cleaned_prompt = " ".join((prompt or "").split())
        if not cleaned_prompt:
            _emit_log(self.logger, "warning", "openrouter_client.py_generate_commands", detail="empty prompt")
            return CommandResult(STATUS_EMPTY, [], "empty prompt")

        model = self._model or _resolve_model()
        if use_cache:
            cached = _read_cache(cleaned_prompt, model)
            if cached is not None:
                _emit_log(self.logger, "info", "openrouter_client.py_generate_commands", model=model, cache="hit")
                return CommandResult(STATUS_OK, parse_commands(cached), "cache")

        generated = self.generate_text(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=cleaned_prompt,
            max_tokens=512,
            temperature=0.2,
            event="generate_commands",
            model=model,
        )
        if generated.status != STATUS_OK:
            return CommandResult(generated.status, [], generated.detail)

        commands = parse_commands(generated.text)
        if not commands:
            _emit_log(self.logger, "warning", "openrouter_client.py_generate_commands", model=model, detail="no commands")
            return CommandResult(STATUS_EMPTY, [], "no commands generated")
        if use_cache:
            _write_cache(cleaned_prompt, model, "\n".join(commands))
        _emit_log(
            self.logger,
            "info",
            "openrouter_client.py_generate_commands",
            model=model,
            commands=len(commands),
            phase="ok",
        )
        return CommandResult(STATUS_OK, commands, "")
