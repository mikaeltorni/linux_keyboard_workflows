"""Tests for the harness model catalog and its compatibility rules."""

import json

from src.hotkey.model_catalog import (
    MODEL_CATALOGS,
    ModelCatalogPreferences,
    effort_rows_for,
    model_option_for,
)


def test_ga_catalog_exposes_composer_and_xai_grok_models():
    """Grok exposes Composer, default Grok 4.7, and retained 4.6/4.5 flags."""
    ga_models = MODEL_CATALOGS["ga"]
    assert [(option.model_id, option.launch_value) for option in ga_models] == [
        ("grok-composer-2.5-fast", "-comp"),
        ("grok-4.7", "-grok"),
        ("grok-4.6", "-grok46"),
        ("grok-4.5", "-grok45"),
    ]
    assert [option.label for option in ga_models] == [
        "Composer 2.5",
        "Grok 4.7",
        "Grok 4.6",
        "Grok 4.5",
    ]
    assert all(option.efforts == () for option in ga_models)
    # Aliases match ACC so notes can resolve older spellings and short flags.
    assert model_option_for("ga", "grok").model_id == "grok-4.7"
    assert model_option_for("ga", "grok47").model_id == "grok-4.7"
    assert model_option_for("ga", "grok-4.7").launch_value == "-grok"
    assert model_option_for("ga", "grok46").model_id == "grok-4.6"
    assert model_option_for("ga", "grok-4.6").model_id == "grok-4.6"
    assert model_option_for("ga", "grok-4.6").launch_value == "-grok46"
    assert model_option_for("ga", "grok45").model_id == "grok-4.5"
    assert model_option_for("ga", "grok-4.5").model_id == "grok-4.5"
    assert model_option_for("ga", "grok-4.5").launch_value == "-grok45"


def test_static_catalogs_include_the_provider_models_used_by_the_harnesses():
    """The built-in catalog covers Claude's missing models and OpenCode GLM."""
    claude = {option.model_id for option in MODEL_CATALOGS["cca"]}
    cline = {option.model_id for option in MODEL_CATALOGS["cla"]}
    opencode = {option.model_id for option in MODEL_CATALOGS["oca"]}

    assert {"sonnet 5 1m", "sonnet 4.6 1m", "haiku 4.5"} <= claude
    assert "cline-pass/glm-5.2" in cline
    assert any(model_id.endswith("/glm-5.2") for model_id in opencode)
    assert any(model_id.endswith("/qwen3.7-max") for model_id in opencode)


def test_legacy_claude_model_ids_resolve_without_rewriting_notes():
    """Older opus/fable metadata remains launchable as the catalog grows."""
    assert model_option_for("cca", "opus").model_id == "opus 1m"
    assert model_option_for("cca", "fable").model_id == "fable 1m"
    assert model_option_for("cca", "opus[1m]").model_id == "opus 1m"
    assert model_option_for("cca", "opus-5").model_id == "opus 1m"
    assert model_option_for("cca", "opus").launch_value == "-opus"


