#!/usr/bin/env python3
"""Create a separate POC inference environment; never alter the app environment."""
import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / ".tools/poc-model-runtime/venv"
PYTHON = RUNTIME / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
# PyPI's Windows PyTorch has no CUDA; 12.6 is the newest build that still runs on GTX 10-series cards.
CUDA = ["--extra-index-url", "https://download.pytorch.org/whl/cu126"] if sys.platform == "win32" else []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download-weights", action="store_true")
    args = parser.parse_args()
    if not PYTHON.exists():
        subprocess.run([sys.executable, "-m", "venv", str(RUNTIME)], check=True)
        subprocess.run([str(PYTHON), "-m", "pip", "install", *CUDA, "-r",
                        str(ROOT / "manifests/poc-model-runtime-requirements.txt")], check=True)
    subprocess.run([str(PYTHON), "-c",
                    "import torch,monai,totalsegmentator,nnunetv2,nibabel,SimpleITK,surfa; print('POC runtime import check passed')"], check=True)
    if args.download_weights:
        subprocess.run([str(PYTHON), str(ROOT / "scripts/poc_model_assets.py")], check=True)


if __name__ == "__main__":
    main()
