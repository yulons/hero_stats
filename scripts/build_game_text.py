#!/usr/bin/env python3
"""Rebuild data_src/game_text/<lang>.json (Valve's own translations of hero
names and lore, abilities, talents and items) for vi/ru/ja/zh, plus en.json
with the ability notes dotaconstants lacks.

Run after each Dota patch:  python3 scripts/build_game_text.py
then seal it:               dart run tool/pack_assets.dart

Source: the dota2.com datafeed (herodata / itemdata per language), i.e. the
text players see in their game client, so wording matches the community.
English stays on dotaconstants (bundled + refreshed online) apart from the
ability notes; the app swaps in the other strings when the UI language
isn't English.

Valve's text carries placeholders (%duration%, {s:value}, $str); they are
filled here from the same record's special values, so the app gets plain
text. A string that still has an unresolved placeholder, or that Valve has
not translated yet (identical to English), is dropped, and the app falls
back to English for it. The report at the end lists those gaps.

Downloads are cached in build/game_text_cache/ for 36 h, so a stopped run
resumes and a rerun only rebuilds.
"""

import concurrent.futures
import html
import json
import os
import re
import sys
import time
import urllib.request

# DATA_ROOT: the data mirror's GitHub Action runs this in a work folder.
ROOT = os.environ.get('DATA_ROOT') or os.path.join(os.path.dirname(__file__), '..')
OUT = os.path.join(ROOT, 'data_src', 'game_text')
CACHE = os.path.join(ROOT, 'build', 'game_text_cache')
UA = {'User-Agent': 'Mozilla/5.0 (dota-forge game text builder)'}
LANGS = {'en': 'english', 'vi': 'vietnamese', 'ru': 'russian', 'zh': 'schinese', 'ja': 'japanese'}
FEED = 'https://www.dota2.com/datafeed'
CACHE_TTL = 36 * 3600


def fetch(url, path, delay=0.25):
    fresh = os.path.exists(path) and time.time() - os.path.getmtime(path) < CACHE_TTL
    if not fresh:
        for attempt in range(4):
            try:
                data = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read()
                json.loads(data)
                break
            except Exception as e:  # noqa: BLE001 - retry any network/JSON failure
                if attempt == 3:
                    raise RuntimeError(f'{url}: {e}') from e
                time.sleep(2 * (attempt + 1))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as f:
            f.write(data)
        time.sleep(delay)
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def download_language(code, hero_ids, item_ids):
    lang = LANGS[code]
    heroes, items = {}, {}
    for hid in hero_ids:
        data = fetch(f'{FEED}/herodata?language={lang}&hero_id={hid}',
                     os.path.join(CACHE, lang, f'hero_{hid}.json'))
        heroes[hid] = data['result']['data']['heroes'][0]
    for n, iid in enumerate(item_ids, 1):
        data = fetch(f'{FEED}/itemdata?language={lang}&item_id={iid}',
                     os.path.join(CACHE, lang, f'item_{iid}.json'))
        found = data['result']['data'].get('items') or []
        if found:
            items[iid] = found[0]
    print(f'{code}: {len(heroes)} heroes, {len(items)} items', flush=True)
    return {'heroes': heroes, 'items': items}


def download():
    """Returns {lang: {'heroes': {id: hero}, 'items': {id: item}}}.

    One thread per language, so the feed sees five requests at a time.
    """
    herolist = fetch(f'{FEED}/herolist?language=english', os.path.join(CACHE, 'herolist.json'))
    hero_ids = sorted(h['id'] for h in herolist['result']['data']['heroes'])
    itemlist = fetch(f'{FEED}/itemlist?language=english', os.path.join(CACHE, 'itemlist.json'))
    item_ids = sorted(i['id'] for i in itemlist['result']['data']['itemabilities']
                      if i.get('name_english_loc') and not i['name'].startswith('item_recipe_'))
    with concurrent.futures.ThreadPoolExecutor(len(LANGS)) as pool:
        jobs = {code: pool.submit(download_language, code, hero_ids, item_ids) for code in LANGS}
        return {code: job.result() for code, job in jobs.items()}


