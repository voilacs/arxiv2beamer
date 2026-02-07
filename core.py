# core.py
# Gemini-based version of paper2slides core logic

import subprocess
import logging
import yaml
from pathlib import Path
import re
import os
import arxiv
import shutil
import threading
from typing import Optional, Tuple

import google.generativeai as genai
from dotenv import load_dotenv

from arxiv_to_prompt import process_latex_source
from prompts import PromptManager

load_dotenv(override=True)

# -------------------- GEMINI SETUP --------------------

GEMINI_API_KEY = "AIzaSyBK0XE4sjLEygFngsgOejI2_iji7FcEyDA"
if not GEMINI_API_KEY:
    raise RuntimeError("GEMINI_API_KEY not set")

genai.configure(api_key=GEMINI_API_KEY)


def gemini_chat(system_message: str, user_prompt: str, model_name: str) -> str:
    """
    Gemini chat wrapper that emulates OpenAI-style responses.
    """
    model = genai.GenerativeModel(
        model_name,
        system_instruction=system_message,
    )

    response = model.generate_content(
        user_prompt,
        generation_config={
            "temperature": 0.1,
            "max_output_tokens": 8192,
        },
    )

    if not response or not response.text:
        raise RuntimeError("Empty response from Gemini")

    return response.text


# -------------------- ARXIV SEARCH --------------------

def search_arxiv(query: str, max_results: int = 3) -> list[arxiv.Result]:
    search = arxiv.Search(
        query=query,
        max_results=max_results,
        sort_by=arxiv.SortCriterion.Relevance,
    )
    return list(search.results())


# -------------------- SLIDE EDITING --------------------

def edit_slides(
    beamer_code: str, instruction: str, api_key: str, model_name: str
) -> str | None:

    system_message = (
        "You are an expert in LaTeX and Beamer. "
        "Please edit the following Beamer code based on the user's instruction. "
        "Only output the full, updated Beamer code in a single ```latex block."
    )

    user_prompt = f"Instruction: {instruction}\n\nBeamer code:\n{beamer_code}"

    try:
        raw_text = gemini_chat(system_message, user_prompt, model_name)
        content = extract_content_from_text(raw_text)
        return sanitize_frametitles(content) if content else None
    except Exception as e:
        logging.error(f"Error editing slides: {e}")
        return None


# -------------------- PROMPT MANAGER --------------------

prompt_manager = PromptManager()


# -------------------- PDFLATEX --------------------

def get_pdflatex_path() -> str:
    config_path = Path(__file__).parent / "prompts" / "config.yaml"
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)
            return config.get("compiler", {}).get("pdflatex_path", "pdflatex")
    except Exception:
        return "pdflatex"


def compile_latex(tex_file_path: str, output_directory: str, pdflatex_path="pdflatex") -> bool:
    try:
        command = [pdflatex_path, "-interaction=nonstopmode", tex_file_path]

        result1 = subprocess.run(command, cwd=output_directory, text=True)
        result2 = subprocess.run(command, cwd=output_directory, text=True)

        pdf_path = Path(output_directory) / Path(tex_file_path).with_suffix(".pdf").name

        return pdf_path.exists()

    except Exception as e:
        logging.error(e)
        return False



# -------------------- FILE UTILITIES --------------------

def read_file(file_path: str) -> str:
    for enc in ["utf-8", "latin-1", "cp1252"]:
        try:
            return Path(file_path).read_text(encoding=enc)
        except Exception:
            continue
    return Path(file_path).read_text(errors="replace")


def find_image_files(directory: str) -> list[str]:
    exts = [".pdf", ".png", ".jpg", ".jpeg"]
    out = []
    for root, _, files in os.walk(directory):
        for f in files:
            if any(f.endswith(e) for e in exts):
                out.append(os.path.relpath(os.path.join(root, f), directory))
    return out


def copy_image_assets_from_cache(arxiv_id: str, cache_dir: str, dest_dir: str) -> None:
    src = Path(cache_dir) / arxiv_id
    if not src.exists():
        return
    for root, _, files in os.walk(src):
        for f in files:
            if f.lower().endswith((".png", ".jpg", ".jpeg", ".pdf")):
                p = Path(root) / f
                rel = p.relative_to(src)
                dst = Path(dest_dir) / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dst)


# -------------------- RESPONSE PARSING --------------------

