# JAMLIN Core

A score is a performance, not an instruction checklist. Play original music or supplied authorized material. Optional tools never impose genres, quality grades, approval or composition rules.

- `instrument.py describe`, `effects`, `studio`, `contract.json`: live engines, legacy normalized effects, named studio processor units, and commands. `score.schema.json` remains score/0.8-compatible. Validate then render a new directory. Use `take` to freeze humanization.
- Compose or edit directly. If useful: `compose.py genres|generate|score|reflect`, `music.py`, `midi_io.py`, `control.py`. Scores remain freely editable. `studio-probe.json` is a tiny original example, not a template requirement.
- Effects are independent DAG nodes. Use named params, per-unit automation and sidechains, mix/dry routing, the existing network for delayed feedback and source/curve tools. `studio` includes optional precision processors; old effects retain behavior. Explicit tails; no forced limiter or normalization.
- `meter.py compare` or `ab` on authorized local raw files measures and matches level. `soundcheck` flags sparse banks or incomplete amp routes. Numbers aren't listening. Do not infer aesthetic quality from tests. Try another take or reference, ignore advice intentionally.
- No implicit downloads, bundled samples, models or plugin frameworks. `external_sounds.py`, sample catalogs and `research10.json` give external source routes. Use only authorized local sounds/models. Signalsmith builds on demand with C++17; NAM and Basic Pitch are separately installed optional tools. No arbitrary executable paths in scores.
- Preserve exact bypass, scores, attribution, failure bounds and test evidence. `instrument.py selftest` and `baseline-test` test native behavior; `coverage.py` checks capability evidence. All research is optional; no copied GPL/AGPL algorithms, no certification or auditory claims.
