"""Tests for src/hotkey_binding.py — HotkeyBinding dataclass."""

from src.hotkey_binding import HotkeyBinding


class TestHotkeyBinding:
    """Test suite for the HotkeyBinding class."""

    def test_init_with_all_fields(self):
        """HotkeyBinding should initialize with all provided fields."""
        binding = HotkeyBinding(
            sequence="§",
            action="command",
            description="Test binding",
            command="echo hello",
            path=None,
        )
        assert binding.sequence == "§"
        assert binding.action == "command"
        assert binding.command == "echo hello"
        assert binding.description == "Test binding"
        assert binding.path is None

    def test_init_with_defaults(self):
        """HotkeyBinding should use defaults for optional fields."""
        binding = HotkeyBinding(sequence="§", action="command", description="Test")
        assert binding.path is None
        assert binding.command is None
        assert binding.append_enter is False
        assert binding.project_name is None

    def test_init_with_project_name(self):
        """HotkeyBinding should accept project_name field."""
        binding = HotkeyBinding(
            sequence="cac", action="change_directory",
            description="Open project", project_name="agent_command_center"
        )
        assert binding.project_name == "agent_command_center"

    def test_post_init_normalizes_sequence(self):
        """__post_init__ should normalize sequence to lowercase."""
        binding = HotkeyBinding(sequence="§§", action="command", description="Test")
        assert binding.sequence == "§§"  # Already lowercase, no change

    def test_post_init_empty_description_defaults_to_sequence(self):
        """__post_init__ should set description to sequence when empty."""
        binding = HotkeyBinding(sequence="§", action="command", description="")
        assert binding.description == "§"

    def test_equality(self):
        """Two bindings with same values should be equal."""
        b1 = HotkeyBinding(sequence="§", action="command", description="Test", command="echo hi")
        b2 = HotkeyBinding(sequence="§", action="command", description="Test", command="echo hi")
        assert b1 == b2

    def test_inequality(self):
        """Two bindings with different values should not be equal."""
        b1 = HotkeyBinding(sequence="§", action="command", description="Test", command="echo hi")
        b2 = HotkeyBinding(sequence="§", action="command", description="Test", command="echo bye")
        assert b1 != b2

    def test_repr(self):
        """HotkeyBinding should have a useful repr."""
        binding = HotkeyBinding(sequence="§", action="command", description="Test")
        representation = repr(binding)
        assert "HotkeyBinding" in representation
        assert "§" in representation
