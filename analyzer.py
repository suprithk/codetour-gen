"""Analyze and rank discovered files to prepare a codebase summary for the LLM."""

import os
from dataclasses import dataclass

from .discovery import ProjectMap, SourceFile


@dataclass
class FileSummary:
    """A compact summary of a file for the LLM."""

    path: str
    language: str
    role: str  # "entry_point", "config", "source", "readme"
    importance: float  # 0.0 - 1.0
    preview: str  # First N lines of the file


@dataclass
class CodebaseSummary:
    """Everything the LLM needs to plan a tour."""

    project_name: str
    primary_language: str
    languages: dict[str, int]
    directory_tree: str
    readme_snippet: str
    file_summaries: list[FileSummary]
    total_files: int

    def to_prompt_text(self) -> str:
        """Serialize into a text block suitable for an LLM prompt."""
        lines = [
            f"# Project: {self.project_name}",
            f"Primary language: {self.primary_language}",
            f"Languages: {', '.join(f'{k} ({v} files)' for k, v in sorted(self.languages.items(), key=lambda x: -x[1]))}",
            f"Total source/config files: {self.total_files}",
            "",
            "## Directory Structure",
            self.directory_tree,
            "",
        ]

        if self.readme_snippet:
            lines += [
                "## README (excerpt)",
                self.readme_snippet[:2000],
                "",
            ]

        lines.append("## Key Files (ranked by importance)")
        for fs in self.file_summaries:
            lines.append(f"\n### {fs.path}  [role={fs.role}, lang={fs.language}, importance={fs.importance:.2f}]")
            lines.append("```")
            lines.append(fs.preview)
            lines.append("```")

        return "\n".join(lines)


def _score_file(sf: SourceFile, project: ProjectMap) -> float:
    """Assign an importance score to a file (0.0 - 1.0)."""
    score = 0.0

    # Entry points are very important
    if sf.is_entry_point:
        score += 0.4

    # Config files are important for understanding the project
    if sf.is_config:
        score += 0.3

    # README is very important
    if sf.is_readme:
        score += 0.5

    # Files in the root or src/ directory tend to be more important
    depth = sf.path.count(os.sep)
    if depth == 0:
        score += 0.15
    elif depth == 1:
        score += 0.1

    # Prefer files in the project's primary language
    if sf.language == project.primary_language:
        score += 0.05

    # Moderate-sized files tend to be more interesting than tiny or huge ones
    if 500 < sf.size < 10000:
        score += 0.1
    elif 100 < sf.size <= 500:
        score += 0.05

    # Files with common important names
    basename = os.path.basename(sf.path).lower()
    important_patterns = [
        "route", "router", "handler", "controller", "service",
        "model", "schema", "middleware", "config", "util", "helper",
        "api", "auth", "database", "db", "migration",
    ]
    for pattern in important_patterns:
        if pattern in basename:
            score += 0.15
            break

    return min(score, 1.0)


def _read_preview(root: str, path: str, max_lines: int = 60) -> str:
    """Read the first N lines of a file."""
    abs_path = os.path.join(root, path)
    try:
        with open(abs_path, "r", encoding="utf-8", errors="ignore") as f:
            lines = []
            for i, line in enumerate(f):
                if i >= max_lines:
                    lines.append(f"... ({_count_total_lines(abs_path) - max_lines} more lines)")
                    break
                lines.append(line.rstrip())
            return "\n".join(lines)
    except OSError:
        return "(unable to read file)"


def _count_total_lines(filepath: str) -> int:
    """Count total lines in a file."""
    try:
        with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
            return sum(1 for _ in f)
    except OSError:
        return 0


def analyze(project: ProjectMap, max_files: int = 30) -> CodebaseSummary:
    """
    Analyze the project map and produce a compact summary for the LLM.

    Args:
        project: The discovered project map.
        max_files: Maximum number of files to include in the summary
                   (keeps LLM context manageable).

    Returns:
        A CodebaseSummary ready to be serialized into a prompt.
    """
    # Score and rank all files
    scored: list[tuple[SourceFile, float]] = []
    for sf in project.files:
        score = _score_file(sf, project)
        scored.append((sf, score))

    scored.sort(key=lambda x: -x[1])

    # Take top N files
    top_files = scored[:max_files]

    # Build file summaries with previews
    summaries = []
    for sf, score in top_files:
        if sf.is_readme:
            role = "readme"
        elif sf.is_entry_point:
            role = "entry_point"
        elif sf.is_config:
            role = "config"
        else:
            role = "source"

        preview = _read_preview(project.root, sf.path)

        summaries.append(
            FileSummary(
                path=sf.path,
                language=sf.language or "config",
                role=role,
                importance=score,
                preview=preview,
            )
        )

    project_name = os.path.basename(project.root)

    return CodebaseSummary(
        project_name=project_name,
        primary_language=project.primary_language or "unknown",
        languages=project.languages,
        directory_tree=project.directory_tree,
        readme_snippet=project.readme_content or "",
        file_summaries=summaries,
        total_files=len(project.files),
    )
