"""Discover and catalog source files in a codebase."""

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import pathspec

# Map file extensions to language names
LANGUAGE_MAP = {
    ".py": "python",
    ".js": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".jsx": "javascript",
    ".java": "java",
    ".go": "go",
    ".rs": "rust",
    ".rb": "ruby",
    ".php": "php",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".swift": "swift",
    ".kt": "kotlin",
    ".scala": "scala",
    ".lua": "lua",
    ".sh": "shell",
    ".bash": "shell",
    ".zsh": "shell",
    ".r": "r",
    ".R": "r",
    ".dart": "dart",
    ".ex": "elixir",
    ".exs": "elixir",
    ".erl": "erlang",
    ".hs": "haskell",
    ".ml": "ocaml",
    ".vue": "vue",
    ".svelte": "svelte",
}

# Config/metadata files worth noting
CONFIG_FILES = {
    "package.json",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "Cargo.toml",
    "go.mod",
    "Gemfile",
    "composer.json",
    "pom.xml",
    "build.gradle",
    "Makefile",
    "CMakeLists.txt",
    "Dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    ".env.example",
    "tsconfig.json",
    "webpack.config.js",
    "vite.config.ts",
    "vite.config.js",
}

# Directories to always skip (even without .gitignore)
ALWAYS_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    "__pycache__",
    ".tox",
    ".mypy_cache",
    ".pytest_cache",
    "venv",
    ".venv",
    "env",
    ".env",
    "dist",
    "build",
    ".next",
    ".nuxt",
    "target",
    "vendor",
    ".terraform",
    ".angular",
}

# Max file size to consider (skip huge generated/vendored files)
MAX_FILE_SIZE = 100_000  # 100KB


@dataclass
class SourceFile:
    """Represents a discovered source file."""

    path: str  # Relative to project root
    language: Optional[str]
    size: int
    is_entry_point: bool = False
    is_config: bool = False
    is_readme: bool = False

    @property
    def filename(self) -> str:
        return os.path.basename(self.path)

    @property
    def directory(self) -> str:
        return os.path.dirname(self.path)


@dataclass
class ProjectMap:
    """A map of the discovered project structure."""

    root: str
    files: list[SourceFile] = field(default_factory=list)
    languages: dict[str, int] = field(default_factory=dict)  # language -> file count
    readme_content: Optional[str] = None
    directory_tree: str = ""

    @property
    def source_files(self) -> list[SourceFile]:
        return [f for f in self.files if f.language is not None]

    @property
    def config_files(self) -> list[SourceFile]:
        return [f for f in self.files if f.is_config]

    @property
    def entry_points(self) -> list[SourceFile]:
        return [f for f in self.files if f.is_entry_point]

    @property
    def primary_language(self) -> Optional[str]:
        if not self.languages:
            return None
        return max(self.languages, key=self.languages.get)


def _load_gitignore(root: str) -> Optional[pathspec.PathSpec]:
    """Load .gitignore patterns from the project root."""
    gitignore_path = os.path.join(root, ".gitignore")
    if not os.path.exists(gitignore_path):
        return None
    with open(gitignore_path, "r", encoding="utf-8", errors="ignore") as f:
        patterns = f.read().splitlines()
    return pathspec.PathSpec.from_lines("gitwildmatch", patterns)


def _detect_language(filepath: str) -> Optional[str]:
    """Detect the programming language from file extension."""
    ext = os.path.splitext(filepath)[1].lower()
    return LANGUAGE_MAP.get(ext)


