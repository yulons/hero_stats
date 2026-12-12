#!/usr/bin/env python3
"""Rebuild assets/heroes/renders/<hero id>.webp (large hero art).

Run when heroes are added:  python3 scripts/build_hero_renders.py

Valve's render PNGs are 1440x1440 and ~1.5 MB each, far too heavy to load
over the network on the Draft screen (and the CDN is unreliable in some
regions). They are shipped instead as 600x600 WebP with alpha, ~50 KB each.
A hero missing here falls back to its network portrait in the app.

Hero list: assets/data/heroStats.json (already bundled). Needs Pillow.
"""

import json
import os
import sys
import urllib.request

from PIL import Image

# DATA_ROOT: the data mirror's GitHub Action runs this in a work folder.
ROOT = os.environ.get('DATA_ROOT') or os.path.join(os.path.dirname(__file__), '..')
HEROES = os.path.join(ROOT, 'assets', 'data', 'heroStats.json')
OUT = os.path.join(ROOT, 'assets', 'heroes', 'renders')
CACHE = os.path.join(ROOT, 'build', 'hero_renders_cache')
URL = 'https://cdn.cloudflare.steamstatic.com/apps/dota2/videos/dota_react/heroes/renders/{}.png'
UA = {'User-Agent': 'Mozilla/5.0 (dota-forge hero renders builder)'}
SIZE = 600
QUALITY = 74


def fetch(short_name):
    path = os.path.join(CACHE, short_name + '.png')
    if not os.path.exists(path):
        req = urllib.request.Request(URL.format(short_name), headers=UA)
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = resp.read()
        with open(path, 'wb') as f:
            f.write(data)
    return path


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(CACHE, exist_ok=True)
    heroes = json.load(open(HEROES))
    missing = []
    total = 0
    for hero in heroes:
        short_name = hero['name'].replace('npc_dota_hero_', '')
        try:
            src = fetch(short_name)
        except Exception as e:  # noqa: BLE001 — report and keep going
            missing.append(f"{hero['id']} {short_name}: {e}")
            continue
        image = Image.open(src).convert('RGBA').resize((SIZE, SIZE), Image.LANCZOS)
        dst = os.path.join(OUT, f"{hero['id']}.webp")
        image.save(dst, 'WEBP', quality=QUALITY, method=6)
        total += os.path.getsize(dst)
    print(f'{len(heroes) - len(missing)} renders, {total / 1024 / 1024:.1f} MB')
    for line in missing:
        print('missing', line, file=sys.stderr)


if __name__ == '__main__':
    main()