D2VPKR = 'https://raw.githubusercontent.com/dotabuff/d2vpkr/master/dota/resource/localization'
KV_LINE = re.compile(r'^\s*"([^"]+)"\s+"((?:[^"\\]|\\.)*)"', re.M)

# dotaconstants' English behavior / damage type labels -> Valve's UI keys.
BEHAVIOR_KEYS = {
    'Passive': 'DOTA_ToolTip_Ability_Passive',
    'No Target': 'DOTA_ToolTip_Ability_NoTarget',
    'Unit Target': 'DOTA_ToolTip_Ability_Target',
    'Point Target': 'DOTA_ToolTip_Ability_Point',
    'Channeled': 'DOTA_ToolTip_Ability_Channeled',
    'Autocast': 'DOTA_ToolTip_Ability_AutoCast',
    'Aura': 'DOTA_ToolTip_Ability_Aura',
    'Toggle': 'DOTA_ToolTip_Ability_Toggle',
    'Physical': 'DOTA_ToolTip_Damage_Physical',
    'Magical': 'DOTA_ToolTip_Damage_Magical',
    'Pure': 'DOTA_ToolTip_Damage_Pure',
}

# %abilitycooldown% and friends live in the record's own arrays.
BUILTIN_VALUES = {
    'abilitycooldown': 'cooldowns',
    'abilitymanacost': 'mana_costs',
    'abilityduration': 'durations',
    'abilitycastrange': 'cast_ranges',
    'abilitycastpoint': 'cast_points',
    'abilitychanneltime': 'channel_times',
    'abilitydamage': 'damages',
}


def kv_file(name, lang):
    """Valve's UI localization file (via d2vpkr) as {key: value}."""
    path = os.path.join(CACHE, 'loc', f'{name}_{lang}.txt')
    fresh = os.path.exists(path) and time.time() - os.path.getmtime(path) < CACHE_TTL
    if not fresh:
        data = urllib.request.urlopen(urllib.request.Request(
            f'{D2VPKR}/{name}_{lang}.txt', headers=UA), timeout=120).read()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as f:
            f.write(data)
    with open(path, encoding='utf-8-sig') as f:
        text = f.read()
    out = {}
    for key, value in KV_LINE.findall(text):
        out.setdefault(key, value.replace('\\"', '"').replace('\\n', '\n'))
    return out


def clean(text):
    """Valve's tooltip markup -> plain text with newlines."""
    text = re.sub(r'<br\s*/?>', '\n', text or '', flags=re.I)
    text = re.sub(r'<[^>]+>', '', text)
    text = html.unescape(text).replace('\r', '')
    lines = [re.sub(r'[ \t]+', ' ', line).strip() for line in text.split('\n')]
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip()


def fmt_number(v):
    v = round(float(v), 2)
    return str(int(v)) if v == int(v) else f'{v:g}'


def fmt_values(values, signed):
    if not values:
        return None
    values = [abs(v) for v in values] if signed else list(values)
    if all(v == values[0] for v in values):
        values = values[:1]
    return '/'.join(fmt_number(v) for v in values)


class Resolver:
    """Fills %name% / {s:name} placeholders from special values."""

    def __init__(self, record, extra=(), variant=None):
        self.values = {}
        # A talent's {s:bonus_x} is the bonus it adds to value x of one of the
        # hero's abilities, listed under that value's `bonuses`.
        for rec in extra:
            for sv in rec.get('special_values', []):
                for bonus in sv.get('bonuses') or []:
                    if bonus.get('name') == record.get('name'):
                        self.values.setdefault(sv['name'].lower(), [bonus['value']])
        # Only the talent's own values: the abilities' base values would read
        # as the talent's bonus.
        for rec in [record] if record.get('type') == 2 else [record, *extra]:
            for sv in rec.get('special_values', []):
                vals = sv.get('values_float') or []
                if variant and sv.get(f'values_{variant}'):
                    vals = sv[f'values_{variant}']
                self.values.setdefault(sv['name'].lower(), vals)
            for key, field in BUILTIN_VALUES.items():
                if any(rec.get(field) or []):
                    self.values.setdefault(key, rec[field])
        self.missing = False

    def lookup(self, name):
        name = name.lower()
        bare = re.sub(r'^bonus_', '', name)
        for candidate in (name, bare, re.sub(r'_tooltip$', '', name), name + '_tooltip'):
            if candidate in self.values:
                return self.values[candidate]
        return None

    def fill(self, text):
        if not text:
            return ''

        def sub(m):
            if m.group(0) == '%%':
                return '%'
            values = self.lookup(m.group(1) or m.group(2))
            signed = m.start() > 0 and m.string[m.start() - 1] in '+-'
            out = fmt_values(values, signed) if values is not None else None
            if out is None:
                self.missing = True
                return m.group(0)
            return out

        return re.sub(r'%%|%([A-Za-z_0-9]+)%|\{s:(?:bonus_)?([A-Za-z_0-9]+)\}', sub, text)


