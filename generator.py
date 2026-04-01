"""Generate CodeTour steps using the Gemini API."""

import json
import os
import re
from dataclasses import dataclass

import google.generativeai as genai

from .analyzer import CodebaseSummary

TOUR_TYPES = {
    "architecture": {
        "name": "Architecture Overview",
        "instruction": (
            "Create a tour that walks a new developer through the high-level architecture "
            "of this project. Start with the entry point, then cover core modules, data flow, "
            "and key abstractions. The goal is for someone to understand HOW the project is "
            "structured and WHY after completing the tour."
        ),
    },
    "onboarding": {
        "name": "Developer Onboarding",
        "instruction": (
            "Create a tour for a new team member joining this project. Cover: how to run it, "
            "project structure, where to find things, key patterns/conventions used, and the "
            "most important files they'll work with. Be practical and welcoming."
        ),
    },
    "data-flow": {
        "name": "Data Flow",
        "instruction": (
            "Create a tour that traces how data flows through the application — from input "
            "(API request, user action, event) through processing layers to storage/output. "
            "Focus on the main happy path."
        ),
    },
}

PLAN_PROMPT_TEMPLATE = """\
You are a senior developer creating a VS Code CodeTour for a codebase.

{tour_instruction}

Here is the codebase summary:

{codebase_summary}

Based on this information, plan a tour with 6-15 steps. For each step, specify:
1. The file path (must be an actual file from the summary)
2. The approximate line number to highlight (pick a meaningful line — a function definition, class declaration, important statement, or config entry)
3. A one-sentence summary of what this step teaches

Respond ONLY with a JSON array. No markdown, no explanation. Example format:
[
  {{"file": "src/main.py", "line": 1, "summary": "This is the application entry point"}},
  {{"file": "src/routes.py", "line": 15, "summary": "Routes map URLs to handler functions"}}
]
"""

STEP_PROMPT_TEMPLATE = """\
You are writing a step in a VS Code CodeTour. Write a clear, helpful description for this tour step.

Tour: {tour_title}
Tour type: {tour_type}
Step {step_num} of {total_steps}.
Previous step summary: {prev_summary}

File: {file_path}
Target line: {target_line}
Step summary: {step_summary}

Here is the file content:
```
{file_content}
```

Write a tour step description (2-5 sentences) that:
- Explains what this code does and why it matters
- Connects to the previous step if applicable
- Uses clear, jargon-appropriate language (assume the reader is a developer)
- Points out any patterns, conventions, or important details

Respond with ONLY the description text. No markdown formatting, no prefix.
"""


@dataclass
class TourStep:
    """A single step in a CodeTour."""

    file: str
    line: int
    description: str
    title: str = ""


@dataclass
class Tour:
    """A complete CodeTour."""

    title: str
    steps: list[TourStep]

    def to_codetour_json(self) -> dict:
        """Convert to VS Code CodeTour JSON format."""
        return {
            "$schema": "https://aka.ms/codetour-schema",
            "title": self.title,
            "steps": [
                {
                    "file": step.file,
                    "line": step.line,
                    "description": step.description,
                    **({"title": step.title} if step.title else {}),
                }
                for step in self.steps
            ],
        }


def _parse_json_response(text: str) -> list[dict]:
    """Extract a JSON array from an LLM response, handling common quirks."""
    # Strip markdown code fences if present
    text = re.sub(r"^```(?:json)?\s*", "", text.strip())
    text = re.sub(r"\s*```$", "", text.strip())
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Try to find a JSON array in the text
        match = re.search(r"\[.*\]", text, re.DOTALL)
        if match:
            return json.loads(match.group())
        raise ValueError(f"Could not parse JSON from LLM response:\n{text[:500]}")


