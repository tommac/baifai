# BAIFAI.dev

The [official website](https://baifai.dev/) is static HTML, CSS, SVG and browser JavaScript. [Beacon](../baifaiWbServer/) serves a checked snapshot of `target/website/` behind Nginx. The examples run locally with the CLI. The site displays their tested output and never executes visitor input on the host.

## Build and check

The finished site includes structured page metadata, `/llms.txt`, `/llms-full.txt`, `/agents/catalog.json` and `/agents/mcp.json`. The [MCP server](../baifaiWbServer/MCP.md) reads only the checked public catalog. Static file hosting alone cannot handle the MCP POST endpoint. Release the service and its public connection guide together.

Use Python 3.9 or later, Git and Python-Markdown. From the repository root, install the dependency in a virtual environment if needed.

```sh
python3 -m venv target/site-env
target/site-env/bin/python -m pip install -r website/requirements.txt
target/site-env/bin/python -B website/check.py
target/site-env/bin/python -m http.server 8715 --bind 127.0.0.1 --directory target/website
```

Open [the preview](http://127.0.0.1:8715/). The build replaces `target/website/`. It takes the newest release tag as the version that the site describes, so run `git fetch --tags` first. It reads the release references and JSON schemas with `git show` at the public commit of the newest reviewed report that is part of that release ([build.py](build.py)). That commit must be available locally. Changes since the release, also those with a report of their own, do not change the public reference.

For a release check, run `make start` and `make rebuild` in an isolated checkout at the public revision. Pass that checkout’s absolute `target/cli/baifai` path to `website/check.py`. The check rebuilds the website, verifies internal links and search destinations, parses the machine-readable resources, compares the manifest byte for byte with the CLI and tests the three examples. The command lowers compact syntax and checks proofs. The guest compiler builds the programs we run. The check takes it from that checkout’s `target/baifai/rebuilt.bf` and refuses it unless its digest is the one in the newest report and [the compiler lineage](../lineage/README.md) records it. The digest in [studies/guest.py](studies/guest.py) belongs to the published study, which replays at an older revision. Leave it as it is. Review the protocol and verification notes when changing revisions.

The original logo and stack diagram are in [assets](assets/). DM Sans is served locally under the included SIL Open Font License.

## The language guide

[docs/GUIDE.md](../docs/GUIDE.md) teaches an AI to read and write BAIFAI. The site has it as a page, [/docs/guide/](https://baifai.dev/docs/guide/), and as [plain text](https://baifai.dev/docs/guide.txt), and `llms.txt` names it first. [docs/SHORT.md](../docs/SHORT.md), the page on the experimental short form, is built the same way as `/docs/short/` and `docs/short.txt`. The guide's sections are also in the catalog that the MCP server searches. [build.py](build.py) takes the guide of the newest release, and the page on the short form at `HEAD`, because the short form is in no download yet.

**The live guide is the one of the newest release, never the one on `main`.** The site sends its readers to that download, and a guide that is ahead of it teaches programs that the download refuses. So a change of the guide on `main` waits for the next release. Publish the guide the day a release comes out, and the page on the short form when it changes on `main`:

1. For the guide, `make guide` in a built checkout before the release.
2. `git fetch --tags`, then build and check the site as described above.
3. Upload `docs/guide.txt`, `docs/guide/index.html`, `search-guide.json` and whatever else differs, then commit on the server. After a release that is every page, because each one shows the version. On an Adamant machine a file is `PUT /_adamant/site/<path>` and the commit is `POST /_adamant/commit`, with the owner's token, one request at a time.
4. `make guide-live` asks GitHub for the newest release, compares the site with the guide of that release and checks that the site's search knows it. [The workflow](../.github/workflows/guide.yml) does the same every day and fails while they differ.

The MCP texts are compiled into the machine's image, so `/mcp` has the new guide after the next image. The live check warns until then.

## Code library

`/library/` publishes the programs of [tommac/baifai-library](https://github.com/tommac/baifai-library) that its `verified.json` lists. Clone it next to this repository (or set `BAIFAI_LIBRARY_REPO`). [build.py](build.py) reads it with `git show` at `LIBRARY_REV`; a source whose hash differs from its record is left out. With `LIBRARY_REV = None` the site has no library. To publish, run `make check` in a clean BAIFAI checkout at the commit in the library's `toolchain.json`, commit `verified.json` there, set `LIBRARY_REV` to that library commit and run the full check. The build refuses a `verified.json` made with another or a changed toolchain. For a local preview only, `BAIFAI_LIBRARY_REV=WORKTREE` reads the clone's files as they are; never release that build. The library shares the space of the whole site. The Beacon inside Adamant, which serves baifai.dev, holds 128 files and 6,160,384 bytes, far less than the 4,096 files and 32 MiB of the standalone Beacon. So a page repeats nothing that a program's source already says, and every source is stored only twice: on its page and in `library.json`. A shelf page holds up to 100 KiB of programs and stays under the 128 KiB that Adamant takes in one request, so one page of the live site can be replaced without a new image. A program shows its description only where the second line of its source doesn't already say it, and its tests and effects only where they differ from the one test and no effects of nearly every program. Hashes and program IDs stay in the library's `verified.json`. [check.py](check.py) fails when a library page is over 128 KiB, when a page leaves out something that `library.json` says of a program, or when the site leaves less than 10 files or 512 KiB free, because the live site also grows between two server images. With the 1,105 programs of library commit `27fc64e` the library takes 20 files and 2,200,888 bytes, about 2.0 KB a program with its source, and the site leaves 239,600 bytes and 14 files above that reserve. So roughly 120 more programs fit before the library needs another format or more space in Adamant.

The library needs a new server image, because `library.json` is larger than the 128 KiB that the running machine accepts for one file. So are `search.json`, `agents/catalog.json`, `llms-full.txt` and the Prover Reader, so every new library program waits for the next image too. Until that image runs, build with `BAIFAI_LIBRARY_REV=` (empty) for single-file updates of the live site. Otherwise the menu links to a page that isn't there.

## Accounts

Uploads to the code library need a GitHub sign-in at `https://account.baifai.dev`, a service of its own. The site only links to it: from the person icon that [site.js](assets/site.js) puts into the header, and from the library page. The service leaves the user's GitHub name in the cookie `baifai-user`, which `site.js` reads to label the icon. The [privacy page](content/privacy.md) says what the service stores, so change both together.

Publish these links only while the service answers. The four files are `assets/site.js`, `assets/site.css`, `library/index.html` and `privacy/index.html`. Take them from a build with the Prover companion (below): without it, the pages lose their Prover and Reader links. The search index and the MCP texts follow with the next machine image.

## Production pages and icons

For a full release use the reviewed Prover companion as well. A base-only release would remove Prover and Reader. The companion must be a clean checkout of the revision in [prover.lock](../evolution/prover.lock). The build refuses any other, because a sibling checkout may be on another branch. From this checkout run the following with the absolute path to the pinned executable.

```sh
git clone https://github.com/tommac/BAIFAIProver target/prover-companion
git -C target/prover-companion checkout --detach "$(cat evolution/prover.lock)"
python3 -B website/check.py "$PINNED_CLI" --prover target/prover-companion/website/build.py
```

This builds the base, applies the companion in a temporary directory, sets the Reader’s favicon links and checks the combined output. Compare against the active release before publishing. Review any changes to companion sources or publication inputs separately.

The small-size mark in [icons/favicon.svg](icons/favicon.svg) uses a 32-unit grid. The header uses its own [logo](assets/mark.svg). Browser icons, the Apple touch icon and Safari pinned-tab mask are served from the root. The binary exports are included for offline builds. To regenerate them after changing the vector, run `node website/pack-icons.mjs` with `rsvg-convert` from librsvg installed. Keep the pinned-tab silhouette in sync.

The icons inside the pages are `PATHS` in [build.py](build.py). `icon(NAME)` draws one with a reference to `/icons.svg`, which holds each drawing once, and the stylesheets set size, colour and line width. Don't put an `<svg>` into a page: 44 pages repeat it. The check refuses a name that the file lacks. The docs menu is in each page once, too: on a phone an empty `<details>` opens and closes the menu that follows it, without JavaScript. When you update the live site, upload `icons.svg` first, then the pages and the two stylesheets last.

Messengers and social sites show [icons/og-card.png](icons/og-card.png) for a shared link. `pack-icons.mjs` renders it from `og-card.svg`, whose text is DM Sans converted to outlines. Keep it at 1200 × 630 and under 100 KB. Messengers cache the picture by URL, so give a changed one a new name in `CARD` in [build.py](build.py) and in the check.

## Updating the story and results

The compiler and ARM64 build records and the two-task proof pilot use the separate `CHECKS_REV` pin in [build.py](build.py). Keep both this revision and `REV` in local Git history. The build publishes the pilot verbatim at `/benchmarks/verified.json`. Check the proof scope, platform, attempt history, token totals and official toolchain status before changing that pin. The five-language comparison retains its own data and protocol.

The [BAIFAI OS story](https://baifai.dev/story/#baifai-os) uses the release notes and two benchmark fixtures at `OS_REV`. For a new Pi release, verify the tag, image digest and ARM64 report, then update the pin, notes path and measurements together. Keep the emulation scope explicit.

Review new public commits and releases weekly. Add dates and source links to [the story](content/story.md) when a project exposes a problem, a language change ships or an experiment reports an outcome. Distinguish proposals, implemented features and measured effects. Keep privately developed work out of the build.

- Follow the [replay instructions](studies/README.md) with a clean copy of the public study revision on macOS. Write candidate output under `target/` and check the guest evidence, reference results, case counts, costs, medians and environment before publication. Replaying saved answers gives a reproducibility check only.
- Preserve dated JSON files. Add a new `studies/YYYY-MM-DD.json` for a new verified study of the same design. The latest file drives the comparison and the index retains prior dates. Archive the corresponding replay scripts with a new protocol if the workload changes. Keep different workloads, guides, models and context policies separate. Update the interpretation and check both chart encodings. Never infer billable usage or cognition from visible text.
- For a new agent study, freeze questions, oracle, budget, revisions and tools before collecting independent answers. Include failures, corrections, repeated input and tested success rates. Review fixtures before executing them. Do not silently reuse public questions for a new trial.
- Check the [website feedback ledger](ITERATIONS.md) alongside the project’s evolution ledger. Local proposals have no effect on the signed population.

## Production layout

The [direct HTTP and HTTPS candidate](../baifaiWbServer/DIRECT.md) can serve the site without Nginx. Follow its separate rehearsal and recovery steps for a future switch. The current release instructions below apply to the existing shared listener.

The apex is canonical. HTTP and HTTPS www requests redirect to it, preserving the path and query. Route 53 provides the two A records. The shared host runs Nginx and a sandboxed BAIFAI origin. BAIFAI uses no database.

- The active Nginx file is `/etc/nginx/sites-available/zz-baifai.dev`, linked from `sites-enabled` after the established default host. [site.nginx](deploy/site.nginx) is the original static fallback configuration. The [origin renderer](../baifaiWbServer/deploy/config.py) preserves TLS and ACME and adds private dispatch for both sites. [prepare.nginx](deploy/prepare.nginx) was only for initial certificate issuance.
- `/var/www/baifai.dev/current` is a symlink to one immutable release in `/var/www/baifai.dev/releases/`. The initial release is `1a738924cbc1ce9b`.
- The certificate is named `baifai.dev` and covers the apex and www. Certbot renews with `/var/www/baifai.dev/acme` as its permanent webroot. Keep it separate from site releases. The certificate's deploy hook checks Nginx before a graceful reload. Domain registration renewal is independent of TLS renewal.

## Update or roll back

Follow the [origin rollout and recovery procedure](../baifaiWbServer/README.md#deployment-and-recovery). Build the full site, package it with the guest program, verify the manifest and start a fresh private instance. Both virtual hosts reference its socket. The `current` symlink records the static fallback. Changing that link alone does not update the running guest's in-memory assets.

## Evolution reports

The [build comparison](https://baifai.dev/reports/#changes) and the `comparison` field in [the index](https://baifai.dev/reports/index.json) update together from the latest two reviewed snapshots. The renderer and the [local rebuild hook](../bench/README.md#after-each-build) use the same workload checks and delta calculation. Positive cost deltas are regressions. A missing or incompatible measurement has a null delta. Keep the previous snapshot and its Git objects available. The site reads no local benchmark history.

If more than one release lands on a date, the next report receives a four-digit sequence suffix. The [reports hub](https://baifai.dev/reports/) and homepage read the newest reviewed `evolution/reports/YYYY-MM-DD.json`. The build also exports all dated summaries and [a JSON index](https://baifai.dev/reports/index.json). Only aggregate fields are public. Each report links to the measured BAIFAI revision and its independent Prover revision. Keep those Git objects available to the build.

Run `make targets` for a local measurement or `make evolution-report` for the full eligibility check on committed code. Review the resulting measurements, guest digest, signed population, compiler and Pi checks, and first-program attempt history. Publish only the reviewed report for the signed population in the dated directory. Preserve earlier dates. A changed budget needs a new report. Rerun the combined website check above, then release the static files. Generating a report never switches the public site or signs a new population.

The compiler size counts guest bytecode only. Track the full schema separately from its discovery index, and the first pilot separately from the current guide. The OS score is the mean of two saved signature-trial submissions. For a fresh trial include failures and report successes, attempts and repeated context together. A new benchmark design or tokenizer needs a matching update to the renderer and checks before publication.
