"""Public Notes model selection, badge, and transfer context regressions."""

import pytest

from src.hotkey.model_catalog import MODEL_CATALOGS, effort_rows_for, model_option_for
from src.notes.worktree_transfer import model_context_window
from src.overlay.notes_display import build_agent_config_badge, notes_overlay_markup


@pytest.mark.parametrize("alias,model,levels", [
    ("sol", "gpt-6.2-sol", 6),
    ("62sol", "gpt-6.2-sol", 6),
    ("astra", "gpt-6.3-astra", 5),
    ("62astra", "gpt-6.2-astra", 6),
    ("61sol", "gpt-6.1-sol", 5),
    ("gpt-6-sol", "gpt-6.1-sol", 5),
    ("6astra", "gpt-6-astra", 6),
])
def test_notes_model_selection_and_effort(alias, model, levels):
    """Resolve picker aliases to exact launch IDs and supported effort tiers.

    Parameters: alias - saved or selected spelling; model - expected ID; levels - tier count.
    Returns: None.
    """
    print(f"alias={alias} model={model} levels={levels}")
    option = model_option_for("ca", alias)
    assert option is not None, alias
    assert option.model_id == model and option.launch_value == f"-{model}", alias
    assert len(effort_rows_for("ca", alias)) == levels, alias
    assert ("xhigh", "-xh") in effort_rows_for("ca", alias), alias
    print(None)


@pytest.mark.parametrize("model,window", [("gpt-6.2-sol", 500_000), ("gpt-6.2-astra", 272_000), ("gpt-6.3-astra", 272_000)])
def test_notes_model_badge_and_context(model, window):
    """Display the selected model and use its context size during transfer.

    Parameters: model - canonical model ID; window - context size in tokens.
    Returns: None.
    """
    print(f"model={model} window={window}")
    plain, _markup = notes_overlay_markup(build_agent_config_badge("ca", model, "xhigh"))
    assert model.upper() in plain and "XHIGH" in plain, model
    assert model_context_window(model) == window, model
    print(None)


def test_notes_picker_initial_model_stays_unchanged():
    """Keep the existing initial picker selection when adding models.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert MODEL_CATALOGS["ca"][0].model_id == "gpt-6-astra"
    print(None)


@pytest.mark.parametrize("observed,expected", [
    ("GPT-6.3-Astra", "gpt-6.3-astra"),
    ("GPT-6.2-Sol", "gpt-6.2-sol"),
    ("GPT-6.2-Astra", "gpt-6.2-astra"),
    ("GPT-6.1-Sol", "gpt-6.1-sol"),
])
def test_observed_codex_labels_remain_launchable(observed, expected):
    """Resolve pane display names to the canonical model launcher flag.

    Parameters: observed - pane status label; expected - upstream model ID.
    Returns: None.
    """
    print(f"observed={observed} expected={expected}")
    option = model_option_for("ca", observed)
    assert option is not None and option.launch_value == f"-{expected}", observed
    print(None)
