# Dota Forge data

Public data files for the Dota Forge app, refreshed by GitHub Actions and
served from `raw.githubusercontent.com`. Many players can't reach OpenDota
directly (it sits behind Cloudflare, which some ISPs throttle), and it can
take several seconds to answer; a static copy here loads in well under one.

| File | Source | Refreshed |
|---|---|---|
| `data/heroStats.json` | [OpenDota `/api/heroStats`](https://docs.opendota.com/), as is | daily |
| `data/hero_matchups.bin` | built from OpenDota `/api/publicMatches` (last 14 days, 3 rank brackets), sealed | weekly |
| `data/manifest.json` | hero ids Valve lists, and what below is newer (hashes, dates) | when a hero is added |
| `data/game_text/<lang>.bin` | Valve's own text in en/vi/ru/ja/zh ([dota2.com datafeed](https://www.dota2.com/datafeed/herolist?language=english)), sealed | when a hero is added, or by hand |
| `data/heroes/{portraits,renders}/<id>.webp` | Valve's hero art, for heroes newer than the app's bundle | when a hero is added |
| `data/hero_threat_tags.json` | the app's reviewed tags, plus a damage tag for a new hero (`scripts/auto_threat_tags.py`) | when a hero is added |

A run that gets a bad or partial response keeps the previous file.

Data comes from [OpenDota](https://www.opendota.com/) and Valve (dota2.com).

Repository secrets:
- `PACK_KEY` (required by the matrix and new-hero workflows): seals the matrix the way the
  app opens it (gzip, then AES-256-GCM).
- `OPENDOTA_API_KEY` (optional): raises OpenDota's rate limits.

## Running by hand

```
python3 scripts/fetch_hero_stats.py
python3 scripts/build_matchup_matrix.py --out build/hero_matchups.json \
    --hero-stats data/heroStats.json --cache build/matchup_pages
PACK_KEY=... python3 scripts/seal_pack.py build/hero_matchups.json data/hero_matchups.bin
```

The "New hero" workflow runs daily: it compares Valve's hero list with
`data/manifest.json` and only builds when a hero was added (then it also
starts the matrix). Run it by hand with "force" to rebuild the game text
after a patch.

All workflows can also be started from the Actions tab (Run workflow).