def extract_content_from_text(text: str, language: str = "latex") -> str | None:
    pattern = re.compile(rf"```{language}\s*(.*?)```", re.DOTALL)
    m = pattern.search(text)
    return m.group(1).strip() if m else None


# -------------------- ARXIV LATEX --------------------

def _process_latex_source_worker(arxiv_id, cache_dir, out):
    try:
        latex = process_latex_source(
            arxiv_id,
            keep_comments=False,
            remove_appendix_section=True,
            cache_dir=cache_dir,
        )
        out.append((True, latex))
    except Exception as e:
        out.append((False, e))


def get_latex_from_arxiv_with_timeout(arxiv_id, cache_dir, timeout_seconds=120) -> Optional[str]:
    out = []
    t = threading.Thread(
        target=_process_latex_source_worker,
        args=(arxiv_id, cache_dir, out),
        daemon=True,
    )
    t.start()
    t.join(timeout_seconds)

    if not out or not out[0][0]:
        return None
    return out[0][1]


# -------------------- LATEX HELPERS --------------------

def extract_definitions_and_usepackage_lines(latex_source: str) -> list[str]:
    """
    Extracts definitions and usepackage lines from LaTeX source
    """
    commands = ["\\def", "\\DeclareMathOperator", "\\DeclarePairedDelimiter"]
    packages_to_comment_out = [
        "amsthm",
        "color",
        "hyperref",
        "xcolor",
        "ragged2e",
        "times",
        "graphicx",
        "enumitem",
    ]
    extracted_lines = []

    lines = latex_source.split("\n")
    for line in lines:
        if any(line.strip().startswith(cmd) for cmd in commands):
            extracted_lines.append(line)
        if line.strip().startswith("\\usepackage"):
            # Skip packages that may conflict with Beamer
            if any(pkg in line for pkg in packages_to_comment_out):
                extracted_lines.append("% " + line)
            else:
                extracted_lines.append(line)
    return extracted_lines


def build_additional_tex(lines: list[str]) -> str:
    header = [
        "% Auto-generated by paper2slides",
        "% Aggregated definitions and packages",
    ]
    return "\n".join(header + lines)


def save_additional_tex(content: str, dest_dir: str) -> None:
    Path(dest_dir).mkdir(parents=True, exist_ok=True)
    (Path(dest_dir) / "ADDITIONAL.tex").write_text(content, encoding="utf-8")


def add_additional_tex(content: str) -> str:
    if "\\input{ADDITIONAL.tex}" in content:
        return content
    return content.replace(
        "\\documentclass{beamer}",
        "\\documentclass{beamer}\n\\input{ADDITIONAL.tex}",
        1,
    )


def sanitize_frametitles(beamer_code: str) -> str:
    return re.sub(r"(?<!\\)&", r"\\&", beamer_code)


# -------------------- STAGE PROCESSING --------------------

from pathlib import Path
import logging

def process_stage(
    stage,
    latex_source,
    beamer_code,
    linter_log,
    figure_paths,
    slides_tex_path,
    api_key,
    model_name,
    return_raw=False,
):

    system_message, user_prompt = prompt_manager.build_prompt(
        stage, latex_source, beamer_code, linter_log, figure_paths
    )

    MAX_CONTINUATIONS = 5
    raw = ""

    try:

        logging.info(f"Gemini stage {stage} generation started")

        # ---------- INITIAL CALL ----------
        chunk = gemini_chat(system_message, user_prompt, model_name)

        if not chunk:
            logging.error("Empty Gemini response")
            return (False, raw) if return_raw else False

        raw += chunk

        # ---------- CONTINUATION LOOP ----------
        continuation_count = 0

        while "\\end{document}" not in raw and continuation_count < MAX_CONTINUATIONS:

            logging.warning(
                f"Output incomplete. Continuation attempt {continuation_count+1}"
            )

            last_part = raw[-800:]

            continuation_prompt = f"""
Continue the LaTeX Beamer document EXACTLY from where you stopped.

DO NOT repeat previous content.

Continue from:

{last_part}
"""

            chunk = gemini_chat(system_message, continuation_prompt, model_name)

            if not chunk:
                break

            raw += chunk
            continuation_count += 1

        # ---------- EXTRACT LATEX ----------
        new_code = extract_content_from_text(raw)

        if not new_code:
            logging.warning("No latex block found, using raw output")
            new_code = raw

        # ---------- SANITIZE ----------
        new_code = sanitize_frametitles(new_code)

        # ======================================================
        # ⭐ AUTO LAYOUT FIXES (THIS IS WHAT YOU ASKED)
        # ======================================================

        # 1️⃣ Ensure all frames auto-shrink to prevent overflow
        new_code = re.sub(
            r"\\begin{frame}(?!\[)",
            r"\\begin{frame}[shrink=10]",
            new_code
        )

        # 2️⃣ Force safe figure scaling to avoid cutoff
        new_code = re.sub(
            r"\\includegraphics\[([^\]]*)\]",
            r"\\includegraphics[width=\\linewidth,height=0.6\\textheight,keepaspectratio]",
            new_code
        )

        # ======================================================

        if "\\end{document}" not in new_code:
            logging.error("Still incomplete after continuation attempts")
            return (False, raw) if return_raw else False

        Path(slides_tex_path).write_text(new_code, encoding="utf-8")

        return (True, raw) if return_raw else True

    except Exception as e:
        logging.error(f"process_stage error: {e}")
        return (False, raw) if return_raw else False


