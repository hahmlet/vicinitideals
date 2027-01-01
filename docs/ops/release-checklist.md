# Release Readiness Checklist

Use this go/no-go checklist before marking any release as `Released` in Plane. This is a **manual process gate**, not an automated workflow.

> A release should not move forward until every required item is checked off or a waiver is explicitly documented with an owner and rationale.

Optional helper: `python -m app.scripts.check_promotion_gates --environment staging --json` can be used to collect test/lint/compose/migration evidence, but the final go/no-go decision still requires human review.

## Release Metadata

- **Release name / tag:** 
- **Date:** 
- **Owner:** 
- **Branch / commit:** 
- **Plane work items included:** 
- **Notes / waivers:** 

---

## Testing Gate

- [ ] `python -m pytest tests/ -q` reports `0` failures (excluding any known pre-existing scraper failure, which must have its own open ticket)
- [ ] No new test failures are introduced compared to the previous release baseline
- [ ] Benchmark fixture tests pass: `tests/exporters/test_benchmark_fixtures.py`

## Code Quality Gate

- [ ] `ruff check vicinitideals/` reports `0` errors
- [ ] No new `TODO`, `FIXME`, or `HACK` comments are introduced in this release's diff

## Database Gate

- [ ] `alembic upgrade head` succeeds on a clean staging database
- [ ] Downgrade is tested if any migration in the release is destructive

## FLATS Gate (every release that changes FLATS colours)

- [ ] **Buildings over two lots (FOLLOWUPS 632, 669).** On 137, after the assign and before the bundle:
  1. `cp flats/config/building_across.csv <work>/building_across.csv`
  2. `python scripts/flats_building_across.py <assign>/lots.parquet <raw>/taxlots.geojson /root/occ_build/footprints/footprints.geojsonl.gz --out <work>/building_across.csv` (about 1 minute; it looks at every GREEN lot, whoever owns the lot next door, and keeps the pairs already read)
  3. Its last line names each new pair. Read each on three photos with the lot lines drawn (the winter and two summer ones: a tall building leans, so one photo is never enough), and change `look` to `held` (3 ft or more over, or hidden by trees; give the lot a row in `flats/config/across_holds.csv`), `one_home` or `clear`, with a note. This lot's own building 3 to 5 ft over, no shared wall, is `clear` with a row in `flats/config/reader_notes.csv` (item 669)
  4. Commit the file, then assign again. A pair left at `look` is safe: the lot stays YELLOW
- [ ] **City complaints about cars (FOLLOWUPS 621, 638), Portland.** On any PC, over EVERY new GREEN of the release (it was left to a reader by hand before release 46, and 18 car yards reached the readers on no list):
  1. `python scripts/flats_city_cases.py <new greens: tlid, address, place> --out <work>/hits.csv` (about 3 minutes; the output names people at times and is not committed)
  2. Read each lot marked `strong` and not `known`, those with `work` first. Car work, sales or a yard of wrecks: a row in `flats/config/retail_land.yaml` (held). One old complaint and a tidy lot: a row in `flats/config/car_cases.csv` (a note)
- [ ] **Shifted lot map (FOLLOWUPS 662).** On 137, after the assign and before the bundle:
  1. `cp flats/config/map_shift_blocks.csv <work>/map_shift_blocks.csv`
  2. `python scripts/flats_map_shift.py <assign>/lots.parquet <raw>/taxlots.geojson /root/occ_build/footprints/footprints.geojsonl.gz --before <last release's assign>/lots.parquet --out <work>/map_shift_blocks.csv` (about 4 minutes for 900 lots, under 200 MB; it measures the GREEN lots that are new since the last release)
  3. Its last line names each lot left at `look`. Read each on the photos with the lot moved by `east_ft`/`north_ft` onto the true ground. Set `read` and give the lot a row in `flats/config/map_shift.csv` (`block_shifted` or `shifted` for the note, `still_over` where the plan lands on a neighbour's ground), or `outlines` where the fences follow the county's own line
  4. Commit both files, then assign again. A lot left at `look`, or never measured in an area that is shifted, is safe: it stays YELLOW
- [ ] No row of `flats/config/building_across.csv` in the commit that ships has the status `look`, or the ship note names it

## Documentation Gate

- [ ] `CHANGELOG.md` is updated with this release's changes
- [ ] Any new endpoints are documented in `docs/api/examples/`

## Plane Gate

- [ ] All work items included in this release are in the `Ready for Release` state
- [ ] There are no open P0 security items remaining in the hardening backlog

---

## Final Go / No-Go Decision

- [ ] **GO** — release approved
- [ ] **NO-GO** — release blocked

### Sign-off

- **Reviewed by:** 
- **Decision timestamp:** 
- **Blocking issues / follow-ups:** 
