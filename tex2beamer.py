import sys
import logging
import argparse
from core import generate_slides


def main():
    # Set up logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
    )

    parser = argparse.ArgumentParser(
        description="Generate Beamer slides from LaTeX papers using Gemini."
    )

    parser.add_argument(
        "--arxiv_id",
        type=str,
        required=True,
        help="The arXiv ID of the paper to process",
    )

    parser.add_argument(
        "--use_linter",
        action="store_true",
        help="Whether to use the LaTeX linter (chktex)",
    )

    parser.add_argument(
        "--use_pdfcrop",
        action="store_true",
        help="Whether to use pdfcrop (currently unused)",
    )

    parser.add_argument(
        "--api_key",
        type=str,
        default=None,
        help="Gemini API key (optional; falls back to GEMINI_API_KEY env var)",
    )

    parser.add_argument(
        "--model",
        type=str,
        default="gemini-1.5-flash",
        help="Gemini model name (default: gemini-1.5-flash)",
    )

    args = parser.parse_args()

    success = generate_slides(
        arxiv_id=args.arxiv_id,
        use_linter=args.use_linter,
        use_pdfcrop=args.use_pdfcrop,
        api_key=args.api_key,
        model_name=args.model,
    )

    if not success:
        sys.exit(1)


if __name__ == "__main__":
    main()
