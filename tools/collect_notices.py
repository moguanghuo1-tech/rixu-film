"""Collect unmodified third-party notices from the Windows build environment."""

import argparse
import json
import platform
import sys
from importlib import metadata
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".build"


def collect(outdir: Path, include_heif: bool) -> None:
    # Match build.ps1's fallback for older local checkouts.
    if (BUILD / "deps").is_dir():
        sys.path.append(str(BUILD / "deps"))

    files: dict[str, bytes] = {}
    index = ["Rixu / Third-party notices", ""]

    def add(folder: str, name: str, content: bytes) -> None:
        path = f"{folder}/{name}"
        if not content.strip() or path in files:
            raise ValueError(f"Empty or duplicate notice: {path}")
        files[path] = content
        index.append(f"  {path}")

    def package(group: str, name: str) -> None:
        dist = metadata.distribution(name)
        index.append(f"{name} {dist.version}")
        notices = sorted(
            f for f in dist.files or ()
            if f.parts[0].endswith(".dist-info")
            and f.name.upper().startswith(("LICENSE", "COPYING", "NOTICE"))
        )
        if not notices or (name == "pillow-heif" and
                           "LICENSES_bundled.txt" not in {f.name for f in notices}):
            raise ValueError(f"Missing wheel license files for {name}")
        for f in notices:
            add(f"{group}/{name}", f.name, f.locate().read_bytes())

    index.append(f"CPython {platform.python_version()}")
    add("runtime/python", "LICENSE.txt", (Path(sys.base_prefix) / "LICENSE.txt").read_bytes())
    package("runtime", "pillow")
    package("runtime", "segno")
    if include_heif:
        package("runtime", "pillow-heif")

    index.append("Microsoft.Web.WebView2 SDK")
    for name in ("LICENSE.txt", "NOTICE.txt"):
        path = BUILD / "native" / name
        if path.is_file():
            add("runtime/webview2", name, path.read_bytes())
        else:
            # Some local builds extracted only LICENSE.txt from the pinned SDK.
            with ZipFile(BUILD / "WebView2.zip") as sdk:
                add("runtime/webview2", name, sdk.read(name))

    index.extend(["", "Build dependencies (imageio-ffmpeg covers the wrapper only)"])
    for name in ("pyinstaller", "pyinstaller-hooks-contrib", "altgraph", "packaging",
                 "pefile", "pywin32-ctypes", "setuptools", "imageio-ffmpeg"):
        package("build-tools", name)

    songs = ROOT / "app" / "songs"
    credits = (songs / "CREDITS.txt").read_bytes()
    text = credits.decode("utf-8-sig")
    tracks = json.loads((songs / "catalog.json").read_text(encoding="utf-8-sig"))
    if {t["key"] for t in tracks} != {p.name for p in songs.glob("*.mp3")}:
        raise ValueError("Music files and catalog.json do not match")
    for track in tracks:
        if not any(all(track[k] in block for k in ("artist", "title", "source", "licenseURL"))
                   for block in text.replace("\r\n", "\n").split("\n\n")):
            raise ValueError(f"Missing music credit for {track['title']}")
    index.extend(["", "Bundled recordings"])
    add("music", "CREDITS.txt", credits)

    files["INDEX.txt"] = ("\n".join(index) + "\n").encode("utf-8")
    for key, data in files.items():
        target = outdir / key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    print(f"Collected {len(files) - 1} notice files and INDEX.txt.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("outdir", type=Path, help="Dedicated notices directory for this build")
    parser.add_argument("--include-heif", action="store_true",
                        help="Include pillow-heif and its bundled codec notices")
    args = parser.parse_args()
    try:
        collect(args.outdir, args.include_heif)
    except (OSError, ValueError, metadata.PackageNotFoundError, KeyError) as exc:
        parser.error(str(exc))
