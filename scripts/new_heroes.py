#!/usr/bin/env python3
"""New-hero pipeline helpers for .github/workflows/new-hero.yml.

    python3 scripts/new_heroes.py detect      # compare Valve's list to the manifest
    python3 scripts/new_heroes.py seal-text   # seal work/data_src/game_text/*.json
    python3 scripts/new_heroes.py manifest    # rewrite data/manifest.json

data/manifest.json is what the app reads to know which online data is newer
than its bundle:

    {"heroes": [ids Valve lists], "updated": "...",
     "game_text": {"<lang>": {"sha256": <plain JSON hash>, "built": <the pack's
                   _built>, "counts": {"heroes": n, "abilities": n, "items": n}}},
     "art": [hero ids with data/heroes/{portraits,renders}/<id>.webp],
     "threat_tags": {"sha256": ...}}

A pack is resealed only when its plain JSON changed (each seal uses a fresh
nonce, so resealing identical text would churn git and every client's cache).
"""

import datetime
import glob
import hashlib
import json
import os
import subprocess
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')
WORK = os.path.join(ROOT, 'work')
MANIFEST = os.path.join(DATA, 'manifest.json')
VALVE_HEROES = 'https://www.dota2.com/datafeed/herolist?language=english'
LANGS = ('en', 'vi', 'ru', 'ja', 'zh')


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%MZ')


def load_manifest():
    try:
        with open(MANIFEST) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_manifest(manifest):
    with open(MANIFEST, 'w') as f:
        json.dump(manifest, f, indent=1, sort_keys=True)
        f.write('\n')


def valve_hero_ids():
    request = urllib.request.Request(VALVE_HEROES, headers={'User-Agent': 'dotaforge-data'})
    with urllib.request.urlopen(request, timeout=60) as response:
        heroes = json.loads(response.read().decode('utf-8'))['result']['data']['heroes']
    ids = sorted(h['id'] for h in heroes)
    if len(ids) < 120:
        raise ValueError(f'only {len(ids)} heroes from Valve')
    return ids


def output(name, value):
    path = os.environ.get('GITHUB_OUTPUT')
    if path:
        with open(path, 'a') as f:
            f.write(f'{name}={value}\n')
    print(f'{name}={value}')


def detect():
    """Sets `new` (comma-separated ids, may be empty) and `run` (true/false).
    FORCE=true runs the pipeline with no new hero (e.g. after a patch)."""
    known = set(load_manifest().get('heroes', []))
    ids = valve_hero_ids()
    new = [i for i in ids if i not in known] if known else []
    force = os.environ.get('FORCE', '').lower() == 'true'
    output('new', ','.join(map(str, new)))
    output('run', 'true' if new or force else 'false')
    # The art step only needs the new heroes; on a forced run with none new,
    # it rebuilds the art it already publishes.
    with open(os.path.join(DATA, 'heroStats.json')) as f:
        stats = json.load(f)
    wanted = set(new) or set(load_manifest().get('art', []))
    os.makedirs(os.path.join(WORK, 'art', 'assets', 'data'), exist_ok=True)
    with open(os.path.join(WORK, 'art', 'assets', 'data', 'heroStats.json'), 'w') as f:
        json.dump([h for h in stats if h['id'] in wanted], f)


def sha256(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def seal_text():
    manifest = load_manifest()
    text = manifest.setdefault('game_text', {})
    os.makedirs(os.path.join(DATA, 'game_text'), exist_ok=True)
    with open(os.path.join(DATA, 'heroStats.json')) as f:
        hero_count = len(json.load(f))
    for lang in LANGS:
        source = os.path.join(WORK, 'data_src', 'game_text', f'{lang}.json')
        if not os.path.exists(source):
            sys.exit(f'{source} missing; game text build failed')
        with open(source, encoding='utf-8') as f:
            pack = json.load(f)
        counts = {k: len(pack.get(k) or {}) for k in ('heroes', 'abilities', 'items')}
        # A run Valve throttled partway writes a thin pack; never publish one
        # thinner than the last (the app also refuses a pack with fewer
        # heroes than its bundle).
        floor = text.get(lang, {}).get('counts', {})
        if lang != 'en' and counts['heroes'] < hero_count:
            sys.exit(f'{lang}: {counts["heroes"]} heroes, heroStats has {hero_count}; keeping the previous pack')
        thin = [k for k in counts if counts[k] < floor.get(k, 0) * 0.97]
        if thin:
            sys.exit(f'{lang}: {counts} is thinner than the last build {floor}; keeping the previous pack')
        digest = sha256(source)
        target = os.path.join(DATA, 'game_text', f'{lang}.bin')
        if text.get(lang, {}).get('sha256') == digest and os.path.exists(target):
            print(f'{lang}: unchanged')
            continue
        subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'seal_pack.py'), source, target],
                       check=True)
        text[lang] = {'sha256': digest, 'built': pack.get('_built') or now(), 'counts': counts}
    save_manifest(manifest)


def write_manifest():
    manifest = load_manifest()
    manifest['heroes'] = valve_hero_ids()
    portraits = {os.path.basename(p)[:-5] for p in glob.glob(os.path.join(DATA, 'heroes', 'portraits', '*.webp'))}
    renders = {os.path.basename(p)[:-5] for p in glob.glob(os.path.join(DATA, 'heroes', 'renders', '*.webp'))}
    manifest['art'] = sorted(int(i) for i in portraits & renders)
    manifest['threat_tags'] = {'sha256': sha256(os.path.join(DATA, 'hero_threat_tags.json'))}
    manifest['updated'] = now()
    save_manifest(manifest)
    print(json.dumps({k: v for k, v in manifest.items() if k != 'heroes'}, indent=1))


if __name__ == '__main__':
    command = sys.argv[1] if len(sys.argv) > 1 else ''
    {'detect': detect, 'seal-text': seal_text, 'manifest': write_manifest}.get(
        command, lambda: sys.exit(__doc__))()