def resolved(text, record, extra=(), variant=None, report=None):
    r = Resolver(record, extra, variant)
    out = clean(r.fill(text))
    if r.missing:
        if report is not None:
            report['unresolved'] += 1
        return ''
    return out


def item_abilities(desc):
    """'<h1>Active: Avatar</h1> text…' -> [{type, title, description}]."""
    parts = re.split(r'<h1>(.*?)</h1>', desc or '', flags=re.S)
    out = []
    for i in range(1, len(parts), 2):
        header = clean(parts[i])
        body = clean(parts[i + 1])
        m = re.match(r'([^:：]+)[:：]\s*(.+)', header)
        kind, title = (m.group(1).strip(), m.group(2).strip()) if m else ('', header)
        if body:
            out.append({'type': kind, 'title': title, 'description': body})
    return out


def item_attribs(item, variables):
    out = []
    for sv in item.get('special_values', []):
        heading = clean(re.sub(r'\$([a-z_]+)', lambda m: variables.get(m.group(1), m.group(0)),
                               sv.get('heading_loc') or ''))
        value = fmt_values(sv.get('values_float'), True)
        if not heading or value is None or '$' in heading:
            continue
        if sv.get('is_percentage'):
            value += '%'
        if heading[0] in '+-':
            out.append(f'{heading[0]} {value} {heading[1:].strip()}')
        else:
            out.append(f'{heading} {value}')
    return out


def build_terms(lang):
    dota = kv_file('dota', lang)
    abilities = kv_file('abilities', lang)
    terms = {}
    for english, key in BEHAVIOR_KEYS.items():
        value = clean(dota.get(key, ''))
        if value:
            terms[english] = value[:1].upper() + value[1:]
    # Generic stat headers ("CAST RANGE:"): the most common translation of
    # each English header across all ability tooltips.
    en_abilities = kv_file('abilities', 'english')
    votes = {}
    for key, english in en_abilities.items():
        if not key.startswith('DOTA_Tooltip_ability_') or not english.endswith(':'):
            continue
        local = clean(abilities.get(key, ''))
        if local:
            votes.setdefault(english.strip(), {}).setdefault(local, 0)
            votes[english.strip()][local] += 1
    # Only headers the app can show (dotaconstants' ability attributes).
    used = set()
    with open(os.path.join(ROOT, 'assets', 'data', 'dotaconstants_abilities.json'), encoding='utf-8') as f:
        for ability in json.load(f).values():
            used |= {a.get('header', '').strip() for a in ability.get('attrib') or []}
    for english, counts in votes.items():
        if english in used:
            terms.setdefault(english, max(counts, key=counts.get))
    variables = {key[len('dota_ability_variable_'):]: clean(value)
                 for key, value in abilities.items() if key.startswith('dota_ability_variable_')}
    return terms, variables


def untranslated(local, english):
    """Valve ships English text in a language it hasn't translated yet."""
    return bool(local) and local == english and len(re.findall(r'[A-Za-z]', local)) > 20


def ability_notes(a, en_a, report):
    """Valve's usage notes ("Illusions burn 25% of the mana"), resolved.
    Untranslated ones are dropped: English notes come from the en pack."""
    en_notes = [resolved(n, en_a) for n in en_a.get('notes_loc', [])]
    out = []
    for i, note in enumerate(a.get('notes_loc', [])):
        text = resolved(note, a, report=report)
        if untranslated(text, en_notes[i] if i < len(en_notes) else ''):
            report['untranslated'] += 1
            continue
        if text:
            out.append(text)
    return out


_CONSTANTS = None