def _is_entry_point(filepath: str, language: Optional[str]) -> bool:
    """Heuristic: is this file likely an entry point?"""
    basename = os.path.basename(filepath).lower()
    dirparts = filepath.replace("\\", "/").split("/")

    entry_names = {
        "main.py",
        "app.py",
        "manage.py",
        "wsgi.py",
        "asgi.py",
        "index.js",
        "index.ts",
        "main.js",
        "main.ts",
        "app.js",
        "app.ts",
        "server.js",
        "server.ts",
        "main.go",
        "main.rs",
        "lib.rs",
        "main.java",
        "application.java",
        "program.cs",
        "main.c",
        "main.cpp",
        "main.swift",
        "main.kt",
        "main.dart",
    }

    if basename in entry_names:
        return True

    # src/index.* or src/main.* patterns
    if len(dirparts) >= 2 and dirparts[-2] == "src" and basename.startswith(("index.", "main.", "lib.")):
        return True

    return False


def _is_readme(filepath: str) -> bool:
    """Check if a file is a README."""
    basename = os.path.basename(filepath).lower()
    return basename.startswith("readme")


def _build_directory_tree(root: str, files: list[SourceFile], max_depth: int = 3) -> str:
    """Build a compact directory tree string."""
    dirs: dict[str, list[str]] = {}
    for f in files:
        d = f.directory or "."
        if d not in dirs:
            dirs[d] = []
        dirs[d].append(f.filename)

    lines = []
    for d in sorted(dirs.keys()):
        depth = d.count(os.sep) if d != "." else 0
        if depth > max_depth:
            continue
        indent = "  " * depth
        dirname = os.path.basename(d) if d != "." else "."
        file_count = len(dirs[d])
        sample = dirs[d][:5]
        suffix = f" (+{file_count - 5} more)" if file_count > 5 else ""
        lines.append(f"{indent}{dirname}/")
        for fname in sample:
            lines.append(f"{indent}  {fname}")
        if suffix:
            lines.append(f"{indent}  {suffix}")

    return "\n".join(lines)


def discover(root: str) -> ProjectMap:
    """
    Walk the project directory and build a ProjectMap.

    Args:
        root: Absolute path to the project root.

    Returns:
        A ProjectMap with all discovered files and metadata.
    """
    root = os.path.abspath(root)
    gitignore = _load_gitignore(root)
    project = ProjectMap(root=root)
    lang_counts: dict[str, int] = {}

    for dirpath, dirnames, filenames in os.walk(root):
        # Filter out always-skip directories (modifying in place to prevent descent)
        dirnames[:] = [
            d
            for d in dirnames
            if d not in ALWAYS_SKIP_DIRS
        ]

        rel_dir = os.path.relpath(dirpath, root)
        if rel_dir == ".":
            rel_dir = ""

        # Filter by .gitignore
        if gitignore and rel_dir:
            dirnames[:] = [
                d for d in dirnames if not gitignore.match_file(os.path.join(rel_dir, d) + "/")
            ]

        for fname in filenames:
            rel_path = os.path.join(rel_dir, fname) if rel_dir else fname

            # Skip gitignored files
            if gitignore and gitignore.match_file(rel_path):
                continue

            abs_path = os.path.join(dirpath, fname)

            # Skip files that are too large
            try:
                size = os.path.getsize(abs_path)
            except OSError:
                continue
            if size > MAX_FILE_SIZE:
                continue

            language = _detect_language(fname)
            is_config = fname in CONFIG_FILES
            is_entry = _is_entry_point(rel_path, language)
            is_rm = _is_readme(fname)

            # Only include source files, config files, and READMEs
            if language is None and not is_config and not is_rm:
                continue

            sf = SourceFile(
                path=rel_path,
                language=language,
                size=size,
                is_entry_point=is_entry,
                is_config=is_config,
                is_readme=is_rm,
            )
            project.files.append(sf)

            if language:
                lang_counts[language] = lang_counts.get(language, 0) + 1

            # Read README content
            if is_rm and project.readme_content is None:
                try:
                    with open(abs_path, "r", encoding="utf-8", errors="ignore") as f:
                        project.readme_content = f.read()[:5000]  # Cap at 5k chars
                except OSError:
                    pass

    project.languages = lang_counts
    project.directory_tree = _build_directory_tree(root, project.files)
    return project
