# BAIFAI charter

BAIFAI is a language for handing work to an AI agent without having to trust it. The agent writes the program. A checker shows what the program can't do before it runs. A person decides what it may do.

Models already write ordinary languages well. In two held-out trials with 20 tasks, BAIFAI didn't reduce the tokens needed to write a new program ([results](../evolution/ITERATIONS.md)). So writing code cheaply isn't the reason for a separate language. The reason is that its claims can be checked by someone who hasn't read the code.

## What comes first

When two goals conflict, the earlier one wins.

1. **A claim must hold.** "Proven" covers every input that the stated precondition allows. One false proof is a release blocker. Fix it before any new feature and keep the program that showed it.
2. **Authority comes from outside the program.** An agent can't grant itself a permission. The operator names the function that decides, and an action without that decision doesn't build.
3. **Limits hold over time.** A budget, quota or rate must hold for a sequence of any length, not only for one step.
4. **Cost per finished task.** Count every token, including failed attempts and reading. The [plan](../PLAN.md) sets the targets.
5. **Speed and size**, once the first four hold.

## Rules

- **Say what was shown.** A proof, a bounded run, a passing test and an emulator are different evidence. Never report one as another. "Unproven" is an acceptable answer.
- **Attack the checker.** Change programs that it accepts, one part at a time, and run each accepted variant. Plant faults in the checker itself and confirm that something notices. Keep every false proof in [proof_controls.json](../evolution/proof_controls.json).
- **Test the tests.** `baifai faults` lists the faults that no test notices. A passing test only counts for what it would catch.
- **A failed proof grants nothing.** A timeout, an exhausted budget or an unknown construct ends as unproven.
- **Prefer BAIFAI to the host.** Each check that moves from Rust into BAIFAI shrinks what must be trusted. Two independent checkers must agree until then.
- **New syntax needs a measured gain.** It must lower the total tokens of a paired trial, or make something provable that wasn't.

The [signed population rules](EVOLUTION.md) stay as they are. This charter ranks goals. It doesn't change a signature, quorum or safety floor.

## Where it stands on 24 December 2026

| Promise | Shown | Missing |
|---|---|---|
| Limits over time | A spending cap over any list of payments is proven for a fold, a recursion over the list and a counted recursion. | Mutual recursion, conditions on every element of a list, and loops written as blocks. |
| Permission before action | With `--guard net=@may_send`, a program builds only if each function that performs the effect requires that decision about its own arguments. | [Adamant](https://github.com/tommac/adamant) doesn't use it yet. The guard function itself still needs a human review. |
| Effects under proof | Functions that read files, use the clock or send data can pass the strict gate for any answer from outside. | Whether the outside system did what it reported. |
| A checker that holds | A fault that let the Rust verifier prove a false postcondition was found by two separate checks and is fixed. The BAIFAI verifier never had it. | The gate still accepts a test that ignores the result of a comparison, and some misplaced source text without a word ([ledger](../evolution/ITERATIONS.md), Review 2026-12-23 P0). The BAIFAI verifier lacks the new induction, so those proofs have no second opinion yet. |
| Tests that notice faults | `baifai faults` plants operator, constant and branch faults. | Faults that need two changes at once, or a missing requirement. |
| Outside evidence | AWS Graviton hardware ran the OS and the web server. | A boot on a physical Raspberry Pi 3B, and a program specified and written by someone outside the project. |

## Outside checks still to do

The author of a checker is a poor judge of it. Neither check can be done from inside the repository.

- **A physical Pi 3B boot.** It needs the board, a spare card and a 3.3 V serial adapter. Build the image with `make os-card` and follow [First boot](../os/README.md#first-boot-on-a-pi-3-model-b). It passes if `os/pi3/console.py` prints `PASS`. Record the board revision, the image digest and the raw serial log, including failed boots.
- **A program from an outside author.** Someone who hasn't worked on BAIFAI picks a task with a limit or a permission in it, and writes the requirement and hidden tests before seeing a solution. They write the program with the public documentation only. Count attempts, tokens and refusals. Then they plant ten faults of their own choice. It passes if the strict gate accepts the program, the hidden tests pass and no fault that breaks the requirement is accepted. Publish the result either way.
