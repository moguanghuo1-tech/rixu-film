"""Assemble compliant Windows release archives, source archive, and SHA-256 sums."""

import argparse
from hashlib import sha256
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
REPO_URL = "https://github.com/moguanghuo1-tech/rixu-film"

UPSTREAM_SOURCES = (
    (
        "ffmpeg-9.0.3.tar.xz",
        "FFmpeg 9.0.3",
        "GPL-3.0-or-later (configured with --enable-gpl --enable-version3 --enable-libx264)",
        "https://ffmpeg.org/releases/ffmpeg-9.0.3.tar.xz",
        None,
    ),
    (
        "x264-0480cb05fa188d37ae87e8f4fd8f1aea3711f7ee.tar.gz",
        "x264 (commit 0480cb05fa188d37ae87e8f4fd8f1aea3711f7ee)",
        "GPL-2.0-or-later (x264.h grants version 2 or any later version)",
        "https://code.videolan.org/videolan/x264/-/archive/0480cb05fa188d37ae87e8f4fd8f1aea3711f7ee/x264-0480cb05fa188d37ae87e8f4fd8f1aea3711f7ee.tar.gz",
        None,
    ),
    (
        "pillow_heif-1.8.0.tar.gz",
        "pillow-heif 1.8.0",
        "BSD-3-Clause (wrapper); bundled codecs listed below",
        "https://files.pythonhosted.org/packages/bb/4c/d5319a1f276c70528ff97893afc42a300ff28029e27ca8de89bb3b271680/pillow_heif-1.8.0.tar.gz",
        "e47c27432c6fd3d66c22f0de9f27fd379383b646c947520bc485854ce72060d0",
    ),
    (
        "libheif-1.23.4.tar.gz",
        "libheif 1.23.4",
        "LGPL-3.0-or-later",
        "https://github.com/strukturag/libheif/archive/refs/tags/v1.23.4.tar.gz",
        None,
    ),
    (
        "libde265-1.1.3.tar.gz",
        "libde265 1.1.3",
        "LGPL-3.0-or-later",
        "https://github.com/strukturag/libde265/archive/refs/tags/v1.1.3.tar.gz",
        None,
    ),
    (
        "x265-4.2.tar.gz",
        "x265 4.2",
        "GPL-2.0-or-later (source/x265.h grants version 2 or any later version)",
        "https://bitbucket.org/multicoreware/x265_git/get/4.2.tar.gz",
        None,
    ),
)


