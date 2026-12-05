"""Tests for src/project_binding_generator.py — ProjectBindingGenerator and SequenceGenerator."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.project_binding_generator import BindingGenerationState, ProjectBindingGenerator
from src.sequence_generator import SequenceGenerator
from src.hotkey_binding import HotkeyBinding


class TestProjectBindingGenerator:
    """Test suite for the ProjectBindingGenerator class."""

    @pytest.fixture
    def temp_projects_root(self, tmp_path):
        """Create a temporary projects root with sample subdirectories."""
        (tmp_path / "my_project").mkdir()
        (tmp_path / "another-project").mkdir()
        (tmp_path / ".hidden_dir").mkdir()
        (tmp_path / "readme.txt").touch()
        return tmp_path

    @pytest.fixture
    def generator(self, temp_projects_root):
        """Create a ProjectBindingGenerator with mocked logger."""
        mock_logger = MagicMock()
        gen = ProjectBindingGenerator(temp_projects_root, root_sequence="w", logger=mock_logger)
        return gen

    # ── __init__ ────────────────────────────────────────────────────────

    def test_init_sets_attributes(self):
        """__init__ should store projects_root and normalize root_sequence."""
        mock_logger = MagicMock()
        gen = ProjectBindingGenerator(
            Path("/some/path"), root_sequence="W", logger=mock_logger
        )
        assert gen.projects_root == Path("/some/path")
        assert gen.root_sequence == "w"

    def test_init_empty_root_sequence(self):
        """__init__ should handle empty string root_sequence gracefully."""
        mock_logger = MagicMock()
        gen = ProjectBindingGenerator(Path("/x"), root_sequence="", logger=mock_logger)
        assert gen.root_sequence == ""

    def test_init_none_root_sequence(self):
        """__init__ should handle None root_sequence gracefully."""
        mock_logger = MagicMock()
        gen = ProjectBindingGenerator(Path("/x"), root_sequence=None, logger=mock_logger)
        assert gen.root_sequence == ""

    # ── generate_bindings (public API) ──────────────────────────────────

    def test_generate_bindings_returns_list(self, generator):
        """generate_bindings should return a list of HotkeyBinding instances."""
        result = generator.generate_bindings()
        assert isinstance(result, list)

    def test_generate_bindings_creates_root_binding(self, generator):
        """generate_bindings should create a root binding when root_sequence is set."""
        result = generator.generate_bindings()
        root_bindings = [b for b in result if b.path == str(generator.projects_root.resolve())]
        assert len(root_bindings) == 1
        assert root_bindings[0].sequence == "w"

    def test_generate_bindings_creates_project_bindings(self, generator):
        """generate_bindings should create a binding per project directory."""
        result = generator.generate_bindings()
        project_bindings = [b for b in result if b.path != str(generator.projects_root.resolve())]
        assert len(project_bindings) == 2

    def test_generate_bindings_skips_hidden_dirs(self, generator):
        """generate_bindings should skip directories starting with '.'."""
        (generator.projects_root / ".git").mkdir()
        result = generator.generate_bindings()
        project_paths = {Path(b.path).name for b in result if b.path != str(generator.projects_root.resolve())}
        assert ".git" not in project_paths

    def test_generate_bindings_skips_files(self, generator):
        """generate_bindings should skip non-directory entries."""
        result = generator.generate_bindings()
        file_entries = [b for b in result if Path(b.path).is_file()]
        assert len(file_entries) == 0

    def test_generate_bindings_empty_root_returns_only_root(self, tmp_path):
        """generate_bindings with an empty projects root should return only the root binding."""
        mock_logger = MagicMock()
        gen = ProjectBindingGenerator(tmp_path, root_sequence="w", logger=mock_logger)
        result = gen.generate_bindings()
        assert len(result) == 1

    def test_generate_bindings_no_root_sequence(self, temp_projects_root):
        """generate_bindings should skip the root binding when no root_sequence is set."""
        mock_logger = MagicMock()
        gen = ProjectBindingGenerator(temp_projects_root, root_sequence=None, logger=mock_logger)
        result = gen.generate_bindings()
        assert all(b.sequence != "" for b in result)

    def test_generate_bindings_nonexistent_root(self):
        """generate_bindings should return empty list when projects root does not exist."""
        mock_logger = MagicMock()
        gen = ProjectBindingGenerator(Path("/nonexistent/path"), root_sequence="w", logger=mock_logger)
        result = gen.generate_bindings()
        assert result == []

    def test_generate_bindings_with_existing_bindings(self, generator):
        """generate_bindings should skip paths already present in existing bindings."""
        existing = [
            HotkeyBinding(sequence="a", action="change_directory", description="Existing", path=str(generator.projects_root / "my_project")),
        ]
        result = generator.generate_bindings(existing_bindings=existing)
        my_proj_bindings = [b for b in result if Path(b.path).name == "my_project"]
        assert len(my_proj_bindings) == 0

    def test_generate_bindings_respects_reserved_sequences(self, generator):
        """generate_bindings should not reuse sequences already reserved."""
        existing = [HotkeyBinding(sequence="mp", action="change_directory", description="Reserved")]
        result = generator.generate_bindings(existing_bindings=existing)
        mp_bindings = [b for b in result if b.sequence == "mp"]
        assert len(mp_bindings) == 0

    # ── _build_generation_state ────────────────────────────────────────

    def test_build_generation_state_empty(self, generator):
        """_build_generation_state should return a state with empty collections when no bindings given."""
        state = generator._build_generation_state(None)
        assert isinstance(state, BindingGenerationState)
        assert state.bindings == []
        assert state.reserved_sequences == set()
        assert state.existing_paths == set()

    def test_build_generation_state_from_bindings(self, generator):
        """_build_generation_state should extract sequences and paths from existing bindings."""
        binding = HotkeyBinding(sequence="ab", action="change_directory", description="Test", path="/tmp/foo")
        state = generator._build_generation_state([binding])
        assert "ab" in state.reserved_sequences
        assert Path("/tmp/foo").resolve() in state.existing_paths

    # ── _projects_root_available ───────────────────────────────────────

    def test_projects_root_available_true(self, generator):
        """_projects_root_available should return True when root exists."""
        assert generator._projects_root_available() is True

    def test_projects_root_available_false(self):
        """_projects_root_available should return False and print warning when root missing."""
        mock_logger = MagicMock()
        gen = ProjectBindingGenerator(Path("/nonexistent"), root_sequence="w", logger=mock_logger)
        assert gen._projects_root_available() is False

    # ── _iter_project_directories ──────────────────────────────────────

    def test_iter_project_directories_sorted(self, generator):
        """_iter_project_directories should return directories sorted by name (case-insensitive)."""
        dirs = generator._iter_project_directories()
        names = [d.name for d in dirs]
        assert names == sorted(names, key=str.lower)

    def test_iter_project_directories_excludes_hidden(self, generator):
        """_iter_project_directories should exclude hidden directories."""
        (generator.projects_root / ".hidden").mkdir()
        dirs = generator._iter_project_directories()
        names = [d.name for d in dirs]
        assert ".hidden" not in names

    def test_iter_project_directories_excludes_files(self, generator):
        """_iter_project_directories should exclude files."""
        (generator.projects_root / "somefile.txt").touch()
        for d in generator._iter_project_directories():
            assert d.is_dir()

    # ── _build_root_binding ────────────────────────────────────────────

    def test_build_root_binding_no_sequence(self, generator):
        """_build_root_binding should return None when root_sequence is empty."""
        gen = ProjectBindingGenerator(generator.projects_root, root_sequence="", logger=MagicMock())
        result = gen._build_root_binding(set(), set())
        assert result is None

    def test_build_root_binding_path_conflict(self, generator):
        """_build_root_binding should return None when path already exists."""
        existing_paths = {generator.projects_root.resolve()}
        result = generator._build_root_binding(set(), existing_paths)
        assert result is None

    def test_build_root_binding_sequence_conflict(self, generator):
        """_build_root_binding should return None on sequence prefix conflict."""
        reserved = {"w"}  # exact match counts as conflict
        result = generator._build_root_binding(reserved, set())
        assert result is None

    def test_build_root_binding_success(self, generator):
        """_build_root_binding should create a valid root binding when all clear."""
        result = generator._build_root_binding(set(), set())
        assert result is not None
        assert result.sequence == "w"
        assert result.action == "change_directory"
        assert result.description == "Open projects directory"

    # ── _build_project_binding ─────────────────────────────────────────

    def test_build_project_binding_existing_path(self, generator):
        """_build_project_binding should return None for already-existing paths."""
        state = BindingGenerationState(
            bindings=[],
            reserved_sequences=set(),
            existing_paths={Path(generator.projects_root / "my_project").resolve()},
        )
        path = generator.projects_root / "my_project"
        result = generator._build_project_binding(path, state)
        assert result is None

    def test_build_project_binding_success(self, generator):
        """_build_project_binding should create a valid binding for a new project."""
        state = BindingGenerationState(bindings=[], reserved_sequences=set(), existing_paths=set())
        path = generator.projects_root / "another-project"
        result = generator._build_project_binding(path, state)
        assert result is not None
        assert result.action == "change_directory"
        assert result.path == str(path.resolve())

    # ── _register_binding ──────────────────────────────────────────────

    def test_register_binding_adds_sequence(self, generator):
        """_register_binding should add the binding's sequence to reserved_sequences."""
        state = BindingGenerationState(bindings=[], reserved_sequences=set(), existing_paths=set())
        binding = HotkeyBinding(sequence="ab", action="change_directory", description="Test")
        generator._register_binding(binding, state)
        assert "ab" in state.reserved_sequences

    def test_register_binding_adds_path(self, generator):
        """_register_binding should add the binding's path to existing_paths."""
        state = BindingGenerationState(bindings=[], reserved_sequences=set(), existing_paths=set())
        binding = HotkeyBinding(sequence="a", action="change_directory", description="Test", path="/tmp/foo")
        generator._register_binding(binding, state)
        assert Path("/tmp/foo").resolve() in state.existing_paths

    # ── _format_description ────────────────────────────────────────────

    def test_format_description_simple(self):
        """_format_description should capitalize tokens and join with spaces."""
        mock_logger = MagicMock()
        gen = ProjectBindingGenerator(Path("/tmp"), root_sequence="w", logger=mock_logger)
        result = gen._format_description("my-project")
        assert result == "Open My Project project"

    def test_format_description_empty_tokens(self):
        """_format_description should return original name when no tokens."""
        mock_logger = MagicMock()
        gen = ProjectBindingGenerator(Path("/tmp"), root_sequence="w", logger=mock_logger)
        result = gen._format_description("...")
        assert result == "..."

    # ── BindingGenerationState dataclass ───────────────────────────────

    def test_binding_generation_state_creation(self):
        """BindingGenerationState should be creatable with all fields."""
        state = BindingGenerationState(
            bindings=[],
            reserved_sequences={"a"},
            existing_paths={Path("/tmp")},
        )
        assert state.bindings == []
        assert "a" in state.reserved_sequences
        assert Path("/tmp") in state.existing_paths


