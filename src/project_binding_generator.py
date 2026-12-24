"""Generate change_directory bindings for every project under a root folder.

This module provides ProjectBindingGenerator which scans a projects root directory
and creates hotkey bindings for each subdirectory. It delegates sequence generation
to the SequenceGenerator module to maintain single responsibility.

Modules:
    - sequence_generator: Unique, prefix-safe hotkey sequence generation.
"""

from pathlib import Path

from .base_component import BaseComponent
from .hotkey_binding import HotkeyBinding
from .sequence_generator import SequenceGenerator
from .service_console import show_message


class BindingGenerationState:
    """Tracks state needed while generating project bindings.

    Attributes:
        bindings: List of already-generated or existing HotkeyBindings.
        reserved_sequences: Set of sequences that must not be reused.
        existing_paths: Set of resolved paths that already have bindings.
    """

    def __init__(self, bindings: list[HotkeyBinding], reserved_sequences: set[str], existing_paths: set[Path]):
        """
        Initialize the generation state.

        Args:
            bindings: List of HotkeyBindings to track.
            reserved_sequences: Set of sequences that are already in use.
            existing_paths: Set of resolved paths that already have bindings.
        """
        self.bindings = bindings
        self.reserved_sequences = reserved_sequences
        self.existing_paths = existing_paths


