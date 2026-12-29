# Lab 1 — BIM Data Pipeline: CI/CD with GitHub Actions, from the pull request to production

Module 1 of the DataMaroc streaming programme. You take a small data pipeline and build **everything a data team
puts around it**, with GitHub Actions only: checks on every pull request, a protected `main`, an image **built once**
and signed, **dev deployed automatically**, **production after a human approval**, a published report, **versioned
releases**, a **one-click rollback** and a **daily production check** that opens an incident issue. No cloud
account needed: the image lives in GitHub Packages (ghcr.io) and production is a GitHub Pages site.

**Business:** BIM (6 stores) sends checkout lines every day. The pipeline turns them into revenue per
day x store x category, quarantines broken lines and refuses to publish when a file is too dirty. It is deliberately
simple: the star is everything around it.

```
 PR ──► pr.yml ── changes ─┬─ app: lint ─► tests (3.11/3.12/3.13) ─► data quality on the real files
                           └─ image: docker build + run the container once
                  gate (the ONE required check of the ruleset)

 merge ──► deploy.yml ── ci ─► build: ghcr.io/<you>/<repo>/bim-pipeline:sha-<commit> + signed provenance (once)
                              ─► deploy dev  : run the image ─► smoke test ─► tag :dev   (automatic)
                              ─► deploy prod : ✋ approval ─► same image ─► smoke test ─► tag :prod
                              ─► publish     : the prod report on GitHub Pages
 tag v1.0.0 ──► release.yml (image tagged v1.0.0, GitHub Release with notes + files, no rebuild)
 button     ──► deploy.yml with image_tag = v1.0.0  (rollback: same path, same approval)
 every day  ──► monitor.yml (is the prod report up and green? if not, an "incident" issue)
```

| Folder | Content |
|---|---|
| `app/` | `bim_pipeline` (extract → clean/quarantine → transform → quality gate → CSV + HTML report), 14 tests, data, Dockerfile |
| `.github/actions/` | 2 composite actions: `setup-python-env` (Python + cache + deps), `run-pipeline` (run the image, summary) |
| `.github/` | `CODEOWNERS`, `dependabot.yml`, `pull_request_template.md` |
| `workflows/` | `pr.yml`, `deploy.yml`, `release.yml`, `monitor.yml` + reusable `_python-ci.yml`, `_deploy.yml` |

The workflows are in `workflows/`, **not** `.github/workflows/`: you switch them on one by one, through pull
requests, exactly like in a team.

## Before you start

- A **GitHub** account. Make the repository **public**: Actions minutes, ghcr.io, Pages and artifact attestations
  are then free.
