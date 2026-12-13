# liturgio-tools

SQL schema and Python tooling for the `liturgio` MySQL database, which
backs chant assignments, liturgical-day calculations, and Mass/Office
proper texts.

## Contents

- `sql/` — DDL scripts that create the `liturgio` schema, plus
  `liturgio.png` (ER diagram). Run in the order below.
- `liturgio_tools/` — Python package:
  - `cli.py` — CLI for liturgical-day lookups, chant search, English GABC
    adaptations, and part assignments (`lookup-day`, `search-chant`,
    `get-chant`, `save-english`, `merge-groups`, `assign`)
  - `fix_missing_scores.py` — recover/regenerate `.gabc` files for chants
    missing scores, from the GregoBase rows of `chants`
  - `upload_english_chants.py` — bulk-load English GABC adaptations into
    `chants` (as `local:<uuid>` rows)
  - `chants_import.py` — import the `gregobase_chants` staging table into
    `chants` (dry run by default; run after every GregoBase scrape, before any
    propers load). Re-imports changed uncurated rows; flags curated ones
  - `gregobase.py` — `load_chants(query)`: query `chants` and
    yield [`gabc-tools`](https://github.com/drj-chantschool/gabc-tools)
    `GBChant` objects
  - `gregobase_sync/` — `gregobase_api_sync.py` mirrors GregoBase's open
    data (nightly export + read-only API) into the `gregobase_chants`
    staging table (then run `chants_import.py`)
  - `translations/` — scrape ICEL Mass-proper translations from
    liturgies.net and load them into `lit_part_sources` (see
    `translations/HANDOFF.md`)
- `examples/melodic_similarity.py` — load chants via
  `liturgio_tools.gregobase.load_chants()`, run
  `gabc_tools.pipeline.MelodicPipeline`, and visualize melodic clusters with
  Bokeh
- `scripts/archive/` — historical one-off scripts kept for reference, not
  part of the maintained CLI

## Install

    pip install -e .
    pip install -e ".[viz]"   # adds bokeh, for examples/melodic_similarity.py

Depends on [`gabc-tools`](https://github.com/drj-chantschool/gabc-tools)
for GABC parsing (`GBChant`, `extract_gabc_body`, `parse_gabc_header`,
`build_gabc_file`).

## Database connection

Credentials come from the OS keyring (service `liturgio-mysql`):
read-only user `liturgio_ro`, read-write user `jcost`. The first
connection prompts for a password and caches it in the keyring; if a
stored password is rejected, it's deleted and you're re-prompted.

## Database setup

Run the SQL files in `sql/` in this order:

1. `make_param_tables.sql` — creates parameter and lookup tables
   (`p_lit_rank`, `p_assignment_authority`, `p_translation_source`, etc.)
   used by later scripts.
2. `make_liturgical_season_tables.sql` — creates and seeds
   `p_liturgical_seasons` (6 rows) and `p_liturgical_subseasons` (17 rows).
3. `make-liturgical-day-name-overrides.sql` — creates and seeds
   `p_liturgical_day_slug_overrides` (title/slug overrides for named days).
4. `apply_p_lit_rank.py` (scripts/) — seeds `p_lit_rank` precedence table.
   **Note:** only the `p_lit_rank` seeding portion is needed now;
   any `liturgical_day` operations in that script are obsolete since
   `liturgical_day` was dropped (step 7c, 2026-06-19).
5. `make-proper-of-saints.sql` — creates and populates `proper_of_saints`
   (saint/feast nodes; required for saint nodes in `lit_epoch`).
6. `make-lit-epoch.sql` — self-contained: generates all day, week,
   subseason, season, mass, and saint nodes plus the parent-child tree.
   Sources day nodes directly from `p_liturgical_subseasons` (no
   `liturgical_day` dependency). Rank rules are inlined.
7. `insert_dates_for_easter.sql` — seeds `dates_for_easter`.
8. `make-proper-of-seasons.sql` — creates and populates `proper_of_seasons`
   by joining `lit_epoch` (kind='day') and `dates_for_easter`.
9. `make-lit-observance-resolved.sql` — creates the resolved observance view.
10. `make-slot-candidate.sql` — creates `chant_group`, `chants`,
    `service_part` and the `v_chant_item` compatibility view. Then fill
    `chants` with `python -m liturgio_tools.chants_import --execute`.
11. `query-daily-mass-parts.sql` — run this after setup to query the parts
    for a given day's Mass or Office.

**Archived (no longer part of the build):**
- `sql/archive/make-liturgical-day.sql` — superseded; day-generation logic
  is now inlined in `make-lit-epoch.sql`.
- `sql/archive/set-liturgical-day-ranks.sql` — superseded; rank rules are
  now inlined in `make-lit-epoch.sql`.

Prerequisites not created in this repo:

- `p_liturgical_subseasons` must already exist (step 2 above) before running
  `make-lit-epoch.sql`.
- `dates_for_easter` must already exist before running
  `insert_dates_for_easter.sql`; that file only inserts rows.
- `gregobase_chants` (the GregoBase staging table) must already exist
  before running `liturgio_tools.chants_import`.

## CLI usage

    python -m liturgio_tools.cli lookup-day --date YYYY-MM-DD [--jurisdiction UNIVERSAL]
    python -m liturgio_tools.cli search-chant --incipit TEXT --part PART_CODE
    python -m liturgio_tools.cli get-chant --chant-group-id N [--gregobase-id N]
    python -m liturgio_tools.cli save-english --chant-group-id N --gabc-file PATH --source CODE [--source-citation TEXT] [--is-exact 0|1] [--notes TEXT] [--derived-from UID]
    python -m liturgio_tools.cli merge-groups --keep N --merge N [--force]
    python -m liturgio_tools.cli assign --part-code CODE --season SEASON --subseason SUBSEASON --wknum N --chant-group-id N --authority CODE [--jurisdiction UNIVERSAL] [--wkday 1-7] [--seq N] [--cycle-sun 0|1|2] [--cycle-wk 0|1] [--notes TEXT]

(or, after `pip install -e .`: `liturgio-tools lookup-day ...`)

## Translations pipeline

Scrape ICEL Mass-proper translations from liturgies.net into JSON, then
load the JSON into `lit_part_sources` (formerly `lit_part_texts`):

1. `translations/tools/parse_propers.py`, `parse_easter.py`,
   `parse_saints.py` → write `*_propers.json` (gitignored, regenerable —
   network scrape)
2. `translations/load_propers.py`, `load_lit_part_texts.py`,
   `load_saints.py` → load the JSON into `lit_part_sources`

See `translations/HANDOFF.md` for the current status of this pipeline.
