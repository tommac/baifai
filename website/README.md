# BAIFAI.dev

The [official website](https://baifai.dev/) is static HTML, CSS, SVG and browser JavaScript. The production host serves only the contents of `target/website/`. The examples run locally with the CLI. The site displays their tested output and never executes visitor input on the host.

## Build and check

Use Python 3.9 or later, Git and Python-Markdown. From the repository root, install the dependency in a virtual environment if needed.

```sh
python3 -m venv target/site-env
target/site-env/bin/python -m pip install -r website/requirements.txt
target/site-env/bin/python -B website/check.py
target/site-env/bin/python -m http.server 8715 --bind 127.0.0.1 --directory target/website
```

Open [the preview](http://127.0.0.1:8715/). The build replaces `target/website/`. It reads the release references and JSON schemas with `git show` at the public commit pinned by the newest reviewed report in [build.py](build.py). That commit must be available locally. Edits to unpublished compiler and schema files do not change the public reference.

For a release check, run `make` and `make rebuild` in an isolated checkout at the public revision. Pass that checkout’s absolute `target/release/baifai` path to `website/check.py`. The check rebuilds the website, verifies internal links and search destinations, parses the machine-readable resources, compares the manifest byte for byte with the CLI and tests the three examples. The host lowers compact syntax and checks proofs. The guest compiler builds the programs we run. Review the protocol, verification notes, pinned compiler digest and guest build path when changing revisions.

The original logo and stack diagram are in [assets](assets/). DM Sans is served locally under the included SIL Open Font License.

## Production pages and icons

For a full release use the reviewed Prover companion as well. A base-only release would remove Prover and Reader. From this checkout run the following with the absolute path to the pinned executable.

```sh
python3 -B website/check.py "$PINNED_CLI" --prover ../BAIFAIProver/website/build.py
```

This builds the base, applies the companion in a temporary directory, sets the Reader’s favicon links and checks the combined output. Compare against the active release before publishing. Review any changes to companion sources or publication inputs separately.

The small-size mark in [icons/favicon.svg](icons/favicon.svg) uses a 32-unit grid. The header uses its own [logo](assets/mark.svg). Browser icons, the Apple touch icon and Safari pinned-tab mask are served from the root. The binary exports are included for offline builds. To regenerate them after changing the vector, run `node website/pack-icons.mjs` with `rsvg-convert` from librsvg installed. Keep the pinned-tab silhouette in sync.

## Updating the story and results

The compiler and ARM64 build records and the two-task proof pilot use the separate `CHECKS_REV` pin in [build.py](build.py). Keep both this revision and `REV` in local Git history. The build publishes the pilot verbatim at `/benchmarks/verified.json`. Check the proof scope, platform, attempt history, token totals and official toolchain status before changing that pin. The five-language comparison retains its own data and protocol.

The [BAIFAI OS story](https://baifai.dev/story/#baifai-os) uses the release notes and two benchmark fixtures at `OS_REV`. For a new Pi release, verify the tag, image digest and ARM64 report, then update the pin, notes path and measurements together. Keep the emulation scope explicit.

Review new public commits and releases weekly. Add dates and source links to [the story](content/story.md) when a project exposes a problem, a language change ships or an experiment reports an outcome. Distinguish proposals, implemented features and measured effects. Keep privately developed work out of the build.

- Follow the [replay instructions](studies/README.md) with a clean copy of the public study revision on macOS. Write candidate output under `target/` and check the guest evidence, reference results, case counts, costs, medians and environment before publication. Replaying saved answers gives a reproducibility check only.
- Preserve dated JSON files. Add a new `studies/YYYY-MM-DD.json` for a new verified study of the same design. The latest file drives the comparison and the index retains prior dates. Archive the corresponding replay scripts with a new protocol if the workload changes. Keep different workloads, guides, models and context policies separate. Update the interpretation and check both chart encodings. Never infer billable usage or cognition from visible text.
- For a new agent study, freeze questions, oracle, budget, revisions and tools before collecting independent answers. Include failures, corrections, repeated input and tested success rates. Review fixtures before executing them. Do not silently reuse public questions for a new trial.
- Check the [website feedback ledger](ITERATIONS.md) alongside the project’s evolution ledger. Local proposals have no effect on the signed population.

## Production layout

The apex is canonical. HTTP and HTTPS www requests redirect to it, preserving the path and query. Route 53 provides the two A records. The shared host runs Nginx. BAIFAI uses no app process or database.

- The active Nginx file is `/etc/nginx/sites-available/zz-baifai.dev`, linked from `sites-enabled` after the established default host. [site.nginx](deploy/site.nginx) is the production configuration. [prepare.nginx](deploy/prepare.nginx) was only for initial certificate issuance.
- `/var/www/baifai.dev/current` is a symlink to one immutable release in `/var/www/baifai.dev/releases/`. The initial release is `1a738924cbc1ce9b`.
- The certificate is named `baifai.dev` and covers the apex and www. Certbot renews with `/var/www/baifai.dev/acme` as its permanent webroot. Keep it separate from site releases. The certificate's deploy hook checks Nginx before a graceful reload. Domain registration renewal is independent of TLS renewal.

## Update or roll back

1. Build and test locally. Transfer only the generated files to a new, unused release directory. Compare the archive digest before extraction. Use root ownership, readable files (0644) and traversable directories (0755).
2. Record the existing `readlink /var/www/baifai.dev/current` value. From that directory, create a temporary symlink to the verified release, then use `mv -T` to rename it over `current`. Content updates require no Nginx reload or DNS change.
3. Confirm the homepage, search, examples, deep links, `/llms.txt`, `/docs/language.json`, HTTPS, www redirects and a 404 response. Recheck other hostnames on the server. To roll back, atomically switch the symlink back to the previously recorded target.
4. For a virtual host change, preserve existing default server order and listening sockets. Compare existing host response and certificate fingerprints before and after. Run `nginx -t` and use a graceful reload only after a successful test. Keep all other sites' files untouched.

## Evolution reports

If more than one release lands on a date, the next report receives a four-digit sequence suffix. The [reports hub](https://baifai.dev/reports/) and homepage read the newest reviewed `evolution/reports/YYYY-MM-DD.json`. The build also exports all dated summaries and [a JSON index](https://baifai.dev/reports/index.json). Only aggregate fields are public. Each report links to the measured BAIFAI revision and its independent Prover revision. Keep those Git objects available to the build.

Run `make targets` for a local measurement or `make evolution-report` for the full eligibility check on committed code. Review the resulting measurements, guest digest, signed population, compiler and Pi checks, and first-program attempt history. Publish only the reviewed report for the signed population in the dated directory. Preserve earlier dates. A changed budget needs a new report. Rerun the combined website check above, then release the static files. Generating a report never switches the public site or signs a new population.

The compiler size counts guest bytecode only. Track the full schema separately from its discovery index, and the first pilot separately from the current guide. The OS score is the mean of two saved signature-trial submissions. For a fresh trial include failures and report successes, attempts and repeated context together. A new benchmark design or tokenizer needs a matching update to the renderer and checks before publication.
