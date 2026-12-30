"""Audit actual Git index blobs, never the workspace or a user's media library."""
from pathlib import Path
from hashlib import sha256
import io
import json
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = {'README.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'app/songs/CREDITS.txt',
            'app/songs/catalog.json', 'app/songs/online.json', 'docs/images/editor.jpg',
            'app/main.py', 'app/version.txt', 'app/Window.cs', 'app/song_link.py',
            'app/web/index.html', 'app/web/music.js', 'app/BrowserSongReceiver.cs',
            'requirements.txt', 'requirements-build.txt', 'build.ps1', '.gitignore',
            '.github/workflows/ci.yml', '使用说明.md', '打开日序.bat'}
ASSETS = {
    'app/songs/58fa5472de802fe66b4d966777f3a364.mp3': '7cc91c34be1d661aaf116e6521c50c0ce055c49c1ae95a5c7f1427a6f0077db4',
    'app/songs/818d4335844f8f12eaba0e7c98f314e1.mp3': '0f58e322709ef3772a6e33c4c22b714b16355095e09343f2df790f03a24a88cf',
    'app/songs/898d7ee5d5789f72b15f05b425905389.mp3': 'eb63180079c6eeb03c1254646019abddda4e59d7c342ca8349b31abaf3fed4a4',
    'app/songs/a3fccd41927e1d05bf4db9a439d0bf9d.mp3': 'f6a75852972ba7cc644eef36967e5c6a7f7025e77c50955abcaffdab1ac00bd9',
    'app/songs/afaef24b041810a91abda54c1b657f0b.mp3': '91a2fadfb13b7503e3b8bcaae81efa4492d5c014f48d5ac299e2e81b66112488',
    'docs/images/editor.jpg': '1a693a2ff2c6baa3fd8c824423b880c78ea11e2781dc1f01791fd12f68258cf4',
}
TEXT = re.compile(
    r'(?:[A-Za-z0-9._-]+\.md|打开日序\.bat|使用说明\.md|LICENSE|\.gitignore|\.gitattributes|'
    r'build\.ps1|requirements(?:-build)?\.txt|app/(?:[\w]+\.py|[\w]+\.cs|version\.txt|rhythm\.json)|'
    r'app/web/[\w.-]+\.(?:css|html|js)|app/songs/(?:catalog\.json|online\.json|CREDITS\.txt)|'
    r'\.github/(?:workflows/[\w-]+\.yml|ISSUE_TEMPLATE/[\w-]+\.yml|PULL_REQUEST_TEMPLATE\.md)|'
    r'tools/[\w-]+\.py|tests/(?:test_\w+\.py|browser-song/(?:Test\.cs|test\.py)))')
SENSITIVE = re.compile(
    r'(?i)(?:[a-z]:[\\/]+(?:users|documents and settings)[\\/]+|/Users[/][^/\s]+/|'
    r'-----BEGIN [A-Z ]*PRIVATE KEY-----|github_pat_[a-z0-9_]{40,}|gh[pousr]_[a-z0-9]{30,}|'
    r'AKIA[A-Z0-9]{16}|https?://[^/\s:@]+:[^/\s@]+@|sk-[a-z0-9_-]{35,})')


def git(*args):
    return subprocess.check_output(['git', '-C', str(ROOT), *args])


def main():
    if Path(git('rev-parse', '--show-toplevel').decode().strip()).resolve() != ROOT:
        raise SystemExit('Run this check in the source repository.')
    files, entries = {}, {}
    for line in git('ls-files', '--stage', '-z').decode().split('\0'):
        if not line:
            continue
        metadata, name = line.split('\t', 1)
        mode, oid, stage = metadata.split()
        if mode not in ('100644', '100755') or stage != '0':
            raise SystemExit('Unexpected file mode or unresolved conflict: ' + name)
        if not TEXT.fullmatch(name) and name not in ASSETS:
            raise SystemExit('Review unapproved path: ' + name)
        entries[name] = oid
    request = ''.join(oid + '\n' for oid in entries.values()).encode('ascii')
    def batch(option):
        return subprocess.check_output(['git', '-C', str(ROOT), 'cat-file', option], input=request)
    for name, info in zip(entries, batch('--batch-check').splitlines(), strict=True):
        if int(info.split()[2]) > 10 * 1024 * 1024:
            raise SystemExit('Oversized source file: ' + name)
    blobs = io.BytesIO(batch('--batch'))
    for name, expected in entries.items():
        oid, kind, size = blobs.readline().decode('ascii').split()
        data = blobs.read(int(size))
        if kind != 'blob' or oid != expected or blobs.read(1) != b'\n':
            raise SystemExit('Unexpected Git object')
        if name in ASSETS:
            if sha256(data).hexdigest() != ASSETS[name]:
                raise SystemExit('Review changed media: ' + name)
        else:
            value = data.decode('utf-8-sig')
            if '\0' in value or SENSITIVE.search(value):
                raise SystemExit('Review sensitive text in ' + name)
            files[name] = value
    missing = (REQUIRED | set(ASSETS)) - set(entries)
    if missing:
        raise SystemExit('Missing: ' + ', '.join(sorted(missing)))
    catalog = json.loads(files['app/songs/catalog.json'])
    if sorted('app/songs/' + row['key'] for row in catalog) != sorted(k for k in ASSETS if k.endswith('.mp3')):
        raise SystemExit('Unexpected music catalog')
    for song in catalog:
        if song['title'] not in files['app/songs/CREDITS.txt'] or song['license'] != 'CC BY 4.0':
            raise SystemExit('Check music credits')
    version = re.search(r"'ProductVersion',\s*'(\d+\.\d+\.\d+)'", files['app/version.txt'])[1]
    for path in ('app/Window.cs', 'app/web/index.html', '使用说明.md', '打开日序.bat', 'README.md'):
        if version not in files[path]:
            raise SystemExit('Version mismatch: ' + path)
    print(f'Rixu {version}: checked {len(files)} text files and {len(ASSETS)} approved assets in the index.')


if __name__ == '__main__':
    main()
