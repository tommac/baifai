# Token trials on complex tasks

> The BAIFAI side of these trials was ordinary Python, compiled by a front end called `!brief`. That front end and its commands `view`, `try` and `edit` were removed on 2026-12-24: the project shows what BAIFAI can do as its own language. The results stay as they were measured. They say nothing about programs written in BAIFAI's own source forms. To run the harness again, build commit `2badde3`, the last one that has it.

> **BAIFAI's own language, measured on 2026-12-24:** nine programs take 117% more visible tokens than in Python. [Results and where the text goes](RESULTS-own-language.md).

> **Changing larger programs, measured on 2026-12-25:** reading and replacing single functions by name takes 14% to 21% fewer tokens in all with Opus and 5% to 13% fewer with Sonnet than ordinary Python, at 25% to 36% less cost. The way of working brings this, not the spelling. On programs that nothing was tuned on, the claim failed: 42 of 56 runs were right against 56 with Python, because two of eight programs met something the short form didn't have. On the other six, picked afterwards and so no proof, every run was right with 18% to 28% fewer tokens. Reading only the part that matters took 35% to 37% fewer tokens there, and writing new programs is level. [Results](RESULTS-short-change.md).
>
> **Without the human way of structuring a program, measured on 2026-12-24:** 18 functions about related data take 64% to 74% fewer visible tokens than in Python, with the same answers. They run in Dripstone, not yet in BAIFAI. [Results and limits](RESULTS-derived.md).

Does the same work cost fewer provider tokens in BAIFAI than in Python? Each task was done in both, by Haiku 5.5, Sonnet 5.6 and Opus 5.6 at low effort, twice. Every attempt is kept in `runs/`, failures included. Totals include thinking, tool results, repeated context and the text that explains BAIFAI.

**Yes for reading and changing a larger program. No for writing a new one.**

| Work, on programs not used for tuning | Haiku | Sonnet | Opus |
|---|---|---|---|
| Answer questions about a program of 280 to 380 lines | **-28.7%** | **-36.8%** | **-37.4%** |
| Change it, one reply | **-41.7%** | **-51.6%** | **-51.6%** |
| Change it, agent with tools | **-48.4%** | **-16.4%** | -16.9% (-33.2 to +2.7) |
| Write a small program, one reply | +8.5% (-28.6 to +63.1) | +22.1% (-0.4 to +78.2) | **+29.0%** |
| Write a new program, agent with tools, first trial | -27.0% (-48.8 to +6.0) | -7.9% (-22.0 to +10.2) | +56.9% (-15.3 to +226.8) |
| Write a new program, agent with tools, second trial | -21.5% (-38.5 to +4.3) | +16.2% (-6.0 to +44.7) | **+107.3%** |
| Write a new program, agent with tools, third trial | -14.5% (-44.3 to +35.9) | +2.8% (-21.1 to +42.3) | +49.0% (-2.1 to +134.6) |
| The same, both after practice with notes | -27.1% (-48.5 to +2.9) | +2.1% (-9.1 to +15.7) | **+56.0%** |

Total tokens of BAIFAI against Python, as the mean of the ratios per task. Bold: the whole 95% interval lies on one side of zero. Both sides were right equally often in reading and changing, except for one more right answer in BAIFAI with Sonnet. [Full results for new programs](RESULTS-new-programs.md).

## Where the saving comes from

- Models write ordinary Python in both. A shorter notation saved about 2.5% of the visible text, and models spent more than that on thinking about it.
- `baifai view FILE NAME` prints only the functions that the named one needs, and `baifai edit FILE` takes only the functions that change. That is the saving in reading and changing. The same tool run on Python files would print the same lines.
- A new program has nothing to leave out. What remains is writing and checking in one command. Python agents who are told to do that (`python-tip`) use fewer tokens than BAIFAI agents.
- BAIFAI cost extra where it differed from Python: integers of 64 bits, no `datetime` or `json`, slower checks. The first two are repaired since (`date`, `timedelta`, `monthrange`; `json` is still missing).

## Limits

- The compiler accepted 2 of the 6 larger programs at first. It was repaired for the other four before the trials of reading and changing. [What else did not go as planned](PROTOCOL.md#what-did-not-go-as-planned).
- 10 change requests, 23 questions and 28 new programs. Small programs, Claude models only, low effort.
- The specifications and larger programs were written by models.

## Run it again

```
python bench/complex/large.py score h1        # reading and changing, one reply
python bench/complex/agent.py score ha1       # changing, with tools
python bench/complex/writescore.py hw1        # writing, one reply
python bench/complex/create.py score nh1      # new programs, first trial
python bench/complex/create.py score nh2      # second trial; --finished leaves out runs without usage
python bench/complex/guest_check.py nh2       # guest and host builds of every program, byte for byte
```

These read stored runs and call no model. `create.py run` and `agent.py run` call models and give them a shell, in a box in which they can signal only their own programs. [FROZEN.txt](FROZEN.txt) holds the checksums of compiler, prompts and tasks of each trial. `BAIFAI=PATH` chooses the compiler.