def file_sha256(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_version_info() -> tuple[str, str]:
    text = (ROOT / "app" / "version.txt").read_text(encoding="utf-8")
    name = re.search(r"StringStruct\('ProductName',\s*'([^']+)'\)", text)
    version = re.search(r"StringStruct\('ProductVersion',\s*'(\d+\.\d+\.\d+)'\)", text)
    if not name or not version:
        raise ValueError("Missing ProductName or ProductVersion in app/version.txt")
    return name.group(1), version.group(1)


def write_corresponding_source_manifest(
    version: str, sources_dir: Path, dest: Path
) -> dict[str, str]:
    release_url = f"{REPO_URL}/releases/tag/v{version}"
    hashes: dict[str, str] = {}
    lines = [
        f"Rixu {version} - Corresponding Source Manifest",
        "================================================",
        "",
        "Rixu source code is licensed under GPL-3.0-only.",
        "This release bundles self-built minimal static FFmpeg (with libx264 only)",
        "and pillow-heif 1.8.0 (libheif, libde265, x265) for Apple HEIC/HEIF import.",
        "",
        "License compatibility note:",
        "- Upstream x265 4.2 (source/x265.h) and x264 (x264.h) are licensed under",
        "  GPL-2.0-or-later ('either version 2 of the License, or (at your option)",
        "  any later version'), making them compatible with GPL-3.0-only and",
        "  LGPL-3.0-or-later (libheif v1.23.4, libde265 v1.1.3).",
        "- Per GPLv3 Section 6 and LGPLv3 Section 4, the complete unmodified",
        "  Corresponding Source tarballs and the exact GitHub Actions build script",
        "  (.github/workflows/release-windows.yml) are hosted alongside this binary",
        f"  as rixu-film-{version}-third-party-sources.zip at:",
        f"  {release_url}",
        "",
        "Included upstream source archives:",
        "",
    ]
    for filename, component, lic, url, expected in UPSTREAM_SOURCES:
        path = sources_dir / filename
        if not path.is_file() or path.stat().st_size == 0:
            raise FileNotFoundError(f"Missing upstream source tarball: {path}")
        actual = file_sha256(path)
        if expected and actual != expected:
            raise ValueError(
                f"SHA-256 mismatch for {filename}: expected {expected}, got {actual}"
            )
        hashes[filename] = actual
        lines.extend(
            [
                f"{component}",
                f"  File:    {filename}",
                f"  License: {lic}",
                f"  URL:     {url}",
                f"  SHA-256: {actual}",
                "",
            ]
        )
    dest.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    return hashes


def add_tree(archive: zipfile.ZipFile, folder: Path, arc_prefix: str) -> None:
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        rel = path.relative_to(folder).as_posix()
        archive.write(path, f"{arc_prefix}/{rel}", compress_type=zipfile.ZIP_DEFLATED)


def package(outdir: Path, sources_dir: Path, ffmpeg_notices_dir: Path) -> None:
    product, version = read_version_info()
    exe_name = f"{product}-{version}.exe"
    exe_path = ROOT / "发布" / exe_name
    if not exe_path.is_file():
        raise FileNotFoundError(f"Built executable not found: {exe_path}")

    outdir.mkdir(parents=True, exist_ok=True)
    ffmpeg_notices_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = ffmpeg_notices_dir / "CORRESPONDING_SOURCE.txt"
    write_corresponding_source_manifest(version, sources_dir, manifest_path)

    collected_notices = outdir / "_notices"
    if collected_notices.exists():
        shutil.rmtree(collected_notices)
    subprocess.check_call(
        [
            sys.executable,
            "-X",
            "utf8",
            "-B",
            str(ROOT / "tools" / "collect_notices.py"),
            str(collected_notices),
            "--include-heif",
            "--ffmpeg-notices",
            str(ffmpeg_notices_dir),
        ]
    )

    win_zip = outdir / f"rixu-film-{version}-windows-x64.zip"
    top = f"{product} {version}"
    with zipfile.ZipFile(win_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.write(exe_path, f"{top}/{exe_name}")
        for src, name in (
            (ROOT / "使用说明.md", "使用说明.md"),
            (ROOT / "LICENSE", "LICENSE"),
            (ROOT / "THIRD_PARTY_NOTICES.md", "THIRD_PARTY_NOTICES.md"),
            (ROOT / "app" / "songs" / "CREDITS.txt", "配乐署名.txt"),
        ):
            zf.write(src, f"{top}/{name}")
        add_tree(zf, collected_notices, f"{top}/第三方声明")

    tp_zip = outdir / f"rixu-film-{version}-third-party-sources.zip"
    with zipfile.ZipFile(tp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(manifest_path, "CORRESPONDING_SOURCE.txt", compress_type=zipfile.ZIP_DEFLATED)
        zf.write(
            ROOT / ".github" / "workflows" / "release-windows.yml",
            "release-windows.yml",
            compress_type=zipfile.ZIP_DEFLATED,
        )
        zf.write(ROOT / "THIRD_PARTY_NOTICES.md", "THIRD_PARTY_NOTICES.md", compress_type=zipfile.ZIP_DEFLATED)
        zf.write(ROOT / "LICENSE", "LICENSE", compress_type=zipfile.ZIP_DEFLATED)
        for filename, *_ in UPSTREAM_SOURCES:
            zf.write(
                sources_dir / filename,
                f"sources/{filename}",
                compress_type=zipfile.ZIP_STORED,
            )

    src_zip = outdir / f"rixu-film-{version}-source.zip"
    subprocess.check_call(
        [
            "git",
            "-C",
            str(ROOT),
            "archive",
            "--format=zip",
            f"--prefix=rixu-film-{version}/",
            "-o",
            str(src_zip),
            "HEAD",
        ]
    )

    shutil.rmtree(collected_notices)

    checksums = []
    for artifact in (win_zip, src_zip, tp_zip):
        checksums.append(f"{file_sha256(artifact)}  {artifact.name}")
    (outdir / "SHA256SUMS.txt").write_text("\n".join(checksums) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(checksums))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("outdir", type=Path, help="Output directory for release artifacts")
    parser.add_argument("sources_dir", type=Path, help="Directory with pinned upstream source tarballs")
    parser.add_argument("ffmpeg_notices_dir", type=Path, help="Directory with FFmpeg/x264/x265 notices")
    args = parser.parse_args()
    package(args.outdir, args.sources_dir, args.ffmpeg_notices_dir)