def test_codex_catalog_leads_with_gpt_6_astra_and_its_short_aliases():
    """Keep the initial model and resolve current and legacy Codex aliases.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    ca_models = MODEL_CATALOGS["ca"]

    assert ca_models[0].model_id == "gpt-6-astra"
    assert ca_models[0].launch_value == "-gpt-6-astra"
    assert model_option_for("ca", "astra").model_id == "gpt-6.3-astra"
    assert model_option_for("ca", "62astra").model_id == "gpt-6.2-astra"
    assert [label for label, _flag in effort_rows_for("ca", "gpt-6.3-astra")] == [
        "low", "medium", "high", "xhigh", "max"
    ]
    assert model_option_for("ca", "6").model_id == "gpt-6-astra"
    assert model_option_for("ca", "gpt-6").model_id == "gpt-6-astra"
    assert [label for label, _flag in effort_rows_for("ca", "gpt-6-astra")] == [
        "low", "medium", "high", "xhigh", "max", "ultra"
    ]
    sol = model_option_for("ca", "sol")
    assert sol.model_id == "gpt-6.2-sol"
    assert sol.launch_value == "-gpt-6.2-sol"
    assert model_option_for("ca", "gpt-6-sol").model_id == "gpt-6.1-sol"
    luna = model_option_for("ca", "luna")
    assert luna.model_id == "gpt-6-luna"
    assert luna.launch_value == "-gpt-6-luna"
    assert [option.model_id for option in ca_models[:3]] == [
        "gpt-6-astra",
        "gpt-6.1-sol",
        "gpt-6-luna",
    ]
    print(None)


def test_codex_catalog_includes_gpt_6_1_terra_exact_id():
    """Expose Terra in Notes with its canonical id and supported effort rows.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    terra = model_option_for("ca", "gpt-6.1-terra")

    assert terra is not None
    assert terra.model_id == "gpt-6.1-terra"
    assert terra.label == "GPT-6.1 Terra"
    assert terra.launch_value == "-gpt-6.1-terra"
    assert [label for label, _flag in effort_rows_for("ca", terra.model_id)] == [
        "low",
        "medium",
        "high",
        "xhigh",
        "max",
    ]
    print(None)


def test_codex_catalog_resolves_terra_short_alias_for_notes():
    """Resolve the Terra alias to its catalog row and high-effort option.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    terra = model_option_for("ca", "gpt-6.1-terra")

    assert terra is not None
    assert model_option_for("ca", "terra") is terra
    assert ("high", "-h") in effort_rows_for("ca", "terra")
    print(None)


def test_model_effort_rows_are_specific_to_the_selected_model():
    """Codex max/ultra support follows the cached model capabilities."""
    assert [label for label, _flag in effort_rows_for("ca", "gpt-6-astra")] == [
        "low", "medium", "high", "xhigh", "max", "ultra"
    ]
    assert [label for label, _flag in effort_rows_for("ca", "gpt-6.1-sol")] == [
        "low", "medium", "high", "xhigh", "max"
    ]
    assert [label for label, _flag in effort_rows_for("ca", "gpt-6-luna")] == [
        "low", "medium", "high", "xhigh", "max"
    ]
    assert [label for label, _flag in effort_rows_for("ca", "gpt-5.5")] == [
        "low", "medium", "high", "xhigh"
    ]
    assert [label for label, _flag in effort_rows_for("oca", "opencode-go/glm-5.2")] == [
        "high", "xhigh", "max"
    ]


def test_model_catalog_preferences_preserve_unknown_fields_and_default_all_enabled(tmp_path):
    """The separate preference file is additive and never touches notes data."""
    path = tmp_path / "model-catalog.json"
    path.write_text(
        '{"future": {"kept": true}, "enabled": {"ca": ["gpt-5.5", "gpt-6-sol"]}}',
        encoding="utf-8",
    )
    preferences = ModelCatalogPreferences(path)

    assert preferences.is_enabled("ca", "gpt-5.5")
    assert preferences.is_enabled("ca", "gpt-6.1-sol")
    assert not preferences.is_enabled("ca", "gpt-6-astra")
    assert preferences.is_enabled("cca", "sonnet 5 1m")

    preferences.set_enabled("ca", "gpt-6-astra", True)
    preferences.set_enabled("ca", "gpt-6.1-sol", False)
    preferences.save()
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["future"] == {"kept": True}
    assert "gpt-6-astra" in saved["enabled"]["ca"]
    assert "gpt-6.1-sol" not in saved["enabled"]["ca"]
    assert "gpt-6-sol" not in saved["enabled"]["ca"]


def test_nvidia_catalog_does_not_advertise_codex_models():
    """NVIDIA owns its configured default; GPT selections belong to Codex."""
    assert MODEL_CATALOGS["na"] == ()