def lacks_constants_desc(name):
    """True when dotaconstants has no description for ability [name], as for
    a hero in its first days (Bex & Bogg had none for a week)."""
    global _CONSTANTS
    if _CONSTANTS is None:
        with open(os.path.join(ROOT, 'assets', 'data', 'dotaconstants_abilities.json'),
                  encoding='utf-8') as f:
            _CONSTANTS = json.load(f)
    return not ((_CONSTANTS.get(name) or {}).get('desc') or '').strip()


def build_english(data, report):
    """English keeps dotaconstants for everything else; Valve's ability
    notes are the one thing it doesn't carry, and its descriptions only for
    abilities dotaconstants has none for yet."""
    abilities = {}
    for hero in data['en']['heroes'].values():
        for a in hero['abilities'] + hero.get('facet_abilities', []):
            record = {}
            notes = [n for n in (resolved(n, a, report=report) for n in a.get('notes_loc', [])) if n]
            if notes:
                record['notes'] = notes
            if lacks_constants_desc(a['name']):
                desc = resolved(a.get('desc_loc'), a, report=report)
                if desc:
                    record['desc'] = desc
            if record:
                abilities[a['name']] = record
    return {'_source': 'dota2.com datafeed; built by scripts/build_game_text.py',
            'abilities': abilities}


def build_language(code, data, report):
    english = data['en']
    local = data[code]
    terms, variables = build_terms(LANGS[code])
    out = {'_source': 'dota2.com datafeed + Valve UI localization (d2vpkr); built by '
                      'scripts/build_game_text.py', 'heroes': {}, 'abilities': {}, 'items': {}}

    def keep(text, en_text):
        if untranslated(text, en_text):
            report['untranslated'] += 1
            return ''
        return text

    for hid, hero in local['heroes'].items():
        en_hero = english['heroes'].get(hid, {})
        kit = hero['abilities'] + hero.get('facet_abilities', [])
        en_kit = {a['name']: a for a in en_hero.get('abilities', []) + en_hero.get('facet_abilities', [])}
        entry = {'bio': keep(clean(hero.get('bio_loc')), clean(en_hero.get('bio_loc')))}
        # Only names that differ: vi/ru keep the English hero names in-game.
        if clean(hero.get('name_loc')) != clean(en_hero.get('name_loc')):
            entry['name'] = clean(hero.get('name_loc'))

        for a in kit:
            en_a = en_kit.get(a['name'], {})
            en_heads = {sv['name']: clean(sv.get('heading_loc')) for sv in en_a.get('special_values', [])}
            headers = {}
            for sv in a.get('special_values', []):
                en_head, head = en_heads.get(sv['name']), clean(sv.get('heading_loc'))
                if en_head and head and en_head != head:
                    headers[en_head] = head
            en_desc = resolved(en_a.get('desc_loc'), en_a)
            desc = keep(resolved(a.get('desc_loc'), a, report=report), en_desc)
            # Not translated yet and dotaconstants has nothing to fall back
            # on (a new hero): Valve's English beats "No description".
            if not desc and lacks_constants_desc(a['name']):
                desc = en_desc
            record = {
                'name': clean(a.get('name_loc')),
                'desc': desc,
                'lore': keep(clean(a.get('lore_loc')), clean(en_a.get('lore_loc'))),
                'headers': headers,
                'notes': ability_notes(a, en_a, report) if code != 'en' else [],
            }
            out['abilities'][a['name']] = {k: v for k, v in record.items() if v}

            for variant in ('scepter', 'shard'):
                if variant in entry:
                    continue
                if a.get(f'ability_has_{variant}') and a.get(f'{variant}_loc'):
                    desc = resolved(a[f'{variant}_loc'], a, variant=variant, report=report)
                elif a.get(f'ability_is_granted_by_{variant}'):
                    desc = resolved(a.get('desc_loc'), a, report=report)
                else:
                    continue
                if desc:
                    entry[variant] = {'name': clean(a.get('name_loc')), 'desc': desc}

        talents = {}
        for t in hero.get('talents', []):
            text = resolved(t.get('name_loc'), t, extra=kit, report=report)
            if text:
                talents[t['name']] = text
        entry['talents'] = talents
        out['heroes'][str(hid)] = {k: v for k, v in entry.items() if v}

    for iid, item in local['items'].items():
        en_item = english['items'].get(iid, {})
        desc = Resolver(item).fill(item.get('desc_loc') or '')
        abilities = item_abilities(desc)
        if '%' in ''.join(a['description'] for a in abilities if re.search(r'%[a-z_]+%', a['description'])):
            report['unresolved'] += 1
            abilities = []
        en_abilities = item_abilities(Resolver(en_item).fill(en_item.get('desc_loc') or ''))
        if abilities and [a['description'] for a in abilities] == [a['description'] for a in en_abilities] \
                and any(untranslated(a['description'], a['description']) for a in abilities):
            report['untranslated'] += 1
            abilities = []
        notes = '\n'.join(filter(None, (resolved(n, item, report=report) for n in item.get('notes_loc', []))))
        en_notes = '\n'.join(filter(None, (resolved(n, en_item) for n in en_item.get('notes_loc', []))))
        record = {
            'key': item['name'].removeprefix('item_'),
            'name': clean(item.get('name_loc')),
            'abilities': abilities,
            'attribs': item_attribs(item, variables),
            'notes': keep(notes, en_notes),
            'lore': keep(clean(item.get('lore_loc')), clean(en_item.get('lore_loc'))),
        }
        out['items'][str(iid)] = {k: v for k, v in record.items() if v}

    fill_from_localization(out['abilities'], LANGS[code], report)
    out['terms'] = terms
    return out