def _read_file_content(root: str, path: str) -> str:
    """Read file content with line numbers."""
    abs_path = os.path.join(root, path)
    try:
        with open(abs_path, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()
        # Add line numbers
        numbered = []
        for i, line in enumerate(lines, 1):
            numbered.append(f"{i:4d} | {line.rstrip()}")
        return "\n".join(numbered)
    except OSError:
        return "(file not readable)"


def _get_total_lines(root: str, path: str) -> int:
    """Get total line count of a file."""
    abs_path = os.path.join(root, path)
    try:
        with open(abs_path, "r", encoding="utf-8", errors="ignore") as f:
            return sum(1 for _ in f)
    except OSError:
        return 1


class TourGenerator:
    """Generates CodeTour files using the Gemini API."""

    def __init__(self, api_key: str, model: str = "gemini-2.0-flash"):
        genai.configure(api_key=api_key)
        self.model = genai.GenerativeModel(model)

    def plan_tour(self, summary: CodebaseSummary, tour_type: str = "architecture") -> list[dict]:
        """
        Ask the LLM to plan the tour steps (files + lines + summaries).

        Returns a list of dicts with keys: file, line, summary
        """
        tour_info = TOUR_TYPES.get(tour_type, TOUR_TYPES["architecture"])
        prompt = PLAN_PROMPT_TEMPLATE.format(
            tour_instruction=tour_info["instruction"],
            codebase_summary=summary.to_prompt_text(),
        )

        response = self.model.generate_content(prompt)
        return _parse_json_response(response.text)

    def generate_step_description(
        self,
        root: str,
        step_plan: dict,
        tour_title: str,
        tour_type: str,
        step_num: int,
        total_steps: int,
        prev_summary: str,
    ) -> str:
        """Generate a detailed description for a single tour step."""
        file_content = _read_file_content(root, step_plan["file"])

        prompt = STEP_PROMPT_TEMPLATE.format(
            tour_title=tour_title,
            tour_type=tour_type,
            step_num=step_num,
            total_steps=total_steps,
            prev_summary=prev_summary or "(this is the first step)",
            file_path=step_plan["file"],
            target_line=step_plan["line"],
            step_summary=step_plan["summary"],
            file_content=file_content,
        )

        response = self.model.generate_content(prompt)
        return response.text.strip()

    def generate_tour(
        self,
        root: str,
        summary: CodebaseSummary,
        tour_type: str = "architecture",
        verbose: bool = False,
    ) -> Tour:
        """
        Full pipeline: plan the tour, then generate descriptions for each step.

        Args:
            root: Project root path.
            summary: The codebase summary.
            tour_type: One of 'architecture', 'onboarding', 'data-flow'.
            verbose: Print progress to stderr.

        Returns:
            A complete Tour object.
        """
        import sys

        tour_info = TOUR_TYPES.get(tour_type, TOUR_TYPES["architecture"])
        tour_title = f"{summary.project_name} — {tour_info['name']}"

        # Phase 1: Plan
        if verbose:
            print(f"  Planning tour steps...", file=sys.stderr)

        plan = self.plan_tour(summary, tour_type)

        if verbose:
            print(f"  Planned {len(plan)} steps.", file=sys.stderr)

        # Validate that planned files actually exist
        valid_plan = []
        for step in plan:
            abs_path = os.path.join(root, step["file"])
            if os.path.isfile(abs_path):
                # Clamp line number to valid range
                total_lines = _get_total_lines(root, step["file"])
                step["line"] = max(1, min(step.get("line", 1), total_lines))
                valid_plan.append(step)
            elif verbose:
                print(f"  ⚠ Skipping non-existent file: {step['file']}", file=sys.stderr)

        if not valid_plan:
            raise RuntimeError("No valid files in the tour plan. Is the codebase summary accurate?")

        # Phase 2: Generate descriptions
        steps = []
        prev_summary = ""
        for i, step_plan in enumerate(valid_plan, 1):
            if verbose:
                print(f"  Generating step {i}/{len(valid_plan)}: {step_plan['file']}...", file=sys.stderr)

            description = self.generate_step_description(
                root=root,
                step_plan=step_plan,
                tour_title=tour_title,
                tour_type=tour_type,
                step_num=i,
                total_steps=len(valid_plan),
                prev_summary=prev_summary,
            )

            steps.append(
                TourStep(
                    file=step_plan["file"],
                    line=step_plan["line"],
                    description=description,
                    title=step_plan.get("summary", ""),
                )
            )

            prev_summary = step_plan["summary"]

        return Tour(title=tour_title, steps=steps)
