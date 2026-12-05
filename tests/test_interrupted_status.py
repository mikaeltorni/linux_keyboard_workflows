"""Interrupted conversation status in the Notes public display helpers."""
from datetime import datetime, timedelta, timezone
import pytest
from src.agent_monitor.stale_pane import interrupted_pane_message, resolve_blocked_run_phase
from src.agent_monitor.status import AgentRunPhase
from src.overlay.notes_display import build_agent_badge
from src.notes.kitty_outline import resolve_outline_color

NOW = datetime(2026, 10, 11, tzinfo=timezone.utc)
BANNER = '■ Conversation interrupted - use /feedback if something went wrong.'
PANE = (f'{BANNER}\n⚠ Heads up, you have less than 10% of your weekly limit left. Run /status for a breakdown.\n'
        '⚠ Heads up, you have less than 25% of your 5h limit left. Run /status for a breakdown.\n'
        '⚠ weekly limit: 7% left\n› c\nGPT-6.1-Sol medium · +26 -3\n')


def test_notes_detects_interrupt_with_quota_notices_and_draft():
    """Preserve interruption across current Codex notice and footer formats.

    Parameters: none.
    Returns: None.
    """
    print('parameters=none')
    assert interrupted_pane_message(PANE) == BANNER
    assert resolve_blocked_run_phase({}, pane_text=PANE) == AgentRunPhase.INTERRUPTED
    assert 'ef4444' in build_agent_badge('INTERRUPTED', 'INTERRUPTED')
    assert resolve_outline_color(None, 'INTERRUPTED').hex_rgb == 'ef4444'
    print(None)


@pytest.mark.parametrize('start,expected', [(None, AgentRunPhase.INTERRUPTED),
    ('bad-time', AgentRunPhase.INTERRUPTED), ((NOW - timedelta(seconds=10)).isoformat(), AgentRunPhase.INTERRUPTED),
    (NOW.isoformat(), AgentRunPhase.INTERRUPTED), ((NOW + timedelta(seconds=1)).isoformat(), None)])
def test_notes_consults_newer_start_hook(start, expected):
    """Trust a later accepted start while stale or invalid hook evidence cannot clear interruption.

    Parameters: start - hook time; expected - required blocked phase.
    Returns: None.
    """
    print(f'start={start} expected={expected}')
    agent = {'run_phase': 'INTERRUPTED', 'stopped_at': NOW.isoformat(),
             'interrupted_at': NOW.isoformat(), 'active_started_at': start, 'active_turn': True}
    assert resolve_blocked_run_phase(agent, pane_text=PANE) == expected
    print(None)


def test_notes_ignores_historical_and_quoted_banners():
    """Reject banners displaced by resumed output and task prose.

    Parameters: none.
    Returns: None.
    """
    print('parameters=none')
    for pane in (f'{BANNER}\n› continue\n• Resumed work\n› \n', '• Discussing Conversation interrupted\n› \n'):
        assert interrupted_pane_message(pane) is None
        assert resolve_blocked_run_phase({}, pane_text=pane) is None
    print(None)


def test_notes_fallback_matches_reported_chrome():
    """Read the actual Codex interruption footer without hiding its banner.

    Parameters: none.
    Returns: None.
    """
    print('parameters=none')
    pane = PANE + '  ? for shortcuts                            ⚠ 4 warnings · f2 to view\n'
    pane = pane.replace('⚠ weekly limit: 7% left', '⚠ 5h limit: 21% left · resets at 12:53 PM · /status')
    assert resolve_blocked_run_phase({}, pane_text=pane) == AgentRunPhase.INTERRUPTED
    print(None)


@pytest.mark.parametrize('pane', ['', '› \n', '• Scrollback without a banner\n› \n'])
def test_notes_native_abort_survives_hidden_banner_and_restart(pane):
    """Use native abort proof while retaining exact newer start recovery.

    Parameters: pane - current capture with unavailable interruption banner.
    Returns: None.
    """
    print(f'pane={pane}')
    agent = {'run_phase': 'INTERRUPTED', 'native_interrupted_at': NOW.isoformat(),
        'interrupted_at': NOW.isoformat(), 'active_started_at': (NOW-timedelta(seconds=5)).isoformat()}
    assert resolve_blocked_run_phase(agent, pane_text=pane) == AgentRunPhase.INTERRUPTED
    agent['active_started_at'] = (NOW+timedelta(seconds=1)).isoformat()
    assert resolve_blocked_run_phase(agent, pane_text=pane) is None
    print(None)