- On your laptop: Git, Python 3.11+, optionally Docker and the [GitHub CLI](https://cli.github.com) (`gh`).
- Time: ~2 h 30 for everything (Part A alone: 45 min). **Cost: 0 MAD.**

## Part A — CI on every pull request (45 min)

1. **Create your repository.** New empty public repo `bim-pipeline`, then copy the *content* of this folder into it
   (so `app/`, `workflows/` and `.github/` are at the root) and push to `main`.
2. **Run it locally** (optional but recommended):
   ```bash
   cd app
   python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
   pip install -r requirements-dev.txt
   ruff check . && ruff format --check .
   pytest -v --cov                                        # 14 passed, ~91% coverage
   python -m bim_pipeline.pipeline                        # 2749 lines -> 2742 valid, 3 quarantined, 4 duplicates
   open output/index.html                                 # the report production will serve (Windows: start)
   ```
3. **Switch the CI on through a PR.**
   ```bash
   git switch -c add-ci
   mkdir -p .github/workflows
   cp workflows/_python-ci.yml workflows/pr.yml .github/workflows/
   git add .github && git commit -m "ci: add PR checks" && git push -u origin add-ci
   ```
   Open the PR. Watch **PR checks**: `changes` → `app / lint` → `app / test (3.11, 3.12, 3.13)` →
   `app / data-quality`, and `image` in parallel → `gate`. Open the run's **Summary**: the data-quality table and the
   `pipeline-output` artifact are there. Merge.
4. **Protect `main`.** Settings → Rules → Rulesets → New branch ruleset: name `protect-main`, Active, target the
   default branch, ✅ *Require a pull request before merging*, ✅ *Require status checks to pass* → add **`gate`**,
   ✅ *Block force pushes*. Create.
5. **🎯 Challenge 1 — a "harmless" optimisation.** On a branch, in `app/bim_pipeline/pipeline.py` replace
   `df = raw.drop_duplicates(subset=["order_id", "product_id"]).copy()` by `df = raw.copy()`. Open a PR.
   *Guess first: which job turns red?* → `test_resent_lines_are_removed` fails on the 3 Python versions, `gate` is
   red, **Merge is blocked**. Close the PR.
6. **🎯 Challenge 2 — the README-only PR.** Edit only `README.md` in a PR. `app` and `image` are **skipped**, `gate`
   is green, you can merge. Now imagine the ruleset required `app / lint` instead of `gate`: the check would stay
   *Expected — Waiting* forever. That is why `gate` exists (`if: always()`, fails only on failure or cancellation).

## Part B — Build once, deploy dev, approve prod (50 min)

1. **Settings once:**
   - Settings → Actions → General → *Workflow permissions*: keep **Read repository contents** (each workflow asks
     for what it needs in its `permissions:` block).
   - Settings → Pages → *Build and deployment* → Source: **GitHub Actions**.
   - Settings → Environments: create `dev` (no rule) and `prod` with ✅ *Required reviewers* (you) and
     *Deployment branches: Selected → `main`*. (`github-pages` is created by GitHub with the Pages source.)
2. **Switch CD on through a PR.**
   ```bash
   git switch main && git pull && git switch -c add-cd
   cp workflows/deploy.yml workflows/_deploy.yml .github/workflows/
   git add .github && git commit -m "cd: build once, deploy dev and prod" && git push -u origin add-cd
   ```
   The PR runs the PR checks only (Deploy listens to `main`). Merge.
3. **Watch Deploy.** `ci` runs again on `main`, then `build` pushes
   `ghcr.io/<you>/bim-pipeline/bim-pipeline:sha-<commit>` and signs its provenance. `deploy (dev)` pulls the image
   **by digest**, runs it, and the smoke test checks the numbers it produced (summary: *Smoke test `dev`: ✅ ·
   348 rows · 217,988.50 MAD*). `deploy (prod)` **waits**: *Review deployments* → **Approve**. Then `publish` puts
   the report online: open the URL shown on the `github-pages` environment (`https://<you>.github.io/bim-pipeline/`).
4. **Check what you shipped.** Your profile → Packages → `bim-pipeline/bim-pipeline`: one image, three tags
   (`sha-…`, `dev`, `prod`) on the **same digest**. And the signature:
   ```bash
   gh attestation verify oci://ghcr.io/<you>/bim-pipeline/bim-pipeline:prod --owner <you>
   ```
5. **🎯 Challenge 3 — new data arrives.** Branch `data/october-w1`:
   `git mv app/data/incoming/checkout_2026_10_w1.csv app/data/landing/`. *Guess: how many lines will be
   quarantined?* → green (`4 quarantined`, revenue 269,374.00 MAD), merge, approve: the site shows October.
6. **🎯 Challenge 4 — the new store.** Branch `data/october-w2`: move `checkout_2026_10_w2.csv` the same way.
   → **red**: `checkout_2026_10_w2.csv: 18.3% of lines rejected (max 2%)`, 123 lines `unknown store`.
   BIM opened store 7 (Rabat Agdal) and nobody updated the reference data. **Fix it in the same PR**: add
   `7,BIM Rabat Agdal,Rabat,3 Avenue Fal Ould Oumeir` to `app/data/reference/stores.csv` → green
   (4,074 valid lines, 321,289.50 MAD). Data changes go through the same review as code (see `CODEOWNERS`).

## Part C — Releases and rollback (25 min)

1. **Switch the release workflow on** (PR with `workflows/release.yml` copied to `.github/workflows/`, merge,
   approve the deployment).
2. **Release v1.0.0** from the commit that is in production:
   ```bash
   git switch main && git pull
   git tag v1.0.0 && git push origin v1.0.0
   ```
   **Release** checks that the tag is on `main`, adds `v1.0.0` to the existing image (**no rebuild**) and creates a
   GitHub Release with generated notes (your merged PRs) and the report files attached.
3. **Ship a bad version on purpose.** In a PR, change the report title in `app/bim_pipeline/report.py`
   (`<h1>BIM daily revenue</h1>` → `<h1>BIM revenue (beta)</h1>`): green, merge, approve. Production shows the new title.
4. **🎯 Challenge 5 — roll back in 2 minutes.** Actions → **Deploy** → *Run workflow* → `image_tag` = `v1.0.0`.
   `ci` and `build` are skipped, `rollback` finds the image, dev then prod (✋ approve) run **the old image** on the
   current data: the footer of the site shows the old commit. A rollback is a normal deployment, with the same
   checks and the same approval. Then fix forward with a PR (revert the title).

## Part D — Watch production (15 min)

1. Switch `workflows/monitor.yml` on through a PR, merge.
2. Actions → **Monitor production** → *Run workflow*: green, the summary shows the commit in production.
3. **🎯 Challenge 6 — an outage.** Run it again with `file` = `missing.json`: it fails and opens an issue
   **Incident: production report** (label `incident`). Run it with the default value: green, the issue is closed
   automatically. The schedule runs it every day at 06:00 UTC.

## Part E — Clean up (5 min)

Settings → Pages → *Unpublish site*; your profile → Packages → `bim-pipeline/bim-pipeline` → *Delete package*;
optionally delete the repository. Nothing else exists: there is nothing to pay.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| PR stuck on *Expected — Waiting for status* | the ruleset requires a check other than `gate`; require `gate` only |
| `build`: `denied: permission_denied` on ghcr.io | the package already exists and belongs to another repo: Package settings → *Manage Actions access* → add this repo (Write) |
| `actions/attest`: *Feature not available* | the repository is private on a free plan: make it public |
| `publish`: *Branch "x" is not allowed to deploy to github-pages* | Settings → Environments → `github-pages` → deployment branches: `main` |
| `publish`: *Get Pages site failed* | Settings → Pages → Source is not **GitHub Actions** |
| `rollback`: *Image … not found* | the tag does not exist: Packages page → see the tags (`v1.0.0`, `sha-1a2b3c4`) |
| `release`: *No image for commit …* | you tagged a commit that Deploy has not built yet: wait for Deploy, then re-run the job |
| `monitor`: HTTP 404 right after the first deployment | Pages can take a minute to serve a new site: re-run |

## Verified

- `app/`: ruff clean, **14/14 tests**, coverage 91 %; pipeline outputs quoted above (Sept: 2,749 lines → 2,742
  valid, 3 quarantined, 4 duplicates, 348 rows, 217,988.50 MAD; + October week 1: 269,374.00 MAD; + week 2 without
  the fix: 18.3 % rejected, exit 1; with store 7: 4,074 valid, 321,289.50 MAD).
- The Docker image was built and run locally exactly like the workflows do it (non-root user, commit baked in,
  report + `run_metadata.json` produced).
- `workflows/` + `.github/actions/`: `actionlint` 1.7.12 clean (with shellcheck).
- Not run from here: the GitHub-hosted runs (they need your repository). Run Parts A–D once end to end before
  teaching the lab.