# -------------------- MAIN PIPELINE --------------------

def generate_slides(
    arxiv_id: str,
    use_linter: bool,
    use_pdfcrop: bool,
    api_key: str | None = None,
    model_name: str = "gemini-2.5-flash",  
) -> bool:


    cache_dir = f"cache/{arxiv_id}"
    src_dir = f"source/{arxiv_id}"
    slides_tex = f"{src_dir}/slides.tex"

    os.makedirs(cache_dir, exist_ok=True)
    os.makedirs(src_dir, exist_ok=True)

    logging.info("Fetching latex source...")
    latex_source = get_latex_from_arxiv_with_timeout(arxiv_id, cache_dir)

    if not latex_source:
        logging.error("Latex source retrieval failed.")
        return False

    defs = extract_definitions_and_usepackage_lines(latex_source)
    save_additional_tex(build_additional_tex(defs), src_dir)
    copy_image_assets_from_cache(arxiv_id, cache_dir, src_dir)

    latex_source = add_additional_tex(latex_source)
    figures = find_image_files(src_dir)

    # ---------- STAGE 1 ----------
    logging.info("Running Stage 1 (initial generation)...")

    success, raw_output = process_stage(
        1,
        latex_source,
        "",
        "",
        figures,
        slides_tex,
        "",
        model_name,
        return_raw=True,   # NEW FLAG
    )

    if raw_output:
        debug_path = os.path.join(src_dir, "debug_stage1_raw.txt")
        with open(debug_path, "w", encoding="utf-8") as f:
            f.write(raw_output)
        logging.info(f"Saved raw Gemini output to {debug_path}")

    if not success:
        logging.error("Stage 1 failed.")
        return False

    # ---------- STAGE 2 ----------
    logging.info("Running Stage 2 (refinement)...")

    success, raw_output = process_stage(
        2,
        latex_source,
        read_file(slides_tex),
        "",
        figures,
        slides_tex,
        "",
        model_name,
        return_raw=True,
    )

    if raw_output:
        debug_path = os.path.join(src_dir, "debug_stage2_raw.txt")
        with open(debug_path, "w", encoding="utf-8") as f:
            f.write(raw_output)
        logging.info(f"Saved raw Gemini output to {debug_path}")

    if not success:
        logging.error("Stage 2 failed.")
        return False

    # ---------- STAGE 3 ----------
    if use_linter:

        logging.info("Running Stage 3 (linter correction)...")

        subprocess.run(["chktex", "-o", "linter.log", "slides.tex"], cwd=src_dir)

        log = read_file(f"{src_dir}/linter.log")

        success, raw_output = process_stage(
            3,
            latex_source,
            read_file(slides_tex),
            log,
            figures,
            slides_tex,
            "",
            model_name,
            return_raw=True,
        )

        if raw_output:
            debug_path = os.path.join(src_dir, "debug_stage3_raw.txt")
            with open(debug_path, "w", encoding="utf-8") as f:
                f.write(raw_output)
            logging.info(f"Saved raw Gemini output to {debug_path}")

        if not success:
            logging.error("Stage 3 failed.")
            return False

    logging.info("Slide generation completed successfully.")
    return True
