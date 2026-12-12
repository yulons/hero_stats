#!/usr/bin/env python3
"""Rebuild assets/heroes/portraits/<hero id>.webp (small 16:9 hero art).

Run when heroes are added:  python3 scripts/build_hero_portraits.py

The portraits in the picker, Draft slots and lists came from Valve's CDN,
which is throttled in some regions (RU): tiles stayed empty. They are
shipped instead as 256x144 WebP, ~6 KB each. A hero missing here falls
back to its network portrait in the app, then to its initials.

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
OUT = os.path.join(ROOT, 'assets', 'heroes', 'portraits')
CACHE = os.path.join(ROOT, 'build', 'hero_portraits_cache')
URL = 'https://cdn.cloudflare.steamstatic.com/apps/dota2/images/dota_react/heroes/{}.png'
UA = {'User-Agent': 'Mozilla/5.0 (dota-forge hero portraits builder)'}
SIZE = (256, 144)
QUALITY = 80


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
        image = Image.open(src).convert('RGB').resize(SIZE, Image.LANCZOS)
        dst = os.path.join(OUT, f"{hero['id']}.webp")
        image.save(dst, 'WEBP', quality=QUALITY, method=6)
        total += os.path.getsize(dst)
    print(f'{len(heroes) - len(missing)} portraits, {total / 1024 / 1024:.2f} MB')
    for line in missing:
        print('missing', line, file=sys.stderr)
    return 1 if missing else 0


if __name__ == '__main__':
    sys.exit(main())
