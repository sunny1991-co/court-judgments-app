"""Allahabad High Court neutral citations from its judgment PDFs (see pipeline.rjhc_citations).

Usage: python -m pipeline.ahc_citations <data_dir> <out_dir> [<previous_dir>]
"""
import sys

from pipeline.rjhc_citations import AHC, main

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None, AHC)
