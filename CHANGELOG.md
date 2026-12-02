# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.1.1] - 2026-12-02

### Fixed

- `check.numbers` reads a unit that touches its number (`42mm`, `4.73mm/h`):
  before, the number was skipped or cut, and an invented quantity passed.
- `check.check_signs` compares a number only with facts of the unit written: a
  negative displacement no longer hides a velocity quoted with the wrong sign.
- `record.problems` reports every field of another kind, read from the schema:
  an observation with `values` passed before.
- `record.problems` compares a window of two instants to the second, with
  their zones: 12:00 to 09:00 of the same day passed before.

## [0.1.0] - 2026-12-02

### Added

- `limen_common.http`: `RetryPolicy`, `send` and `send_sync` (extra `[http]`).
- `limen_common.paths`: `data_dir`, `env_name`, `atomic_write`.
- `limen_common.geo`: `Point`, `BBox`, `ITALY`, `haversine_m`.
- `limen_common.stats`: `quantile`, `quantiles`, `rank`.
- `limen_common.danger`: `EFFIS_FWI_CLASSES`, `effis_class`.
- `limen_common.reliability`: `Reliability`, `Level`, `weakest`.
- `limen_common.record`: the open-data record `opendata-record/v2`, moved from
  egms-client: the JSON Schema, typed `Observation`, `Fact`, `Event`, `Layer`
  (with `Source`, `MadeBy`, `Time`, `Trust`, `Quantity`, `Flag`, `Category`),
  `problems`, `validate`, `read`, `from_csv` (extra `[record]` to check) (#1).
- `limen_common.check`: one answer checker with one signature,
  `check_text(text, facts, *, lang, question, rules) -> list[Misquote]`, plus
  `check_signs`, `check_claims` and `fill`; library-specific units and
  direction words are data (`Rules`) (#2).
- `limen_common.facts`: `stamp`, `rounded`, the shared `ANSWER_RULES` and
  `answer_rules` (#2).
- `limen_common.llms`: `Site`, `build`, `main` in place of every library's
  `tools/build_llms.py` (extra `[llms]` for the API pages) (#2).
- `release` workflow: a tag `vX.Y.Z` publishes to PyPI by trusted publishing.
