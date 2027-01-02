"""Regenerate MANIFEST.json (sha256 of every ppedi/*.py). Run after editing any file:  python scripts/make_manifest.py"""
import hashlib
import json
from pathlib import Path

root = Path(__file__).resolve().parent.parent
manifest = {}
for f in sorted((root / "ppedi").glob("*.py")):
    manifest[f"ppedi/{f.name}"] = hashlib.sha256(f.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
(root / "MANIFEST.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
print(f"MANIFEST.json written for {len(manifest)} files")
