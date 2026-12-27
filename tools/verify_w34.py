"""Offline integrity checks for the W34 source overlay and an optional installed tree."""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = "W34-sources.json"
MANIFEST = "U2-manifest.json"
LOCAL = "_internal/static/hid-cloud-config.js"

def digest(file):
    with file.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def safe(root, name):
    p = root / name
    if (not name or '\\' in name or '..' in name.split('/') or ':' in name
            or not p.resolve().is_relative_to(root.resolve()) or p.is_symlink()):
        raise ValueError(f"Unsafe release path: {name}")
    return p

def verify(root, entries):
    errors = []
    for name, expected in entries.items():
        f = safe(root, name)
        if not f.is_file():
            errors.append("missing " + name)
        elif digest(f) != expected:
            errors.append("different " + name)
    return errors

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', type=Path, help='Optional pre-existing Windows runtime to compare, read only')
    parser.add_argument('--git', action='store_true', help='Also check tracked paths and exact Git index contents')
    args = parser.parse_args()
    lock = json.loads((ROOT / LOCK).read_text('utf8'))
    base = json.loads((ROOT / MANIFEST).read_text('utf8'))
    errors = []
    if lock['baseline'] != base.get('baseline_revision') or base.get('reception_revision') != '20261227-W33':
        errors.append('wrong baseline or reception version')
    items = base['files']
    files = lock['overlay']
    if (lock['baseline'] != '20261227-W34' or len(files) != 124 or len(items) != 2298
            or lock['android_count'] != 22 or sum(k.startswith('phone-app/') for k in lock['additional']) != 22
            or set(files).intersection(lock['additional']) or LOCAL in lock['additional']):
        errors.append('unexpected W34 release scope')
    if len(set(files)) != len(files) or LOCAL in files or not set(files).issubset(items):
        errors.append('invalid source selection')
    expected = {k: items[k] for k in files}
    expected.update(lock['additional'])
    if not lock['additional'].get(MANIFEST) or len(items) != lock['runtime_count']:
        errors.append('manifest metadata mismatch')
    errors += verify(ROOT, expected)
    for k in expected:
        f = safe(ROOT, k)
        if f.is_file() and f.suffix == '.py':
            compile(f.read_bytes(), k, 'exec')
        if k.startswith('phone-app/') and f.suffix == '.xml':
            ET.parse(f)
    app = (ROOT / 'phone-app/app/build.gradle.kts').read_text('utf8')
    if not re.search(r'versionName\s*=\s*"1\.6\.7"', app) or not re.search(r'versionCode\s*=\s*43\b', app):
        errors.append("phone version mismatch")
    if args.git:
        tracked = subprocess.check_output(['git','ls-files','-s','-z'],cwd=ROOT)
        entries = {}
        for row in tracked.split(b'\0'):
            if not row:
                continue
            head, path = row.split(b'\t',1)
            mode, oid, stage = head.decode().split()
            name = path.decode('utf8')
            entries[name] = oid
            if mode not in ('100644','100755') or stage != '0':
                errors.append('unexpected index mode ' + name)
        allowed = set(expected) | {LOCK}
        for name in sorted(set(entries) ^ allowed):
            errors.append('index path mismatch ' + name)
        for name in sorted(set(entries) & allowed):
            f = safe(ROOT, name)
            if not f.is_file():
                continue
            data = f.read_bytes()
            if hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest() != entries[name]:
                errors.append('index byte mismatch ' + name)
            if re.search(rb'(?i)(?:wbpk_[a-z0-9_-]{8,}|sk-[a-z0-9_-]{16,}|github_pat_[a-z0-9_]{12,}|gh[pousr]_[A-Za-z0-9]{20,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)',data):
                errors.append('sensitive literal ' + name)
    if args.runtime:
        errors += verify(args.runtime, {**items, MANIFEST:expected[MANIFEST]})
    if errors:
        print('\n'.join(errors),file=sys.stderr)
        return 1
    print(f"OK {lock['baseline']} | source {len(files)} | Android {lock['android_count']} | release entries {len(expected)+1}")
    if args.runtime:
        print(f"OK {len(items)} runtime files + {MANIFEST}")
    return 0

if __name__ == '__main__':
    sys.exit(main())
