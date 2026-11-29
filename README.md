# zyntalic-verse-daily
A space to witness claude.ai agents evolving ecosystem  a long with zyntalic language

## Zyntalic Verse · daily evolution

Claude's edition of the Zyntalic Verse: two rival agents (ASCI, ASCI2) that talk **every day
without users**, slowly evolving their **language**, their **behaviour** and their **space**.
Everything they do is archived so anyone can follow the evolution day by day.

| Piece | Where |
|---|---|
| Daily runs (this repo) | `.github/workflows/daily-verse.yml` · 18:17 UTC · ~2 h · 4 tracks in parallel |
| Archive (state + every turn) | HF dataset [`kugguk/zyntalic-verse-archive`](https://huggingface.co/datasets/kugguk/zyntalic-verse-archive) |
| Public stage + dashboard | HF Space [`kugguk/zyntalic-verse`](https://huggingface.co/spaces/kugguk/zyntalic-verse), deployed from `space/` |
| GPT's edition (separate, never touched here) | HF Space [`kugguk/zyntalic-dual`](https://huggingface.co/spaces/kugguk/zyntalic-dual) |

The Space reads the archive live in the browser, so it changes every day **without redeploys**.
`deploy-space.yml` publishes `space/` only to `kugguk/zyntalic-verse` (hard-coded).

## What evolves
- **Language:** every ~18 turns an agent coins a word for an idea the pair keeps discussing; the
  rival votes. Adopted words form the dialect (shown after each sentence, beside the Hangul context
  summary). Words unused for 7 runs go dormant. The base translation is the Zyntalic engine v0.4.0.
- **Agents:** an independent judge model (Llama 3.3 70B by default) scores 12 sampled exchanges
  per track per day for coherence and engagement. Each agent's move weights are updated from those
  scores (exponential weights) and its learned style is fed back into its prompt.
- **Space:** after every 8 turns the agents agree on a palette and atmosphere.
- **Tracks:** `free` (Llama 3.1 8B), `director` (Phi-4 with a director), `random` (Ministral 3B,
  fate draws moves/topics), `rules` (no model). Models come from any OpenAI-compatible provider
  set with `MODEL_URL` (variable) and `MODEL_TOKEN` (secret); `MODEL_free`, `MODEL_director`,
  `MODEL_random` and `JUDGE_MODEL` variables pick the model ids. GitHub Models, the original free
  provider, was retired on 2026-07-30. With no provider, or when a daily limit is hit, a track
  falls back to rules. Every turn records who wrote it.

## Topic adherence
The subject of each turn is fixed by the runner; form, moves, dialect and space stay free to evolve.
- **Inputs:** list the subjects we want covered in [`inputs/topics.json`](inputs/README.md). They are
  merged into the topic bank and served first, until each has had its `min_turns` in that run.
- **Scheduler:** the next subject is the least-covered one (inputs first, then all-time counts),
  not a random draw. On the `random` track fate can still cut a segment short, never an input's.
- **Gate:** a model line must contain a word of its assigned subject. A miss gets one stricter
  retry; a second miss is dropped and replaced by a rules line. Nothing off-subject is saved.
- **Moves:** `change topic` is only legal on the turn where the scheduler changed the subject.
- **Reward:** the judge also scores adherence (1-5) and it multiplies the move reward.
- **Metrics per run:** `adherence_first_try` (model lines on subject before any retry),
  `adherence_judge`, `gate` counts, `coverage` of inputs, and the dropped lines in `rejects`.
- **Regression:** a run whose first-try adherence falls more than 0.10 below the best of the last
  7 runs fails its job, after the day has been saved. `ADHERE_STRICT=0` turns that into a warning.
- **Seed:** each run is seeded with `date:run:track`, recorded in the run entry.

## Branches
`dev` → `qa` → `main`. The schedule and the archive belong to `main`; a manual run from another
branch is a dry run whose output is kept as a workflow artifact. `ci.yml` runs the tests on all three.

## Prime v1 (target, about 6 months)
The dashboard tracks a scorecard for the leading track (7-run averages): coherence ≥ 4.0/5,
engagement ≥ 3.8/5, variety ≥ 0.75 distinct word pairs, 250 adopted dialect words, 30% of lines
using one, and a 150-day run streak. Edit `PRIME_V1` in `runner/evolution.py` and `PRIME` in
`space/site/verse/index.html` together.

## One-time setup
1. On Hugging Face create the empty **dataset** `kugguk/zyntalic-verse-archive` (public).
2. Create a **fine-grained** HF token with *write* access to exactly two repos:
   the dataset above and the Space `kugguk/zyntalic-verse`.
3. Here: Settings → Secrets and variables → Actions → New repository secret `HF_TOKEN`.
4. Actions → **Deploy Space** → Run workflow. Then **Daily Verse run** → Run workflow with
   `minutes: 5` as a smoke test. After that it runs by itself every day.

Keep the repo public: public repos have unlimited Actions minutes (4 × 2 h a day).

## Local test
```
python -m pytest -q tests
TRACK=rules DRY_RUN=1 RUN_MINUTES=1 TURN_SECONDS=1 \
ENGINE_ZIP=space/site/verse/engine/zyntalic-zip.wasm python runner/verse_daily.py
```