def fill_from_localization(abilities, lang, report):
    """Abilities the hero datafeed leaves out (sub-casts such as Spectre's
    Reality, Kunkka's Return, Shadowraze 2/3) but the app lists: their name
    and description straight from Valve's localization file, %value%
    placeholders filled from dotaconstants' attribute values. One it can't
    fill is left out, not half shown."""
    with open(os.path.join(ROOT, 'assets', 'data', 'dotaconstants_hero_abilities.json'),
              encoding='utf-8') as f:
        wanted = {a for hero in json.load(f).values() for a in hero.get('abilities', [])}
    with open(os.path.join(ROOT, 'assets', 'data', 'dotaconstants_abilities.json'),
              encoding='utf-8') as f:
        constants = json.load(f)

    def fill(text, name):
        values = {}
        for attr in (constants.get(name) or {}).get('attrib') or []:
            value = attr.get('value')
            if attr.get('key') and value not in (None, ''):
                values[attr['key'].lower()] = '/'.join(value) if isinstance(value, list) else str(value)
        text = re.sub(r'%([A-Za-z_]+)%', lambda m: values.get(m.group(1).lower(), m.group(0)), text)
        return text.replace('%%', '%')
    local = kv_file('abilities', lang)
    english = kv_file('abilities', 'english')
    for name in sorted(wanted - abilities.keys()):
        key = f'DOTA_Tooltip_ability_{name}'
        record = {}
        title = clean(local.get(key, ''))
        if title and title != clean(english.get(key, '')):
            record['name'] = title
        desc = fill(clean(local.get(key + '_Description', '')), name)
        if desc and not re.search(r'%[A-Za-z_]+%', desc) \
                and not untranslated(desc, clean(english.get(key + '_Description', ''))):
            record['desc'] = desc
        elif desc:
            report['unresolved'] += 1
        if record:
            abilities[name] = record


def main():
    data = download()
    if '--download-only' in sys.argv:
        return
    os.makedirs(OUT, exist_ok=True)
    for code in LANGS:
        report = {'unresolved': 0, 'untranslated': 0}
        result = build_english(data, report) if code == 'en' else build_language(code, data, report)
        result['_built'] = time.strftime('%Y-%m-%d')
        path = os.path.join(OUT, f'{code}.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write('\n')
        print(f'{code}: {len(result.get("heroes", {}))} heroes, {len(result["abilities"])} abilities, '
              f'{len(result.get("items", {}))} items, {len(result.get("terms", {}))} terms -> {os.path.relpath(path, ROOT)} '
              f'({os.path.getsize(path) // 1024} KB); dropped {report["unresolved"]} with unresolved '
              f'placeholders, {report["untranslated"]} not yet translated by Valve')


if __name__ == '__main__':
    main()
