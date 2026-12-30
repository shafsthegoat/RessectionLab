#!/usr/bin/env python3
"""Historical brain extraction import is disabled. Saved proposals remain inspectable."""
import argparse
from pathlib import Path

from resectionlab.data_policy import DataPolicyError


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--source-image", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--variant", choices=["main", "nocsf"], action="append")
    parser.parse_args()
    parser.error(str(DataPolicyError("SYNTHETIC_MODEL_INELIGIBLE", "import_brain_extraction_evidence")))


if __name__ == "__main__":
    main()
