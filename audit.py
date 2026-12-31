"""Check the release inventory against recorded byte digests, offline."""
from pathlib import Path
import hashlib
import json

root = Path(__file__).resolve().parent
core = root / "core"
manifest = json.loads((core / "source-manifest.json").read_bytes())
files = {}
for section, field in [("entries", "local_sha256"), ("original_host_files", "sha256")]:
    for row in manifest[section]:
        files[core / row["local"]] = row[field]
for line in (root / "SHA256SUMS").read_text().splitlines():
    digest, name = line.split("  ", 1)
    files[root / name] = digest
bad = [str(p.relative_to(root)) for p, digest in files.items()
       if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != digest]
if bad:
    raise SystemExit("Missing or changed files: " + ", ".join(bad))
print(f"Verified {len(files)} files including {len(manifest['entries'])} upstream records")
