"""Model catalogs, discovery adapters, and user enablement preferences.

The notes UI needs one small, provider-neutral model shape even though the
launchers accept different arguments: ``ca``/``cca`` use compatibility flags,
while Cline, OpenRouter, and OpenCode accept a model argument.  This module is
the single source for that translation.  Built-in entries cover the models
known to the installed harnesses; discovery refreshes the catalogs that are
explicitly dynamic without blocking the evdev hotkey thread.

The preferences file is deliberately separate from ``notes.json``.  It stores
only opt-in model visibility and preserves unknown top-level data so a newer
checkout can add fields without an older checkout rewriting them away.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from typing import Any
from urllib.request import Request, urlopen

from .codex_models import CODEX_MODELS


EffortRow = tuple[str, str]

_FOUR_LEVEL_EFFORTS: tuple[EffortRow, ...] = (
    ("low", "-l"),
    ("medium", "-m"),
    ("high", "-h"),
    ("xhigh", "-xh"),
)
_FIVE_LEVEL_EFFORTS = (*_FOUR_LEVEL_EFFORTS, ("max", "-max"))
_SIX_LEVEL_EFFORTS = (*_FIVE_LEVEL_EFFORTS, ("ultra", "-ultra"))
_OPENCODE_EFFORTS: tuple[EffortRow, ...] = (
    ("high", "-h"),
    ("xhigh", "-xh"),
    ("max", "-max"),
)
_NO_EFFORTS: tuple[EffortRow, ...] = ()


@dataclass(frozen=True)
class ModelOption:
    """Describe one selectable model for one harness.

    Args:
        model_id: Canonical identifier persisted in note metadata.
        label: Short human-readable label shown in the selector.
        launch_value: Value passed to the launcher, either a compatibility flag
            or the model id accepted by ``--model``. ``None`` means the
            harness has no per-launch model argument.
        launch_style: ``"flag"`` for ACC compatibility flags, ``"argument"``
            for ``--model <value>``, or ``"none"`` for metadata-only models.
        efforts: Canonical effort names and their launcher flags supported by
            this model. An empty tuple means that the harness has no effort
            control for the model.
        aliases: Older or provider-native spellings accepted when reading a
            note. Aliases are never written back to the shared notes store.
        source: Human-readable provenance used in diagnostics and refresh logs.
    """

    model_id: str
    label: str
    launch_value: str | None
    launch_style: str
    efforts: tuple[EffortRow, ...] = _NO_EFFORTS
    aliases: tuple[str, ...] = ()
    source: str = "built-in"


def _flag(
    model_id: str,
    flag: str,
    *,
    label: str | None = None,
    efforts: tuple[EffortRow, ...] = _FOUR_LEVEL_EFFORTS,
    aliases: tuple[str, ...] = (),
) -> ModelOption:
    return ModelOption(
        model_id=model_id,
        label=label or model_id,
        launch_value=flag,
        launch_style="flag",
        efforts=efforts,
        aliases=aliases,
    )


def _argument(
    model_id: str,
    *,
    label: str | None = None,
    efforts: tuple[EffortRow, ...] = _FIVE_LEVEL_EFFORTS,
    aliases: tuple[str, ...] = (),
    source: str = "built-in",
) -> ModelOption:
    return ModelOption(
        model_id=model_id,
        label=label or model_id,
        launch_value=model_id,
        launch_style="argument",
        efforts=efforts,
        aliases=aliases,
        source=source,
    )


def _codex_models() -> tuple[ModelOption, ...]:
    """Build the Codex picker from its separate model definitions.

    Parameters: none.
    Returns: Codex model options in picker order.
    """
    print("parameters=none", file=sys.stderr)
    ladders = {4: _FOUR_LEVEL_EFFORTS, 5: _FIVE_LEVEL_EFFORTS, 6: _SIX_LEVEL_EFFORTS}
    result = tuple(
        _flag(model, f"-{model}", label=label, aliases=aliases, efforts=ladders[levels])
        for model, label, aliases, levels in CODEX_MODELS
    )
    print(result, file=sys.stderr)
    return result


_CLAUDE_MODELS = (
    # Keep the two legacy rows first: existing presets and muscle memory use
    # their old order, while the remaining exact ACC rows follow unchanged.
    _flag(
        "opus 1m",
        "-opus",
        label="opus 1m",
        efforts=_FIVE_LEVEL_EFFORTS,
        aliases=("opus", "opus[1m]", "opus-5"),
    ),
    _flag(
        "fable 1m",
        "-fable",
        label="fable 1m",
        efforts=_FIVE_LEVEL_EFFORTS,
        aliases=("fable", "fable[1m]", "fable-5"),
    ),
    _flag(
        "claude-mythos-5",
        "-mythos-5",
        efforts=_FIVE_LEVEL_EFFORTS,
        aliases=("mythos-5",),
    ),
    _flag(
        "claude-mythos-preview",
        "-mythos-preview",
        efforts=_FIVE_LEVEL_EFFORTS,
        aliases=("mythos-preview",),
    ),
    _flag(
        "sonnet 5 1m",
        "-sonnet-5",
        label="sonnet 5 1m",
        efforts=_FIVE_LEVEL_EFFORTS,
        aliases=("sonnet-5", "sonnet-5[1m]"),
    ),
    _flag(
        "sonnet 4.6 1m",
        "-sonnet-4.6",
        label="sonnet 4.6 1m",
        efforts=_FIVE_LEVEL_EFFORTS,
        aliases=("sonnet-4.6", "sonnet-4-6", "sonnet-4-6[1m]"),
    ),
    _flag(
        "haiku 4.5",
        "-haiku-4.5",
        label="haiku 4.5",
        efforts=_FIVE_LEVEL_EFFORTS,
        aliases=("haiku-4.5", "claude-haiku-4-5-20251001"),
    ),
)


def _argument_rows(
    model_ids: tuple[str, ...],
    *,
    efforts: tuple[EffortRow, ...] = _FIVE_LEVEL_EFFORTS,
    source: str = "built-in",
) -> tuple[ModelOption, ...]:
    """Build argument-style options with readable labels from provider IDs."""
    return tuple(
        _argument(
            model_id,
            label=model_id,
            efforts=efforts,
            source=source,
        )
        for model_id in model_ids
    )


# Static entries are intentionally explicit. Dynamic providers are augmented
# by ``discover_models`` and the user can hide any row through Ctrl+Shift+M.
MODEL_CATALOGS: dict[str, tuple[ModelOption, ...]] = {
    "ca": _codex_models(),
    # NVIDIA uses its wrapper-configured model, not the ChatGPT catalog.
    "na": (),
    "cca": _CLAUDE_MODELS,
    "ga": (
        _flag(
            "grok-composer-2.5-fast",
            "-comp",
            label="Composer 2.5",
            efforts=_NO_EFFORTS,
        ),
        _flag(
            "grok-4.7",
            "-grok",
            label="Grok 4.7",
            efforts=_NO_EFFORTS,
            aliases=("grok", "grok47", "grok-4.7", "grok-47"),
        ),
        _flag(
            "grok-4.6",
            "-grok46",
            label="Grok 4.6",
            efforts=_NO_EFFORTS,
            aliases=("grok46", "grok-4.6", "grok-46"),
        ),
        _flag(
            "grok-4.5",
            "-grok45",
            label="Grok 4.5",
            efforts=_NO_EFFORTS,
            aliases=("grok45", "grok-4.5", "grok-45"),
        ),
    ),
    "cla": _argument_rows(
        (
            "cline-pass/glm-5.2",
            "cline/claude-sonnet-4",
            "anthropic/claude-sonnet-4-20250514",
            "anthropic/claude-opus-4-1-20250805",
            "anthropic/claude-haiku-4-5-20251001",
            "openai/gpt-5",
            "openai/gpt-5-mini",
            "google/gemini-2.5-pro",
            "google/gemini-2.5-flash",
            "cerebras/glm-4.6",
            "openrouter/qwen/qwen3-coder",
            "ollama/qwen3-coder",
            "lmstudio/ornstein3.6-35b-a3b",
            "lmstudio/vibethinker-1.5b",
        ),
        efforts=_FOUR_LEVEL_EFFORTS,
    ),
    "oa": (
        # The OpenRouter Codex (oa) harness now defaults to the Ox Alpha
        # stealth model from the Agent Command Center configuration (OPENROUTER_CODEX_MODEL).
        _argument(
            "stealth/ox-alpha",
            label="Ox Alpha",
            efforts=_FOUR_LEVEL_EFFORTS,
            aliases=("tencent/hy3:free", "hy3"),
            source="OpenRouter built-in fallback (Agent Command Center default)",
        ),
        *_argument_rows(
            (
                "anthropic/claude-sonnet-4",
                "anthropic/claude-haiku-4.5",
                "openai/gpt-5",
                "google/gemini-2.5-pro",
                "x-ai/grok-4.5",
                "z-ai/glm-4.6",
                "qwen/qwen3.5-plus",
            ),
            efforts=_FOUR_LEVEL_EFFORTS,
            source="OpenRouter built-in fallback",
        ),
    ),
    "qa": _argument_rows(
        ("ornstein3.6-35b-a3b", "vibethinker-1.5b"),
        efforts=_NO_EFFORTS,
        source="LM Studio built-in fallback",
    ),
    "oca": _argument_rows(
        (
            "opencode/big-pickle",
            "opencode/deepseek-v4-flash-free",
            "opencode/hy3-free",
            "opencode/mimo-v2.5-free",
            "opencode/nemotron-3-ultra-free",
            "opencode/north-mini-code-free",
            "opencode-go/deepseek-v4-flash",
            "opencode-go/deepseek-v4-pro",
            "opencode-go/glm-5.1",
            "opencode-go/glm-5.2",
            "opencode-go/kimi-k2.6",
            "opencode-go/kimi-k2.7-code",
            "opencode-go/mimo-v2.5",
            "opencode-go/mimo-v2.5-pro",
            "opencode-go/minimax-m2.7",
            "opencode-go/minimax-m3",
            "opencode-go/qwen3.6-plus",
            "opencode-go/qwen3.7-max",
            "opencode-go/qwen3.7-plus",
        ),
        efforts=_OPENCODE_EFFORTS,
        source="OpenCode built-in fallback",
    ),
}

_DEFAULT_EFFORTS_BY_HARNESS = {
    "ca": _FOUR_LEVEL_EFFORTS,
    "na": _FOUR_LEVEL_EFFORTS,
    "cca": _FIVE_LEVEL_EFFORTS,
    "cla": _FOUR_LEVEL_EFFORTS,
    "oa": _FOUR_LEVEL_EFFORTS,
    "oca": _OPENCODE_EFFORTS,
    "ga": _NO_EFFORTS,
    "qa": _NO_EFFORTS,
}


def model_option_for(harness: str | None, model_id: str | None) -> ModelOption | None:
    """Resolve a canonical or legacy model spelling for a harness.

    Parameters: harness - launcher family; model_id - stored or observed model spelling.
    Returns: matching model option, or None when the spelling is unknown.
    """
    print(f"harness={harness} model_id={model_id}", file=sys.stderr)
    wanted = (model_id or "").strip()
    if not wanted:
        print(None, file=sys.stderr)
        return None
    if harness == "ca":
        wanted = wanted.casefold()
    for option in MODEL_CATALOGS.get(harness or "", ()):
        spellings = (option.model_id, *option.aliases)
        if harness == "ca":
            spellings = tuple(spelling.casefold() for spelling in spellings)
        if wanted in spellings:
            print(option, file=sys.stderr)
            return option
    print(None, file=sys.stderr)
    return None


def effort_rows_for(harness: str | None, model_id: str | None) -> tuple[EffortRow, ...]:
    """Return only the effort rows supported by a model and harness."""
    option = model_option_for(harness, model_id)
    if option is not None:
        return option.efforts
    return _DEFAULT_EFFORTS_BY_HARNESS.get(harness or "", _FOUR_LEVEL_EFFORTS)


def merge_discovered_options(
    harness: str, discovered: tuple[ModelOption, ...]
) -> tuple[ModelOption, ...]:
    """Merge discovered rows after built-ins while keeping IDs unique."""
    rows = list(MODEL_CATALOGS.get(harness, ()))
    known = {option.model_id for option in rows}
    for option in discovered:
        if option.model_id not in known:
            rows.append(option)
            known.add(option.model_id)
    return tuple(rows)


def _run_capture(command: list[str], *, timeout: float = 15.0) -> str:
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode != 0:
        return ""
    return result.stdout


def _discover_opencode() -> tuple[ModelOption, ...]:
    rows: list[ModelOption] = []
    for line in _run_capture(["opencode", "models"]).splitlines():
        model_id = line.strip()
        if "/" not in model_id or any(char.isspace() for char in model_id):
            continue
        rows.append(
            _argument(
                model_id,
                efforts=_OPENCODE_EFFORTS,
                source="opencode models",
            )
        )
    return tuple(rows)


def _discover_lmstudio() -> tuple[ModelOption, ...]:
    rows: list[ModelOption] = []
    for line in _run_capture(["lms", "ls"]).splitlines():
        match = re.match(r"^\s*([A-Za-z0-9_.:-]+)\s+", line)
        if not match:
            continue
        model_id = match.group(1)
        if model_id.lower() in {"model", "embedding", "name"}:
            continue
        rows.append(
            _argument(
                model_id,
                efforts=_NO_EFFORTS,
                source="lms ls",
            )
        )
    return tuple(rows)


def _discover_cline(home: Path | None = None) -> tuple[ModelOption, ...]:
    path = (home or Path.home()) / ".cline" / "data" / "settings" / "providers.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ()
    rows: list[ModelOption] = []
    seen: set[str] = set()
    providers = data if isinstance(data, dict) else {}
    for provider_name, provider in providers.items():
        if not isinstance(provider, dict):
            continue
        model_id = provider.get("model")
        if not isinstance(model_id, str) or not model_id.strip():
            continue
        model_id = model_id.strip()
        # Cline's own provider model is already namespaced in current config;
        # namespace an unqualified BYOK value to avoid confusing providers.
        qualified = model_id if "/" in model_id else f"{provider_name}/{model_id}"
        if qualified in seen:
            continue
        seen.add(qualified)
        rows.append(
            _argument(
                qualified,
                efforts=_FOUR_LEVEL_EFFORTS,
                source="Cline providers.json",
            )
        )
    return tuple(rows)


def _discover_openrouter() -> tuple[ModelOption, ...]:
    request = Request(
        "https://openrouter.ai/api/v1/models",
        headers={"Accept": "application/json", "User-Agent": "phrase-automation"},
    )
    try:
        with urlopen(request, timeout=10) as response:  # noqa: S310 - fixed HTTPS URL
            payload = json.load(response)
    except (OSError, ValueError, json.JSONDecodeError):
        return ()
    rows: list[ModelOption] = []
    for item in payload.get("data", []) if isinstance(payload, dict) else []:
        if not isinstance(item, dict):
            continue
        model_id = item.get("id")
        if not isinstance(model_id, str) or not model_id.strip():
            continue
        supported = item.get("supported_parameters", ())
        has_reasoning = isinstance(supported, list) and "reasoning" in supported
        rows.append(
            _argument(
                model_id,
                label=str(item.get("name") or model_id),
                efforts=_FIVE_LEVEL_EFFORTS if has_reasoning else _NO_EFFORTS,
                source="OpenRouter /api/v1/models",
            )
        )
    return tuple(rows)


def discover_models(harness: str, *, home: Path | None = None) -> tuple[ModelOption, ...]:
    """Discover currently available models for a dynamic harness.

    This function performs subprocess/network I/O and must run in a worker
    thread. It intentionally returns an empty tuple on a missing optional
    harness or unavailable network, leaving the static catalog usable.
    """
    try:
        if harness == "oca":
            return _discover_opencode()
        if harness == "oa":
            return _discover_openrouter()
        if harness == "cla":
            return _discover_cline(home)
        if harness == "qa":
            return _discover_lmstudio()
    except (OSError, subprocess.SubprocessError, TimeoutError):
        return ()
    return ()


class ModelCatalogPreferences:
    """Load and persist per-harness enabled-model selections.

    Missing ``enabled`` entries mean all known models are enabled.  Once a user
    toggles a row, the harness receives an explicit list containing the current
    catalog's enabled IDs. Unknown top-level JSON keys are retained verbatim.
    """

    def __init__(self, path: str | Path | None = None):
        configured = path or os.environ.get("PHRASE_AUTOMATION_MODEL_CATALOG")
        if configured:
            self.path = Path(configured).expanduser()
        else:
            config_root = Path(
                os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")
            )
            self.path = config_root / "phrase_automation" / "model_catalog.json"
        self._lock = RLock()
        self._data: dict[str, Any] = {}
        self._enabled: dict[str, set[str]] = {}
        self._load()

    def _load(self) -> None:
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            loaded = {}
        if not isinstance(loaded, dict):
            loaded = {}
        self._data = dict(loaded)
        enabled = loaded.get("enabled", {})
        if isinstance(enabled, dict):
            self._enabled = {
                str(harness): {str(model) for model in models}
                for harness, models in enabled.items()
                if isinstance(models, list)
            }

    def options(self, harness: str, dynamic: tuple[ModelOption, ...] = ()) -> tuple[ModelOption, ...]:
        """Return built-in rows plus the supplied discovered rows."""
        return merge_discovered_options(harness, dynamic)

    def is_enabled(self, harness: str, model_id: str) -> bool:
        """Return visibility, honoring aliases in an explicit model allowlist."""
        with self._lock:
            enabled = self._enabled.get(harness)
            if enabled is None:
                return True
            option = model_option_for(harness, model_id)
            aliases = set(option.aliases) if option is not None else set()
            return model_id in enabled or bool(aliases & enabled)

    def enabled_options(
        self, harness: str, options: tuple[ModelOption, ...] | None = None
    ) -> tuple[ModelOption, ...]:
        """Filter model rows using the current harness preference."""
        rows = options or self.options(harness)
        return tuple(option for option in rows if self.is_enabled(harness, option.model_id))

    def set_enabled(
        self,
        harness: str,
        model_id: str,
        enabled: bool,
        options: tuple[ModelOption, ...] | None = None,
    ) -> None:
        """Update a model and clear its aliases; call :meth:`save` off-thread."""
        with self._lock:
            current = self._enabled.setdefault(
                harness,
                {option.model_id for option in (options or self.options(harness))},
            )
            option = model_option_for(harness, model_id)
            aliases = set(option.aliases) if option is not None else set()
            if enabled:
                current.difference_update(aliases)
                current.add(option.model_id if option is not None else model_id)
            else:
                current.discard(model_id)
                current.difference_update(aliases)

    def set_all(
        self,
        harness: str,
        enabled: bool,
        options: tuple[ModelOption, ...] | None = None,
    ) -> None:
        """Enable or disable every currently known row for one harness."""
        rows = options or self.options(harness)
        with self._lock:
            self._enabled[harness] = (
                {option.model_id for option in rows} if enabled else set()
            )

    def include_new_models(
        self, harness: str, options: tuple[ModelOption, ...]
    ) -> None:
        """Make newly discovered rows visible when a harness has an override."""
        with self._lock:
            enabled = self._enabled.get(harness)
            if enabled is not None:
                enabled.update(option.model_id for option in options)

    def save(self) -> None:
        """Atomically write preferences while retaining unknown JSON fields."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            payload = dict(self._data)
            payload["enabled"] = {
                harness: sorted(models)
                for harness, models in sorted(self._enabled.items())
            }
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=self.path.parent, delete=False
        ) as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            temporary = Path(handle.name)
        os.replace(temporary, self.path)


def model_launch_args(option: ModelOption) -> list[str]:
    """Return the model-specific argv fragment for a catalog option."""
    if option.launch_style == "flag" and option.launch_value:
        return [option.launch_value]
    if option.launch_style == "argument" and option.launch_value:
        return ["--model", option.launch_value]
    return []
