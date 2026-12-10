"""Restore the byte-exact baseline from local Git or a pinned source ZIP."""

import argparse
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tempfile
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "archive/studies/baseline-files.json"
DEFAULT = INDEX.parent / "materialized"


def verified_path(root, name):
    relative = PurePosixPath(name)
    if relative.is_absolute() or ".." in relative.parts or "\\" in name or ":" in name:
        raise ValueError(f"Unsafe archive path: {name}")
    target = root.joinpath(*relative.parts)
    if not target.resolve().is_relative_to(root):
        raise ValueError(f"Archive path escapes its destination: {name}")
    return target


def check(root, files):
    for row in files:
        path = verified_path(root, row["path"])
        data = path.read_bytes()
        if len(data) != row["bytes"] or sha256(data).hexdigest() != row["sha256"]:
            raise ValueError(f"SHA-256 mismatch: {row['path']}")


def extract(source, root, files):
    with ZipFile(source) as bundle:
        names = set(bundle.namelist())
        for row in files:
            name = row["path"]
            archive_name = name if name in names else next(
                (key for key in names if key.endswith("/" + name) and key.count("/") == name.count("/") + 1),
                name,
            )
            with bundle.open(archive_name) as handle:
                data = handle.read(row["bytes"] + 1)
            if len(data) != row["bytes"] or sha256(data).hexdigest() != row["sha256"]:
                raise ValueError(f"SHA-256 mismatch: {name}")
            target = verified_path(root, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            if row["mode"] == "100755":
                target.chmod(0o755)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Local ZIP of the pinned baseline")
    parser.add_argument("--destination", type=Path, default=DEFAULT)
    parser.add_argument("--check", action="store_true", help="Verify an already restored directory")
    parser.add_argument("--select", action="append", default=[], metavar="PATH",
                        help="Restore a specific frozen file or directory prefix")
    args = parser.parse_args(argv)
    manifest = json.loads(INDEX.read_text(encoding="utf-8"))
    files = manifest["files"]
    if args.select:
        prefixes = [value.rstrip("/") for value in args.select]
        for value in prefixes:
            if not any(row["path"] == value or row["path"].startswith(value + "/") for row in files):
                parser.error(f"No frozen files matched {value!r}")
        files = [row for row in files if any(row["path"] == value or row["path"].startswith(value + "/")
                                             for value in prefixes)]
    destination = args.destination.resolve()
    try:
        if args.check:
            check(destination, files)
        else:
            if destination.exists():
                raise ValueError("Choose a new destination or use --check for an existing one.")
            destination.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=".restore-", dir=destination.parent) as temporary:
                temporary = Path(temporary)
                source = args.source
                if source is None:
                    source = temporary / "baseline.zip"
                    subprocess.run(
                        ["git", "-C", str(ROOT), "archive", "--format=zip", "-o", str(source),
                         manifest["baseline_commit"]],
                        check=True, timeout=120,
                    )
                staged = temporary / "materialized"
                extract(source, staged, files)
                shutil.move(staged, destination)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        parser.exit(2, f"Archive verification failed: {exc}\n")
    print(f"Verified {len(files)} frozen files, {sum(row['bytes'] for row in files)} bytes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
