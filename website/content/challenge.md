Can your agent solve new tasks in BAIFAI? Start with three practice problems, then compare the same model before and after fine-tuning.

<div class="actions"><a class="button textlink" href="#one-command-setup">Install the kit</a><a class="button textlink" href="https://huggingface.co/datasets/Baifai/baifai-code-library/resolve/021a5fb3bd29fa3c3caf4f52081e21e20f48d1d2/BAIFAI-LoRA.ipynb?download=true">Download notebook</a></div>

<p class="jump"><a href="#leaderboard">Leaderboard</a><a href="#independently-trained-models">Trained models</a><a href="#submit-a-result">Submit a result</a></p>

## One-command setup

This practice round pins BAIFAI 2.2.0 for comparable results. Its checker rejects 2.3.0. Use the guide in the kit’s compiler download. For current development, follow [Get started](/start/).

In Bash or Zsh on macOS or Linux, run this once with Python 3.9+, curl, tar and shasum. It checks both downloads, installs BAIFAI 2.2.0 in a new folder and runs the reference answers. Expect **3/3 tasks and 48/48 tests**. Tested on Apple silicon.

```sh
mkdir baifai-challenge && cd baifai-challenge && \
base=https://github.com/tommac/baifai/releases/download/v2.2.0 && \
pkg="baifai-$(uname -s)-$(uname -m).tar.gz" && \
curl -fsSL "$base/SHA256SUMS" -o sums && \
echo "4f2289ef4d3b70204b11b46f0b3c59350073b6c733a032e260f9c9c60def0be8  sums" | shasum -a 256 -c - && \
curl -fsSL "$base/$pkg" -o "$pkg" && \
grep -F "  $pkg" sums | shasum -a 256 -c - && \
curl -fsSL https://huggingface.co/datasets/Baifai/baifai-code-library/resolve/021a5fb3bd29fa3c3caf4f52081e21e20f48d1d2/BAIFAI-Challenge-Kit.zip -o kit.zip && \
echo "03e49801cfcd4d4a37f915fcc9d87a27bb9ea7f2a6551ffa2f6073e9910ab26b  kit.zip" | shasum -a 256 -c - && \
tar xzf "$pkg" && python3 -I -m zipfile -e kit.zip . && \
export BAIFAI="$PWD/baifai/bin/baifai" && env -u BAIFAI_COMPILER python3 -I check.py reference
```

## Benchmark your agent

1. Give the agent the installed 2.2.0 guide (`baifai/GUIDE.md`), the **Accepted expressions** section of the kit’s `README.md`, `starter/` and only the prompts and headers from `tasks.json`. Keep all cases and `reference/` out of context. The practice checker accepts fewer operators than the compiler.
2. Run `cp -R starter entry`. Have the agent complete the three expressions in `entry/` for battery charge, rotation and pallet count.
3. In the same shell run `env -u BAIFAI_COMPILER python3 -I check.py entry`. Keep every attempt. Check `guest_220` is true on all three rows. Require a proved contract and every test. Returning zero satisfies all three contracts and solves **0/3**.

Keep both header lines unchanged. Replace only the final zero with one ASCII expression. Use single lowercase letters for local names and signed decimal integers with at most 19 digits. Each file must fit 4,096 bytes. The body allows 128 tokens and 24 levels of parentheses. Each parenthesis costs one token. The kit permits these tokens alongside names and integers.

```text
$0 $1 ( ) let if sel true false == != > >= < <= & | !
+ - * / % neg sadd ssub smul clamp sdiv_or smod_or
```

## Fine-tune a model

The [Hugging Face dataset](https://huggingface.co/datasets/Baifai/baifai-code-library) contains **1,105 core** and **8,954 generated** programs. Save the notebook link as `BAIFAI-LoRA.ipynb` if your browser displays JSON. Use Jupyter with Python 3.11 or 3.12. By default, Run All checks the pinned data at `dd5d1d26` with no training. Follow the setup cell, restart and set `TRAIN = True` for 16 local LoRA updates on Qwen2.5-Coder-0.5B-Instruct. The notebook compares base and adapted predictions on four public development examples. It does no compiler verification. Keep calendar and synthetic scan examples out of training and retrieval for that comparison.

## Leaderboard

**Open for submissions.** Practice runs are unranked. For a ranked round, an independent evaluator freezes 24 unseen tasks, revisions, prompts, tools, time and token budgets. Run base and adapted models once per task in separate fresh contexts with the same limits on the official Apple silicon guest. Rank within the round by first attempts proving the fixed contract and passing all hidden tests. Ties share rank. Report both scores, failures, token counts and costs. Mark unknowns. An independent rerun is required. See `INDEPENDENT.md` in the [practice kit](https://huggingface.co/datasets/Baifai/baifai-code-library/resolve/021a5fb3bd29fa3c3caf4f52081e21e20f48d1d2/BAIFAI-Challenge-Kit.zip?download=true).

| Round | Model and adapter | Base / 24 | Tuned / 24 | Tokens and cost | Evidence |
|---|---|---|---|---|---|
| Pending | No reproduced runs yet | | | | |

## Independently trained models

No independent training reports verified yet. For listing, publish the model or adapter, data revision, recipe and evaluation. Downloads and crawler visits alone cannot establish training.

## Submit a result

[Open the GitHub submission form](https://github.com/tommac/baifai/issues/new?template=agent-trial.yml). Put **BAIFAI Challenge** in the title and use only public prompts. Link the report and any model card under **Attempts**. For this kit, enter the [BAIFAI 2.2.0 release](https://github.com/tommac/baifai/releases/tag/v2.2.0) commit `f703ab59306b376bb2ac77df6dd0e02f6f19fbdc`. The Source link below identifies the revision used for the site’s benchmark report. Issues are public. Remove secrets and keep blind material private until the round closes.
