"""
Prompt management system for paper2slides (Gemini optimized).
"""

import yaml
from pathlib import Path
from typing import Dict, Any
import logging

logger = logging.getLogger(__name__)


class PromptManager:
    def __init__(self, config_path: str = None):
        if config_path is None:
            config_path = Path(__file__).parent / "config.yaml"

        self.config_path = Path(config_path).resolve()
        self.config = self._load_config()

    # ---------------- CONFIG ----------------

    def _load_config(self):
        with self.config_path.open("r", encoding="utf-8") as f:
            config = yaml.safe_load(f)

        logger.info(f"Loaded prompt configuration from {self.config_path}")
        return config

    # ---------------- BASIC ACCESS ----------------

    def get_system_message(self, stage_name: str):
        return self.config["stages"][stage_name]["system"]

    def get_prompt(self, stage_name: str, **kwargs):
        context = {**self.config.get("defaults", {}), **kwargs}
        template = self.config["stages"][stage_name]["template"]
        rendered = template.format(**context)
        return rendered

    # ---------------- GEMINI STRICT MODE ----------------

    def _inject_strict_rules(self, system_message: str):
        strict_rules = """

CRITICAL OUTPUT RULES (MANDATORY):

- Output ONLY valid LaTeX Beamer code.
- DO NOT include explanations.
- Output COMPLETE compilable document.
- Must contain:

\\documentclass
\\begin{document}
ALL frames
\\end{document}

- NEVER truncate output.
- If response is long, continue until full document is finished.
- Wrap output inside:

```latex
...FULL LATEX...
```"""
        return system_message + strict_rules

    # ---------------- MAIN BUILDER ----------------

    def build_prompt(
        self,
        stage: int | str,
        latex_source: str,
        beamer_code: str = "",
        linter_log: str = "",
        figure_paths: list[str] | None = None,
    ):
        if isinstance(stage, int):
            stage_map = {1: "initial", 2: "update", 3: "revise"}
            stage_name = stage_map[stage]
        else:
            stage_name = stage

        vars: Dict[str, Any] = {
            "latex_source": latex_source,
            "figure_paths": " ".join(figure_paths or []),
        }

        if stage_name in ("update", "revise"):
            vars["beamer_code"] = beamer_code

        if stage_name == "revise":
            vars["linter_log"] = linter_log

        system_message = self.get_system_message(stage_name)

        # ⭐ GEMINI FIX
        system_message = self._inject_strict_rules(system_message)

        user_prompt = self.get_prompt(stage_name, **vars)

        return system_message, user_prompt


def get_prompt_manager(config_path: str = None):
    return PromptManager(config_path)
