#!/usr/bin/env python3
"""Gives every hero missing from data/hero_threat_tags.json a damage tag.

    python3 scripts/auto_threat_tags.py <dir with dotaconstants_*.json>

The tag file is the app's reviewed one (assets/data/hero_threat_tags.json);
only heroes it doesn't list yet (a hero Valve just released) get a tag here,
so the app's counter screen and Draft card have something true to say on day
one. Mechanic tags (pierce BKB, invisibility, ...) are left out: keyword rules
on dotaconstants matched the reviewed tags for only 21-88% of heroes, because
the reviewed file names each hero's headline threat, not every fact. They are
added later from Valve's ability text.

The damage rule, checked against the 59 reviewed heroes whose tags include
one (53 agree; the 6 others are "mixed" vs one side):
  Intelligence hero with any magical ability -> magic_damage
  otherwise a Carry                           -> physical_damage
  otherwise more magical than physical skills -> magic_damage, else physical
"""

import json
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAGS = os.path.join(ROOT, 'data', 'hero_threat_tags.json')
STATS = os.path.join(ROOT, 'data', 'heroStats.json')


def flat(items):
    out = []
    for item in items or []:
        out += flat(item) if isinstance(item, list) else [item]
    return out


def damage_tag(hero, kit, abilities):
    types = Counter(abilities[k].get('dmg_type') for k in kit if k in abilities)
    magical, physical = types['Magical'], types['Physical']
    if hero['primary_attr'] == 'int' and magical:
        return 'magic_damage'
    if 'Carry' in hero.get('roles', []):
        return 'physical_damage'
    return 'magic_damage' if magical > physical else 'physical_damage'


def main():
    constants = sys.argv[1]
    with open(os.path.join(constants, 'dotaconstants_abilities.json')) as f:
        abilities = json.load(f)
    with open(os.path.join(constants, 'dotaconstants_hero_abilities.json')) as f:
        hero_abilities = json.load(f)
    with open(TAGS) as f:
        tags = json.load(f)
    with open(STATS) as f:
        heroes = json.load(f)
    added = []
    for hero in heroes:
        key = str(hero['id'])
        if key in tags['heroes']:
            continue
        kit = [k for k in flat(hero_abilities.get(hero['name'], {}).get('abilities')) if k != 'generic_hidden']
        if not kit:
            print(f"{hero['localized_name']}: no abilities in dotaconstants yet; skipped")
            continue
        tag = damage_tag(hero, kit, abilities)
        tags['heroes'][key] = [{'tag': tag}]
        added.append(f"{hero['localized_name']} ({hero['id']}): {tag}")
    tags['heroes'] = dict(sorted(tags['heroes'].items(), key=lambda kv: int(kv[0])))
    with open(TAGS, 'w') as f:
        json.dump(tags, f, indent=1, ensure_ascii=False)
        f.write('\n')
    print('\n'.join(added) if added else 'every hero already has tags')


if __name__ == '__main__':
    main()
