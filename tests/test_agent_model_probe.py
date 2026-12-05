"""Tests for extracting authoritative model ids from live agent status rows."""

from src.agent_monitor.model_probe import observe_agent_model


def test_observe_codex_model_from_bottom_status_row():
    observed = observe_agent_model(
        "codex",
        "gpt-6-astra high · ~/projects/demo · Context 87% left",
    )

    assert observed is not None
    assert observed.launch_model == "gpt-6-astra"
    assert observed.note_model == "gpt-6-astra"


def test_observe_claude_model_from_bottom_status_row():
    observed = observe_agent_model(
        "claude",
        "  Opus 5 (1M context) · low | phrase_automation | 157.1k/200.0k (79%)",
    )

    assert observed is not None
    assert observed.launch_model == "opus[1m]"
    assert observed.note_model == "opus"


def test_observe_legacy_claude_opus_4_8_status_still_maps_to_opus():
    """Older mid-flight panes that still print Opus 4.8 reattach as opus."""
    observed = observe_agent_model(
        "claude",
        "  Opus 4.8 (1M context) · low | phrase_automation | 157.1k/200.0k (79%)",
    )

    assert observed is not None
    assert observed.launch_model == "opus[1m]"
    assert observed.note_model == "opus"


def test_codex_family_model_ids_are_detected_for_openrouter_and_nvidia():
    for kind, model in (
        ("openrouter", "tencent/hy3:free"),
        ("nvidia", "deepseek-ai/deepseek-v4-pro"),
    ):
        observed = observe_agent_model(
            kind,
            f"{model} high · ~/projects/demo · Context 90% left",
        )

        assert observed is not None
        assert observed.launch_model == model
        assert observed.note_model == model


def test_opencode_model_is_detected_from_model_variant_status_row():
    observed = observe_agent_model(
        "opencode",
        "┃ Build · GLM-5.2 OpenCode Go · high",
    )

    assert observed is not None
    assert observed.launch_model == "opencode-go/glm-5.2"
    assert observed.note_model == "opencode-go/glm-5.2"


def test_session_kind_is_derived_from_acc_tmux_name():
    from src.agent_monitor.model_probe import session_kind_from_tmux_name

    assert session_kind_from_tmux_name("acc-codex-demo") == "codex"
    assert session_kind_from_tmux_name("acc-openrouter-demo") == "openrouter"
    assert session_kind_from_tmux_name("acc-opencode-demo") == "opencode"
    assert session_kind_from_tmux_name("phrase_automation") == ""


def test_unknown_agent_kind_is_not_monitored():
    assert observe_agent_model("unknown", "gpt-6-astra high · demo") is None


def test_unrelated_pane_line_is_not_treated_as_model_status():
    assert observe_agent_model("codex", "The task mentions gpt-6-astra") is None
