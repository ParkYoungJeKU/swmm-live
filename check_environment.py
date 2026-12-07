"""Check actual imports in child processes, including native SWMM libraries."""
import pathlib
import subprocess
import sys

CHECKS = {
    "SWMM toolkit": "from swmm.toolkit import solver, output",
    "PySWMM": "import pyswmm",
    "SWMM API": "import swmm_api.input_file.macros",
    "Plotly": "import plotly; from pathlib import Path; assert (Path(plotly.__file__).parent / 'package_data' / 'plotly.min.js').is_file()",
    "MCP": "import mcp",
}


def check():
    if sys.version_info[:2] != (3, 12):
        print("Warning: Python 3.12 is the recommended version.", file=sys.stderr)
    failed = []
    for label, code in CHECKS.items():
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        if result.returncode:
            failed.append(label)
            print(f"{label}: FAILED ({result.returncode})\n{result.stderr}", file=sys.stderr)
        else:
            print(f"{label}: OK")
    if failed:
        requirements = pathlib.Path(__file__).with_name("requirements.txt")
        print(f'Install dependencies: "{sys.executable}" -m pip install -r "{requirements}"', file=sys.stderr)
        print("macOS SIGKILL: check SWMM Toolkit version (0.16.0) and README.", file=sys.stderr)
    return not failed


if __name__ == "__main__":
    sys.exit(0 if check() else 1)
