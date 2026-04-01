# codetour-gen

Automatically generate [VS Code CodeTour](https://marketplace.visualstudio.com/items?itemName=vscodeTour.codetour) files from any codebase using Google's Gemini API.

The tool scans your project, identifies key files and entry points, then uses an LLM to plan and write a guided tour through your code.

## Install

```bash
pip install -e .
```

## Quick Start

```bash
# Set your Gemini API key
export GEMINI_API_KEY="your-key-here"

# Generate an architecture tour
codetour-gen ./my-project

# Generate an onboarding tour
codetour-gen ./my-project --type onboarding

# See what the tool discovers (no LLM calls)
codetour-gen ./my-project --dry-run -v

# Just get the plan without full descriptions
codetour-gen ./my-project --plan-only
```

## Tour Types

| Type           | Description                                              |
|----------------|----------------------------------------------------------|
| `architecture` | High-level structure, entry points, core modules         |
| `onboarding`   | Practical guide for new team members                     |
| `data-flow`    | Traces data from input through processing to output      |

## How It Works

1. **Discover** — Walks the file tree, respects `.gitignore`, identifies languages
2. **Analyze** — Scores files by importance (entry points, naming patterns, size), reads previews
3. **Plan** — Sends a codebase summary to Gemini, which picks 6-15 tour stops in logical order
4. **Generate** — For each stop, sends the full file to Gemini to write a 2-5 sentence description
5. **Output** — Writes a `.tours/*.tour` JSON file that VS Code picks up automatically

## Options

```
Usage: codetour-gen [OPTIONS] PROJECT_PATH

Options:
  --type [architecture|onboarding|data-flow]
                                  Type of tour to generate.
  --output PATH                   Output directory for .tour files.
  --model TEXT                    Gemini model to use.
  --api-key TEXT                  Gemini API key (or set GEMINI_API_KEY).
  --max-files INTEGER             Max files in codebase summary.
  --plan-only                     Only output the tour plan.
  --dry-run                       Show codebase summary, no LLM calls.
  -v, --verbose                   Print progress to stderr.
  --help                          Show this message and exit.
```

## Output

The tool writes a `.tour` file into `<project>/.tours/` (or your `--output` path). Open the project in VS Code with the CodeTour extension installed and the tour appears automatically.

## Using a Different Model

```bash
# Use Gemini 2.5 Pro for higher quality
codetour-gen ./my-project --model gemini-2.5-pro

# Use Gemini 2.0 Flash (default, faster + cheaper)
codetour-gen ./my-project --model gemini-2.0-flash
```

## Programmatic Usage

```python
from codetour_gen.discovery import discover
from codetour_gen.analyzer import analyze
from codetour_gen.generator import TourGenerator

project = discover("/path/to/project")
summary = analyze(project)

gen = TourGenerator(api_key="your-key", model="gemini-2.0-flash")
tour = gen.generate_tour("/path/to/project", summary, tour_type="architecture")

# Write to file
import json
with open(".tours/architecture.tour", "w") as f:
    json.dump(tour.to_codetour_json(), f, indent=2)
```

## License

MIT
