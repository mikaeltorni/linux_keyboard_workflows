"""Adapter for generic OpenRouter generation owned by the Kitty CLI.

Project-prompt generation calls the installed ``kitty-terminal-description``
JSON protocol so model credentials and HTTP behavior remain centralized in the
repository that owns them.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections.abc import Callable

from .base_component import BaseComponent
from .openrouter_client import (
    STATUS_BAD_RESPONSE,
    STATUS_EMPTY,
    STATUS_NO_KEY,
    STATUS_OK,
    STATUS_OUT_OF_CREDITS,
    STATUS_RATE_LIMITED,
    STATUS_REQUEST_FAILED,
    TextResult,
)

_KNOWN_STATUSES = {
    STATUS_OK,
    STATUS_NO_KEY,
    STATUS_RATE_LIMITED,
    STATUS_OUT_OF_CREDITS,
}


class KittyOpenRouterClient(BaseComponent):
    """Generate text through ``kitty-terminal-description generate-json``."""

    def __init__(
        self,
        logger=None,
        *,
        executable: str | None = None,
        runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
        timeout: float = 620.0,
    ):
        """Initialize the CLI adapter.

        Args:
            logger: Centralized Phrase Automation logger.
            executable: Optional CLI path override, primarily for tests.
            runner: Subprocess runner compatible with :func:`subprocess.run`.
            timeout: Positive outer process timeout in seconds.
        """
        super().__init__(logger)
        configured = (os.environ.get("KITTY_TERMINAL_DESCRIPTION_CLI") or "").strip()
        self.executable = executable or configured or shutil.which(
            "kitty-terminal-description"
        )
        self.runner = runner
        self.timeout = max(1.0, float(timeout))

    def generate_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int,
        temperature: float = 0.0,
        event: str = "generate_text",
        model: str | None = None,
    ) -> TextResult:
        """Send one untruncated generation request through the shared CLI.

        Args:
            system_prompt: Instruction message defining the response contract.
            user_prompt: Complete user context sent without clipping.
            max_tokens: Positive output-token ceiling.
            temperature: Sampling temperature.
            event: Non-sensitive diagnostic operation name.
            model: Optional model id.

        Returns:
            TextResult: Structured success or failure from the shared owner.
        """
        if not self.executable:
            self.logger.warn(
                "kitty_openrouter_client.py:cli_missing",
                event=event,
            )
            return TextResult(
                STATUS_REQUEST_FAILED,
                "",
                "kitty-terminal-description CLI not found",
            )
        request_payload = {
            "system_prompt": system_prompt,
            "user_prompt": user_prompt,
            "model": model or "",
            "max_tokens": int(max_tokens),
            "temperature": float(temperature),
        }
        self.logger.info(
            "kitty_openrouter_client.py:request",
            event=event,
            model=model or "default",
            input_characters=len(system_prompt) + len(user_prompt),
        )
        try:
            completed = self.runner(
                [self.executable, "generate-json"],
                input=json.dumps(request_payload),
                text=True,
                capture_output=True,
                check=False,
                timeout=self.timeout,
            )
        except (OSError, subprocess.SubprocessError) as error:
            self.logger.warn(
                "kitty_openrouter_client.py:request_failed",
                event=event,
                error=str(error),
            )
            return TextResult(STATUS_REQUEST_FAILED, "", f"shared CLI failed: {error}")
        if completed.returncode != 0:
            return TextResult(
                STATUS_REQUEST_FAILED,
                "",
                f"shared CLI exited {completed.returncode}",
            )
        try:
            response = json.loads(completed.stdout)
            status = str(response["status"])
            text = str(response.get("text") or "")
            detail = str(response.get("detail") or "")
        except (ValueError, KeyError, TypeError) as error:
            return TextResult(STATUS_BAD_RESPONSE, "", f"invalid shared CLI response: {error}")
        if status == "skipped":
            status = STATUS_EMPTY
        elif status == "error":
            status = STATUS_REQUEST_FAILED
        elif status not in _KNOWN_STATUSES:
            status = STATUS_REQUEST_FAILED
        self.logger.info(
            "kitty_openrouter_client.py:response",
            event=event,
            status=status,
            output_characters=len(text),
        )
        return TextResult(status, text, detail)


__all__ = ["KittyOpenRouterClient"]
