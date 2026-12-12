"""List the third-party components bundled with the Windows installer and their licences.

    python installer/notices.py <site-packages> <models/manifest.json>  > THIRD-PARTY-NOTICES.txt

Each package's own licence files stay inside its *.dist-info folder in the installation.
"""

import json
import sys
from email.parser import Parser
from pathlib import Path


def licence_of(meta) -> str:
    expr = meta.get("License-Expression")
    if expr:
        return expr.strip()
    classifiers = [
        c.split("::")[-1].strip()
        for c in meta.get_all("Classifier") or []
        if c.startswith("License ::")
    ]
    if classifiers:
        return ", ".join(classifiers)
    text = (meta.get("License") or "").strip().splitlines()
    return text[0][:80] if text else "see the package's licence file"


def main(site: Path, manifest: Path) -> None:
    rows = []
    for info in sorted(site.glob("*.dist-info")):
        meta = Parser().parsestr((info / "METADATA").read_text(encoding="utf-8", errors="replace"))
        rows.append((meta["Name"], meta["Version"], licence_of(meta)))
    print("VISION AI: third-party components in this installation")
    print("=" * 56)
    print()
    print("Python 3.12 (python-build-standalone): Python Software Foundation License,")
    print("  with the licences of its bundled libraries in python\\LICENSE.txt")
    print("Microsoft Visual C++ runtime DLLs (msvc-runtime package): Microsoft licence for")
    print("  redistributable files")
    print()
    print("Python packages (licence files: python\\Lib\\site-packages\\<name>.dist-info):")
    width = max(len(f"{n} {v}") for n, v, _ in rows)
    for name, version, lic in rows:
        print(f"  {f'{name} {version}':<{width}}  {lic}")
    print()
    print("AI models (models\\manifest.json):")
    for name, entry in sorted(json.loads(manifest.read_text(encoding="utf-8")).items()):
        print(f"  {name:<22}  {entry.get('licence', '?'):<12}  from {entry.get('source', '?')}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