class TestSequenceGenerator:
    """Test suite for the SequenceGenerator class."""

    @pytest.fixture
    def generator(self):
        """Create a SequenceGenerator with mocked logger."""
        mock_logger = MagicMock()
        return SequenceGenerator(logger=mock_logger)

    # ── generate_sequence ──────────────────────────────────────────────

    def test_generate_sequence_simple_name(self, generator):
        """generate_sequence should produce a sequence from a simple directory name."""
        result = generator.generate_sequence("myproject", set())
        assert result is not None
        assert len(result) >= 1

    def test_generate_sequence_with_conflict(self, generator):
        """generate_sequence should find an alternative when the primary sequence conflicts."""
        reserved = {"mp"}  # blocks "mp" but allows "my"
        result = generator.generate_sequence("myproject", reserved)
        assert result is not None
        assert result != "m"

    def test_generate_sequence_empty_name(self, generator):
        """generate_sequence should return None for an empty name."""
        result = generator.generate_sequence("", set())
        assert result is None

    # ── candidate_sequences ────────────────────────────────────────────

    def test_candidate_sequences_prefers_base(self, generator):
        """candidate_sequences should list the base sequence first."""
        candidates = generator.candidate_sequences("ab", "abcdef")
        assert candidates[0] == "ab"

    def test_candidate_sequences_includes_length_extensions(self, generator):
        """candidate_sequences should include progressively longer slug prefixes."""
        candidates = generator.candidate_sequences("a", "abcdef")
        assert "ab" in candidates
        assert "abc" in candidates

    def test_candidate_sequences_includes_suffixes(self, generator):
        """candidate_sequences should include numbered suffix fallbacks."""
        candidates = generator.candidate_sequences("ab", "abcdef")
        assert "ab2" in candidates

    # ── has_prefix_conflict ────────────────────────────────────────────

    def test_has_prefix_conflict_exact_match(self, generator):
        """has_prefix_conflict should return True for exact sequence match."""
        assert generator.has_prefix_conflict("ab", {"ab"}) is True

    def test_has_prefix_conflict_candidate_is_prefix(self, generator):
        """has_prefix_conflict should return True when candidate is a prefix of reserved."""
        assert generator.has_prefix_conflict("a", {"ab"}) is True

    def test_has_prefix_conflict_reserved_is_prefix(self, generator):
        """has_prefix_conflict should return True when reserved is a prefix of candidate."""
        assert generator.has_prefix_conflict("abc", {"ab"}) is True

    def test_has_prefix_conflict_no_conflict(self, generator):
        """has_prefix_conflict should return False when there is no overlap."""
        assert generator.has_prefix_conflict("xy", {"ab"}) is False

    # ── tokenize_name ──────────────────────────────────────────────────

    def test_tokenize_name_simple(self, generator):
        """tokenize_name should split on non-alphanumeric characters."""
        result = generator.tokenize_name("my-project_v2")
        assert result == ["my", "project", "v2"]

    def test_tokenize_name_empty(self, generator):
        """tokenize_name should return empty list for non-alphanumeric input."""
        result = generator.tokenize_name("...")
        assert result == []

    def test_tokenize_name_lowercase(self, generator):
        """tokenize_name should return lowercase tokens."""
        result = generator.tokenize_name("MyProject")
        assert all(t == t.lower() for t in result)

    # ── initial_sequence ───────────────────────────────────────────────

    def test_initial_sequence_single_token_long(self, generator):
        """initial_sequence should take first 2 chars of a single long token."""
        result = generator.initial_sequence(["myproject"])
        assert result == "my"

    def test_initial_sequence_single_token_short(self, generator):
        """initial_sequence should return the full token when it is 1 char."""
        result = generator.initial_sequence(["a"])
        assert result == "a"

    def test_initial_sequence_multiple_tokens(self, generator):
        """initial_sequence should take first char of each token."""
        result = generator.initial_sequence(["my", "project"])
        assert result == "mp"
