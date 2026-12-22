"""Prints the licences of everything inside the downloads."""

import sys
from importlib.metadata import distributions
from pathlib import Path

# Only builds the downloads or this environment; none of it is inside them.
BUILD_ONLY = {
    "haze-wifi",
    "pip",
    "setuptools",
    "wheel",
    "pyinstaller-hooks-contrib",
    "altgraph",
    "pefile",
    "macholib",
    "packaging",
}
MARKS = ("licen", "copying", "notice")

python = Path(sys.base_prefix)
found = next(
    (path for path in (python / "LICENSE.txt", *python.glob("lib/python3.*/LICENSE.txt")) if path.is_file()), None
)
if found is None:
    sys.exit("Python's licence was not found.")
print(f"Python {sys.version.split()[0]}\n\n{found.read_text(encoding='utf-8')}")
for package in sorted(distributions(), key=lambda item: item.name.lower()):
    if package.name.lower() in BUILD_ONLY:
        continue
    texts = [
        file.read_text(encoding="utf-8")
        for file in package.files or ()
        if ".dist-info" in file.parts[0] and any(mark in file.name.lower() for mark in MARKS)
    ]
    if not texts:
        sys.exit(f"{package.name} has no licence file.")
    print("=" * 80, f"{package.name} {package.version}", *texts, sep="\n\n")
