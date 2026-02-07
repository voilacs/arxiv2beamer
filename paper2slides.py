#!/usr/bin/env python3

import argparse
import sys
import os
import subprocess
import platform
import logging
from pathlib import Path

# ---------------- LOGGING ----------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)

logger = logging.getLogger(__name__)


# ---------------- UTILITY ----------------

def run_command(command: list, description: str, cwd: str = None) -> int:

    logger.info("=" * 60)
    logger.info(f"Running: {description}")
    logger.info("=" * 60)

    try:
        result = subprocess.run(command, cwd=cwd, check=True)
        logger.info(f"✓ {description} completed successfully")
        return result.returncode

    except subprocess.CalledProcessError as e:
        logger.error(f"✗ {description} failed with return code {e.returncode}")
        return e.returncode

    except FileNotFoundError:
        logger.error(f"✗ Command not found: {command[0]}")
        return 1


def open_pdf(pdf_path: str):

    if not os.path.exists(pdf_path):
        logger.error(f"PDF file not found: {pdf_path}")
        return

    system = platform.system()

    try:
        if system == "Darwin":
            subprocess.run(["open", pdf_path])
        elif system == "Linux":
            subprocess.run(["xdg-open", pdf_path])
        elif system == "Windows":
            os.startfile(pdf_path)

        logger.info(f"✓ Opened PDF: {pdf_path}")

    except Exception as e:
        logger.error(f"Failed to open PDF: {e}")


# ---------------- COMMANDS ----------------

def cmd_generate(args):

    command = [
        "python",
        "tex2beamer.py",
        "--arxiv_id",
        args.arxiv_id,
        "--model",
        args.model,
    ]

    if args.use_linter:
        command.append("--use_linter")

    if args.use_pdfcrop:
        command.append("--use_pdfcrop")

    if args.api_key:
        command.append(f"--api_key={args.api_key}")

    return run_command(command, "slide generation (tex2beamer.py)")


def cmd_compile(args):

    command = [
        "python",
        "beamer2pdf.py",
        args.arxiv_id,
    ]

    return run_command(command, "PDF compilation (beamer2pdf.py)")


def cmd_all(args):

    logger.info("RUNNING FULL PAPER2SLIDES PIPELINE")

    # Step 1: Generate
    exit_code = cmd_generate(args)
    if exit_code != 0:
        logger.error("Pipeline failed at slide generation step")
        return exit_code

    # Step 2: Compile
    exit_code = cmd_compile(args)
    if exit_code != 0:
        logger.error("Pipeline failed at PDF compilation step")
        return exit_code

    # Step 3: Open PDF
    if not args.no_open:
        pdf_path = f"source/{args.arxiv_id}/slides.pdf"
        open_pdf(pdf_path)

    logger.info("✓ PIPELINE COMPLETED SUCCESSFULLY")

    return 0


# ---------------- ARGPARSE ----------------

def create_parser():

    parser = argparse.ArgumentParser(
        prog="paper2slides",
        description="Generate presentation slides using Gemini",
    )

    parser.add_argument("--verbose", "-v", action="store_true")

    subparsers = parser.add_subparsers(dest="command")

    # generate
    parser_generate = subparsers.add_parser("generate")
    parser_generate.add_argument("arxiv_id")
    parser_generate.add_argument("--use_linter", action="store_true")
    parser_generate.add_argument("--use_pdfcrop", action="store_true")
    parser_generate.add_argument("--api_key", default=None)
    parser_generate.add_argument(
        "--model",
        default="gemini-2.5-flash",
    )
    parser_generate.set_defaults(func=cmd_generate)

    # compile
    parser_compile = subparsers.add_parser("compile")
    parser_compile.add_argument("arxiv_id")
    parser_compile.set_defaults(func=cmd_compile)

    # all
    parser_all = subparsers.add_parser("all")
    parser_all.add_argument("arxiv_id")
    parser_all.add_argument("--use_linter", action="store_true")
    parser_all.add_argument("--use_pdfcrop", action="store_true")
    parser_all.add_argument("--no-open", action="store_true")
    parser_all.add_argument("--api_key", default=None)
    parser_all.add_argument(
        "--model",
        default="gemini-2.5-flash",
    )
    parser_all.set_defaults(func=cmd_all)

    return parser


# ---------------- MAIN ----------------

def main():

    parser = create_parser()

    # convenience: default to full pipeline
    if len(sys.argv) > 1 and sys.argv[1] not in [
        "generate",
        "compile",
        "all",
        "-h",
        "--help",
        "--verbose",
        "-v",
    ]:
        sys.argv.insert(1, "all")

    args = parser.parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    if not hasattr(args, "func"):
        parser.print_help()
        return 1

    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