class ProjectBindingGenerator(BaseComponent):
    """Creates hotkey bindings by scanning a projects root directory.

    Scans the configured projects_root for subdirectories and generates
    change_directory bindings with unique, prefix-safe sequences.

    Attributes:
        projects_root: Directory containing individual project folders.
        root_sequence: Sequence used for the root projects directory itself.
        sequence_generator: Delegate for generating unique key sequences.
    """

    def __init__(self, projects_root: Path, root_sequence: str = "w", logger=None):
        """
        Initialize the generator with a projects root path.

        Args:
            projects_root: Directory containing individual project folders.
            root_sequence: Sequence used for the root projects directory itself.
            logger: Debug logger instance used for entry logs.
        """
        self.projects_root = projects_root
        self.root_sequence = (root_sequence or "").lower()
        self.sequence_generator = SequenceGenerator(logger=logger)
        super().__init__(logger)
        self.log_entry(
            "project_binding_generator.py_ProjectBindingGenerator.__init__",
            projects_root=str(projects_root),
            root_sequence=self.root_sequence,
        )

    def generate_bindings(
        self, existing_bindings: list[HotkeyBinding] | None = None
    ) -> list[HotkeyBinding]:
        """Discover project folders and build bindings for each one.

        Args:
            existing_bindings: Bindings already defined in configuration.

        Returns:
            List of generated HotkeyBindings, or empty list if root is unavailable.
        """
        state = self._build_generation_state(existing_bindings)
        self.log_entry(
            "project_binding_generator.py_generate_bindings",
            existing_bindings_count=len(state.bindings),
            reserved_sequences_count=len(state.reserved_sequences),
            projects_root_exists=self.projects_root.exists(),
        )

        if not self._projects_root_available():
            return []

        generated = self._generate_project_bindings(state)
        self.log_entry(
            "project_binding_generator.py_generate_bindings_complete",
            generated_count=len(generated),
        )
        return generated

    def _build_generation_state(
        self, existing_bindings: list[HotkeyBinding] | None
    ) -> BindingGenerationState:
        """Normalize existing bindings into a generation state object.

        Args:
            existing_bindings: Already-configured bindings whose sequences and
                paths must be preserved, or ``None`` for an empty baseline.

        Returns:
            A :class:`BindingGenerationState` seeded with the reserved sequences
            and resolved paths from the existing bindings.
        """
        bindings = existing_bindings or []
        reserved_sequences = {b.sequence for b in bindings if b.sequence}
        existing_paths = {Path(b.path).resolve() for b in bindings if getattr(b, "path", None)}
        self.log_entry(
            "project_binding_generator.py__build_generation_state",
            bindings_count=len(bindings),
            reserved_sequences_count=len(reserved_sequences),
            existing_paths_count=len(existing_paths),
        )
        return BindingGenerationState(
            bindings=bindings,
            reserved_sequences=reserved_sequences,
            existing_paths=existing_paths,
        )

    def _projects_root_available(self) -> bool:
        """Return True when the configured projects root exists."""
        exists = self.projects_root.exists()
        self.log_entry(
            "project_binding_generator.py__projects_root_available",
            projects_root=str(self.projects_root),
            exists=exists,
        )
        if not exists:
            show_message(
                f"Warning: Projects root {self.projects_root} does not exist. "
                "Skipping auto-generated bindings."
            )
        return exists

    def _generate_project_bindings(
        self, state: BindingGenerationState
    ) -> list[HotkeyBinding]:
        """Generate new bindings for the projects root and child directories.

        Args:
            state: The mutable generation state tracking reserved sequences and
                existing paths; updated as new bindings are registered.

        Returns:
            The newly generated bindings for the root and each project directory.
        """
        self.log_entry(
            "project_binding_generator.py__generate_project_bindings",
            existing_paths_count=len(state.existing_paths),
        )
        generated: list[HotkeyBinding] = []
        root_binding = self._build_root_binding(state.reserved_sequences, state.existing_paths)
        if root_binding:
            generated.append(root_binding)
            self._register_binding(root_binding, state)

        for path in self._iter_project_directories():
            binding = self._build_project_binding(path, state)
            if not binding:
                continue
            generated.append(binding)
            self._register_binding(binding, state)
        return generated

    def _iter_project_directories(self) -> list[Path]:
        """Return sorted project directories under the root path."""
        self.log_entry(
            "project_binding_generator.py__iter_project_directories",
            projects_root=str(self.projects_root),
        )
        directories = []
        for path in sorted(self.projects_root.iterdir(), key=lambda item: item.name.lower()):
            if not path.is_dir():
                continue
            if path.name.startswith("."):
                continue
            directories.append(path)
        return directories

    def _build_project_binding(
        self, path: Path, state: BindingGenerationState
    ) -> HotkeyBinding | None:
        """Create a binding for a single project directory when possible.

        Args:
            path: The project directory to build a binding for.
            state: The generation state used to avoid duplicate paths and
                sequences.

        Returns:
            A new :class:`HotkeyBinding` for the directory, or ``None`` when it
            is already bound or no unique sequence can be generated.
        """
        resolved_path = path.resolve()
        self.log_entry(
            "project_binding_generator.py__build_project_binding",
            project_name=path.name,
            resolved_path=str(resolved_path),
        )
        if resolved_path in state.existing_paths:
            return None

        sequence = self.sequence_generator.generate_sequence(path.name, state.reserved_sequences)
        if not sequence:
            show_message(
                f"Warning: Could not generate unique sequence for project {path.name}."
            )
            return None

        return HotkeyBinding(
            sequence=sequence,
            action="change_directory",
            description=self._format_description(path.name),
            path=str(resolved_path),
            project_name=path.name,
        )

    def _register_binding(
        self, binding: HotkeyBinding, state: BindingGenerationState
    ) -> None:
        """Register a generated binding so sequences and paths remain unique.

        Args:
            binding: The newly generated binding to record.
            state: The generation state updated with the binding's sequence and
                resolved path.
        """
        self.log_entry(
            "project_binding_generator.py__register_binding",
            binding_sequence=binding.sequence,
            binding_path=binding.path,
        )
        if binding.sequence:
            state.reserved_sequences.add(binding.sequence)
        if binding.path:
            state.existing_paths.add(Path(binding.path).resolve())

    def _build_root_binding(
        self, reserved_sequences: set[str], existing_paths: set[Path]
    ) -> HotkeyBinding | None:
        """Create a binding pointing at the projects root when it does not already exist.

        Args:
            reserved_sequences: Sequences already in use, checked for prefix conflicts.
            existing_paths: Resolved paths already bound, used to avoid duplicates.

        Returns:
            A root :class:`HotkeyBinding`, or ``None`` when no root sequence is
            configured, the path is already bound, or the sequence conflicts.
        """
        self.log_entry(
            "project_binding_generator.py__build_root_binding",
            root_sequence=self.root_sequence,
        )
        if not self.root_sequence:
            return None

        root_path = self.projects_root.resolve()
        if root_path in existing_paths:
            return None
        if self.sequence_generator.has_prefix_conflict(self.root_sequence, reserved_sequences):
            show_message(
                f"Warning: Skipping root binding for {root_path} due to "
                f"sequence conflict on '{self.root_sequence}'."
            )
            return None

        return HotkeyBinding(
            sequence=self.root_sequence,
            action="change_directory",
            description="Open projects directory",
            path=str(root_path),
            project_name=self.projects_root.name,
        )

    def _format_description(self, name: str) -> str:
        """Format a human-friendly description from the directory name.

        Args:
            name: The raw directory name to format.

        Returns:
            A capitalized, space-separated description string.
        """
        self.log_entry("project_binding_generator.py__format_description", name=name)
        tokens = self.sequence_generator.tokenize_name(name)
        if not tokens:
            return name
        project_name = " ".join(token.capitalize() for token in tokens)
        return f"Open {project_name} project"
