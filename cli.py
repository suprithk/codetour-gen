"""CLI entry point for codetour-gen."""

import json
import os
import sys

import click

from .analyzer import analyze
from .discovery import discover
from .generator import TOUR_TYPES, TourGenerator


@click.command()
@click.argument("project_path", type=click.Path(exists=True, file_okay=False))
@click.option(
    "--type",
    "tour_type",
    type=click.Choice(list(TOUR_TYPES.keys())),
    default="architecture",
    help="Type of tour to generate.",
)
@click.option(
    "--output",
    "output_dir",
    type=click.Path(),
    default=None,
    help="Output directory for .tour files. Defaults to <project>/.tours/",
)
@click.option(
    "--model",
    default="gemini-2.0-flash",
    help="Gemini model to use.",
)
@click.option(
    "--api-key",
    envvar="GEMINI_API_KEY",
    help="Gemini API key. Can also be set via GEMINI_API_KEY env var.",
)
@click.option(
    "--max-files",
    default=30,
    help="Maximum number of files to include in codebase summary.",
)
@click.option(
    "--plan-only",
    is_flag=True,
    help="Only output the tour plan (no step descriptions).",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show codebase summary without calling the LLM.",
)
@click.option(
    "-v", "--verbose",
    is_flag=True,
    help="Print progress to stderr.",
)
def main(
    project_path: str,
    tour_type: str,
    output_dir: str | None,
    model: str,
    api_key: str | None,
    max_files: int,
    plan_only: bool,
    dry_run: bool,
    verbose: bool,
):
    """Generate a VS Code CodeTour from a codebase.

    PROJECT_PATH is the root directory of the project to tour.

    Examples:

        codetour-gen ./my-project

        codetour-gen ./my-project --type onboarding

        codetour-gen ./my-project --type data-flow --model gemini-2.5-pro
    """
    project_path = os.path.abspath(project_path)

    # --- Phase 1: Discover ---
    if verbose:
        click.echo("📂 Discovering files...", err=True)

    project = discover(project_path)

    if not project.files:
        click.echo("❌ No source files found. Is this the right directory?", err=True)
        sys.exit(1)

    if verbose:
        click.echo(
            f"   Found {len(project.files)} files "
            f"({', '.join(f'{k}: {v}' for k, v in project.languages.items())})",
            err=True,
        )

    # --- Phase 2: Analyze ---
    if verbose:
        click.echo("🔍 Analyzing codebase...", err=True)

    summary = analyze(project, max_files=max_files)

    if dry_run:
        click.echo("\n--- Codebase Summary (dry run) ---\n")
        click.echo(summary.to_prompt_text())
        click.echo(f"\nEntry points: {[f.path for f in project.entry_points]}")
        click.echo(f"Config files: {[f.path for f in project.config_files]}")
        return

    # --- Phase 3: Generate ---
    if not api_key:
        click.echo(
            "❌ No API key provided. Set GEMINI_API_KEY env var or use --api-key.",
            err=True,
        )
        sys.exit(1)

    if verbose:
        click.echo(f"🤖 Generating '{tour_type}' tour with {model}...", err=True)

    generator = TourGenerator(api_key=api_key, model=model)

    if plan_only:
        plan = generator.plan_tour(summary, tour_type)
        click.echo(json.dumps(plan, indent=2))
        return

    tour = generator.generate_tour(
        root=project_path,
        summary=summary,
        tour_type=tour_type,
        verbose=verbose,
    )

    # --- Phase 4: Write output ---
    if output_dir is None:
        output_dir = os.path.join(project_path, ".tours")

    os.makedirs(output_dir, exist_ok=True)

    # Sanitize filename
    safe_name = tour_type.replace(" ", "-").lower()
    tour_file = os.path.join(output_dir, f"{safe_name}.tour")

    tour_json = tour.to_codetour_json()
    with open(tour_file, "w", encoding="utf-8") as f:
        json.dump(tour_json, f, indent=2, ensure_ascii=False)

    if verbose:
        click.echo(f"\n✅ Tour written to {tour_file}", err=True)
        click.echo(f"   {len(tour.steps)} steps covering:", err=True)
        for step in tour.steps:
            click.echo(f"   • {step.file}:{step.line} — {step.title}", err=True)
    else:
        click.echo(tour_file)


def cli():
    """Entry point wrapper."""
    main()


if __name__ == "__main__":
    cli()
