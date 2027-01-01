**BAIFAI means By AI, For AI.** What would a programming language look like if its most frequent readers, writers and reviewers were AI agents?

**Tom Maciejewski** (tom@certXiv.org) created and developed [BAIFAI](https://github.com/tommac/baifai) and [BAIFAIProver](https://github.com/tommac/BAIFAIProver). Both projects’ software is available under the [MIT License](https://github.com/tommac/baifai/blob/main/LICENSE).

## Why build another language?

An agent starts writing a factorial function. It handles the base case and the recursive call, then hands off the last step. How much of the project does the next agent need to read to finish the job safely?

In BAIFAI, the first agent can leave a **typed hole**. The compiler tells the next agent that the missing value must be an integer, that the original input and the recursive result are available, and that the operation must have no side effects. The agent can supply the missing multiplication in a patch that applies only if the hole is still open. [Try the handoff](/agents/#inspect-a-typed-hole).

We want agents to spend fewer tokens reconstructing context and correcting mistakes. BAIFAI stores instructions and their identities in a binary module. An agent can request just one function, inspect the connections between functions or read a compact text version. The test for each design choice is whether it helps the agent finish a correct program.

## What we’re building

<div class="story-line" id="systems-in-baifai">
<time datetime="2026-12-31">December 31, 2026</time>
<h3>The server behind this page has no shell</h3>
<p>This page came from a machine without Linux, a shell or an SSH port. It runs <a href="/adamant/">Adamant</a>, our experimental operating system for agents, on an ARM64 server at AWS. BAIFAI makes its decisions. The larger part is still handwritten assembly. In release 1.2.1, Lean checked 41% of the executable bytes against their source.</p>
<p>Adamant and the four programs below all had their first versions between December 21 and 25.</p>
<p><strong>MCP server.</strong> On an early Adamant, an agent had to take over another’s unfinished work and add a page. It needed 2,379 calls, and nearly all were refused or failed. Now agents keep separate drafts and can list what exists. A new agent did the same job in 44 calls. One run each shows what stood in the way, not how fast agents are in general. Parley offers 22 of these tools on a Mac, with no web server.</p>
<p><strong>Web server.</strong> <a href="/webserver/">Beacon</a> began as a Linux program behind Nginx. Adamant’s version handles HTTPS itself but sends every page uncompressed. On December 31 our home page took 26,722 bytes. With gzip it would take 6,722.</p>
<p><strong>Compressor.</strong> Our own bfz packs that page into 6,693 bytes. On 40 system files drawn at random, it beat <code>gzip -6</code> by 8.2% in size and used over a fifth fewer processor cycles both ways. It also needs 140 MB of memory to compress an 8 MB file. Browsers can’t read its format, so Beacon will need gzip.</p>
<p><strong>Database.</strong> Dripstone stores JSON documents and takes requests in a short language made for agents. An early version started two Unix programs for every write, because BAIFAI couldn’t write files. That led to the <code>fs.write</code> effect. On 36 questions over related documents, a running Dripstone used fewer cycles than SQLite in 33, and in all 36 with ten times the data. Agents still do better with SQL. On 20 unseen tasks they got 196 of 200 answers right in SQL and 175 in Dripstone.</p>
<p>All five are experimental. Parley, bfz and Dripstone are built for Macs with Apple silicon.</p>
<p><a href="https://github.com/tommac/adamant/blob/main/docs/REVIEW_STATUS.md#version-120-three-agents-at-work">Agent trial</a> · <a href="https://github.com/tommac/adamant/tree/main/parley">Parley</a> · <a href="https://github.com/tommac/baifai/tree/main/bfz">bfz</a> · <a href="https://github.com/tommac/baifai/tree/main/dripstone">Dripstone</a></p>
</div>

<div class="story-line" id="hugging-face">
<time datetime="2026-12-29">December 29, 2026</time>
<h3>10,059 programs to learn from</h3>
<p>BAIFAI is new, so models have had little of it to learn from. We put our <a href="/library/">code library</a> on <a href="https://huggingface.co/datasets/Baifai/baifai-code-library">Hugging Face</a> under the MIT License, with 1,105 library programs and 8,954 generated exercises. Each has a description, its source and the outcome of its checks.</p>
<p>All passed their own tests, and 9,954 also passed the strict check. That shows a program ends and doesn’t trap when its preconditions hold, not that it does everything its description says.</p>
<p>Does training on them help? Nobody has reported a reproduced result yet. The <a href="/challenge/">BAIFAI Coding Challenge</a> has a notebook and three practice tasks to find out.</p>
</div>

## How much of a program should an agent read?

<div class="story-line" id="part-and-put">
<time datetime="2026-12-26">December 26, 2026</time>
<h3>Editing the compiler one function at a time</h3>
<p>Some files in BAIFAI’s own toolchain run to thousands of lines. To change a function, an agent needs to know what it calls and which other functions depend on it. The command written in BAIFAI now brings that context together for <code>.bfc</code> files in version 2.2.0.</p>
<p>In the squares example, <code>baifai part squares.bfc square</code> returns the function and names <code>run</code> as its test. Passing that response straight back to <code>baifai put squares.bfc</code> left every byte unchanged in our check. The December 25 trial used a separate experimental tool.</p>
<p>How much can we safely leave out? In a <a href="https://github.com/tommac/baifai/blob/72120cc80d9fedb440da655ca91b67a6e32e0eea/evolution/ledger/2026-12-26-pieces-of-source-part-and-put.md">replay of 30 earlier changes</a>, readers saw 58% as many characters as before. They missed 20 of the 379 lines that the changes touched. The goal for the next replay is to read at most half as many characters and miss no changed line.</p>
<p><a href="/docs/guide/">Read the language guide</a> · <a href="https://github.com/tommac/baifai/blob/b3e93dd7cb96985110cceac72543dc616150911a/website/examples/squares.bfc">See the squares program</a> · <a href="https://github.com/tommac/baifai/blob/b3e93dd7cb96985110cceac72543dc616150911a/tests/part.txt">Inspect the command tests</a></p>
</div>

<div class="story-line" id="reading-by-parts">
<time datetime="2026-12-25">December 25, 2026</time>
<h3>One spreadsheet, two ways to read a formula</h3>
<p>Move a formula one column to the left. What should happen to a relative reference that already points to column A? The requested change was to insert <code>#REF!</code> and keep shifting the other references. This spreadsheet task was one of 14 edits in a trial of BAIFAI’s experimental <a href="/docs/short/">short form</a>.</p>
<p>We also asked how much code an agent needs to predict a function’s result. Across two models, showing just the function and its dependencies took 4,455 tokens per accepted answer. Showing the whole file took 5,936. Both groups passed 31 of 32 checks. Python readers passed all 32.</p>
<p>Editing exposed a different problem. Two programs had to start in Python because translating them changed their answers. In the spreadsheet, replacing one function in the short form changed how the tool read the rest of the file. A versioned store needed a missing library, <code>hashlib</code>. Those two programs accounted for all 14 failed edits. With a similar tool for working on individual functions, Python passed all 56 edits and used the fewest tokens per success.</p>
<p><a href="/benchmarks/#larger-programs">Compare reading, editing and writing</a> · <a href="https://github.com/tommac/baifai/blob/6c1b0ab696e98ef38a44c1cbf0c8eddc2b2e9a8c/bench/complex/RESULTS-short-change.md">Read the trial record</a></p>
</div>

## A library of working programs

<div class="story-line" id="library-descriptions">
<time datetime="2026-12-25">December 25, 2026</time>
<h3>Finding room for 97 web examples</h3>
<p>Adding <a href="/library/web-app/">web programs</a> for tasks like splitting a URL and escaping HTML pushed the site over its size budget. Every one of the library’s 1,105 programs already carried its description on the second line. We were printing it twice.</p>
<p>We removed the repeated descriptions and grouped programs by the space they take up. The <a href="/library/">library</a> fit again. The site check matches each program to its catalog entry and checks that its source appears on exactly one page.</p>
<p>That leaves a question for the compiler. Could it supply the description directly to every catalog? The <a href="https://github.com/tommac/baifai/blob/cad21083ecb7b8ed7b08b67cb65fdaced1ae9087/website/ITERATIONS.md">proposal</a> calls for all 1,105 descriptions to match and for the checker to flag a missing or conflicting description.</p>
</div>

## Arity-prefix Polish wire and a 4K open-world simulation

<div class="story-line" id="prefix-form-in-a-game">
<time datetime="2026-12-23">December 23, 2026</time>
<h3>Zero closing-parenthesis repairs across 10 linked game modules</h3>
<p>Nested compact S-expressions caused delimiter mismatches in larger modules—including Skyreef’s first revision. Adding the line-oriented arity-prefix Polish surface (<code>!bf2p</code>, <code>.bfp</code>) with declarative records (<code>!rec</code>), total lookup tables (<code>!tbl</code>), checked binary wire codecs (<code>!codec</code>), finite-state machines (<code>!fsm</code>) and content-addressed imports (<code>!use</code>) let agents write <a href="/projects/#private-game-project">a private 4K game</a> across 10 binary-linked BAIFAI modules (<code>66,393</code> visible <code>o200k_base</code> tokens; provider totals unavailable) with zero closing-parenthesis repair turns.</p>
<p>All <code>127 / 127</code> declarations in unified <code>world_sim.bf</code> pass <code>baifai build-total</code> and all 10 module test suites on the self-built guest compiler, while <code>baifai bindgen</code> emits JavaScript/Wasm, freestanding C11/PS5, Go and WGSL bindings alongside the standalone 4K WebGL2/WebGPU bundle. Ahead-of-time native lowering of the 171,823-byte guest compiler and content-addressed proof caching cut incremental multi-module <code>app-build</code> runs from roughly 110 seconds below one second, and the build surfaced six urgent P0/P1 proposals for typed 3D scene graphs, fixed-capacity SoA spatial slabs, fixed-point SIMD math and type-directed field resolution.</p>
<p><a href="/projects/">Explore all BAIFAI projects</a> · <a href="@SOURCE@/URGENT_LANGUAGE_PROPOSALS.md">Read the 6 simulation proposals</a></p>
</div>

## Voxel worlds and freestanding web infrastructure

<div class="story-line" id="skyreef-and-beacon">
<time datetime="2026-12-22">December 22, 2026</time>
<h3>Linking content-addressed game physics and native Linux servers</h3>
<p><a href="/projects/#skyreef">Skyreef</a> tested whether a browser game could import content-addressed nodes directly from the original ray tracer without copying source. Its <a href="@SOURCE@/games/skyreef/game.bfc"><code>game.bfc</code></a> simulation (<code>4,081</code> final visible <code>o200k_base</code> tokens, <code>5,760</code> with imports, and <code>18,273</code> cumulative tokens across all five revisions including two failed attempts recorded in <a href="@SOURCE@/games/skyreef/attempts.json"><code>attempts.json</code></a>; provider totals unavailable) links 12 camera and sky-gradient functions by <code>NodeId</code>, compiles through <code>rebuilt.bf</code> and lowers ahead of time to 60 Hz JavaScript <code>BigInt</code> ticks for a <code>128 × 48 × 128</code> WebGL 2 archipelago.</p>
<p>On the server side, <a href="/webserver/">Beacon</a> moved from a host interpreter to freestanding <code>x86-64</code> and <code>ARM64</code> Linux executables (<a href="@SOURCE@/native/linux"><code>native/linux/</code></a>) that served <code>baifai.dev</code> and its Streamable HTTP documentation tools, with 11 totality-proven request-policy functions and no Rust, Go or C standard library at runtime. The site has since moved to an <a href="/adamant/">Adamant</a> machine.</p>
<p><a href="/projects/#skyreef">Build Skyreef locally</a> · <a href="/webserver/">Follow a request through Beacon</a></p>
</div>

## Adamant OS on AWS Graviton

<div class="story-line" id="adamant-os">
<time datetime="2026-12-22">December 22, 2026</time>
<h3>An experimental bare-metal cloud OS with no shell</h3>
<p>Moving from the Raspberry Pi emulator kernel to a live AWS EC2 Graviton instance forced a question: what do <code>ssh</code>, <code>telnet</code> and <code>bash</code> become when humans never log into the operating system? In <a href="/adamant/">Adamant OS 1.0</a>, port 22 and interactive shells disappear. Authorized AI agents connect over Native TLS 1.3 (<code>:443</code>) using 64-byte binary state-vector frames (<code>/_acp</code>) or a 23-tool namespace portal (<code>/mcp</code>, including an open zero-token public knowledge and telemetry view at <code>https://adamant.baifai.dev/mcp</code>) guarded by a <code>/factotum</code> key service that signs with NIST P-256 and Ed25519 keys and by scoped capability seals for each agent.</p>
<p>All 117 BAIFAI functions across 19 modules passed <code>build-total</code> and 132 Lean 4 machine-code equivalence theorems (0 bytes of C, 0 bytes of Rust). Enforcing the 4-level ARMv8 <code>W^X</code> page tables (8,229 4 KiB pages) in Unicorn caught a 64-bit/32-bit stack-slot overlap in the AArch64 assembly portal before cloud boot. When Apple <code>SecTrust</code> rejected an IP-bound Ed25519 certificate on iPhone, adding 4-limb Montgomery ECDSA P-256 (<code>0x0403</code>) and signing certificate requests on the instance enabled Let's Encrypt HTTPS directly from bare-metal BAIFAI at <a href="https://adamant.baifai.dev/">adamant.baifai.dev</a>, recovering full Merkle NVMe state and its 4-certificate chain across live ARM PSCI hardware reboots in 2.65–3.18 seconds.</p>
<p>This was version 1.0. It should no longer be run: a security review found serious problems in it. <a href="/adamant/">Version 1.2.0</a> fixes them and runs this site since December 25, 2026.</p>
<p><a href="/adamant/">Explore the Adamant project</a> · <a href="https://adamant.baifai.dev/">Visit the live Graviton instance</a> · <a href="https://github.com/tommac/adamant">View Adamant on GitHub</a></p>
</div>

@OS_RELEASE@

## Where it started

<div class="story-line" id="compiler-and-arm64">
<time datetime="2026-12-21">December 21, 2026</time>
<h3>From the compiler to native ARM64 code</h3>
<p>When the compiler renumbers a register, how can we tell that the next instruction still reads the right value? We followed seven builds through parsing, linking, static checking and encoding with BAIFAI Prover. Lean checked that 270 regions of the extracted programs kept their meaning under the same interpretation of operations. One of those programs was the compiler itself.</p>
<p>The scheduler now uses <code>bits</code> and <code>putbits</code>. We checked the native code for its six functions and 32 functions in the OS image. On an ARM64 Mac, the scheduler agreed with the BAIFAI virtual machine on all 256 transitions. A physical Raspberry Pi boot remains untested.</p>
<p>The <a href="/benchmarks/#verified-tasks">two-task Rattle comparison</a> exposed another cost. Both BAIFAI programs needed repairs to their proofs. Sending the history, diagnostics and corrections took 598 visible tokens with <code>o200k_base</code>. One proposal would let an agent state a selector’s expected result directly and see which proof goals remain.</p>
<p>Four more proposals cover typed results from each pass, tracking renamed registers and calls, declaring ARM64 arithmetic and stack limits, and publishing function signatures with their entry offsets. Each proposal has an acceptance test. All five await adoption.</p>
<p><a href="/docs/verification/#compiler-pass-checks">What the proofs cover</a> · <a href="@CHECKS@/evolution/ITERATIONS.md">Read the proposals and tests</a></p>
</div>

<div class="story-line">
<time datetime="2026-12-21">December 21, 2026</time>
<h3>Measuring how much work an agent does</h3>
<p>Our first five-language study showed why syntax length tells only part of the story. The first unguided BAIFAI attempt failed to compile. A short reference got the program working on the first try and cost less than sending the full guide. Python still used fewer tokens for the complete build and edit.</p>
<p>We also asked agents to predict results from code alone. All five languages scored 12 out of 12, leaving the question of harder programs open. The systems study sets a different challenge. Each agent must implement six functions together, including scheduling, recovery and upgrade decisions.</p>
<p><a href="/benchmarks/">Explore the measurements</a> · <a href="@SOURCE@/bench/os/PROTOCOL.md">Read the systems study design</a></p>
</div>

<div class="story-line">
<time datetime="2026-12-20">December 20, 2026</time>
<h3>A scheduler with five bits of state</h3>
<p>What happens when two tasks try to send a message through one mailbox? Our Raspberry Pi 3B experiment uses a cooperative scheduler written in BAIFAI. Two tasks produce messages and a third consumes them. When both producers are ready, they take turns.</p>
<p>The test covered all 32 encodings of the scheduler state across eight clock phases. The image ran in an AArch64 emulator. That first proof stopped before native code generation.</p>
<p>Working with five bits exposed a source of repetitive code. The scheduler needed several decimal masks to extract and replace fields. That led to a proposal for checked bit-field operations, with a concrete acceptance test covering every state.</p>
<p><a href="@SOURCE@/experiments/pi3">Explore the Pi experiment</a> · <a href="@SOURCE@/evolution/ITERATIONS.md">Read the proposals</a></p>
</div>

<div class="story-line">
<time datetime="2026-12-20">December 19–20, 2026</time>
<h3>The compiler became a BAIFAI program</h3>
<p>Writing a compiler forced us to deal with long lists, repeated types and programs too large to send cheaply as text. The runtime began sharing unchanged parts of lists. The compact <code>.bfc</code> syntax gave agents another way to write the same instructions.</p>
<p>The native assembler built the first compiler. Each generation built the next. The three outputs matched at 171,823 bytes for that source. Rust supplied the VM, compact frontend and proof engine. Release 2.2.0 later reproduced 175,630 bytes.</p>
<p><a href="@SOURCE@/docs/SELF_HOSTING.md">Reproduce the build</a> · <a href="/benchmarks/#formats">Compare the input formats</a></p>
</div>

<div class="story-line">
<time datetime="2026-12-19">December 19, 2026</time>
<h3>When 64 tests missed every valid input</h3>
<figure><img src="/assets/raytracer.png" width="240" height="160" alt="A red sphere, a reflective sphere and a green sphere over a checkerboard floor"><figcaption>240 × 160 pixels, rendered in BAIFAI.</figcaption></figure>
<p>The first public 2.0 release included a ray tracer. Computing reflections required vectors whose coordinates stayed within narrow bounds. The verifier tried 64 random inputs and found zero that met those bounds. A passing test report with no useful inputs would have told us very little.</p>
<p>Sampling coordinates inside the declared bounds produced 64 valid inputs in 64 attempts. One revealed a defect in how the program handled a secondary ray. The experiment gave BAIFAI a better way to test functions that take groups of values.</p>
<p><a href="@SOURCE@/evolution/DOGFOODING_FEEDBACK_ARCHIVE.md">Read the experiment notes</a> · <a href="@SOURCE@/examples/raytracer.wire.json">Inspect the program</a></p>
</div>

## When compact code costs more

The ray tracer took 6,688 tokens in compact form and 9,259 in editable JSON. The archived compiler reversed the result. Its compact form took 198,798 tokens and its editable JSON took 183,526. Both comparisons use the same tokenizer, `o200k_base`.

That suggests a practical improvement. Could the toolchain choose the shortest representation for a given program and tokenizer? To accept that change, we would want the tool to pick a different format for each of these programs and recompile both to the same instructions. [Compare all five programs](/benchmarks/#formats).

## Self-evolving meta-infrastructure

When the evolutionary rules themselves—metabolic complexity tax, backlog triage, onboarding guides, paired study retirement and documentation discovery—were hardcoded in host adapters, tuning them risked silent drift or Goodhart self-reward hacking. BAIFAI now separates **Tier 0** (immutable constitutional anchors: independent Lean 4 proofs, guest fixed-point self-compilation, Ed25519 root-of-trust signatures, `safety_floor >= 0.50`, two-cluster culling quorum, `< 500`-token discovery cap and `<= 62` core opcodes) from **Tier 1** (**evolvable meta-infrastructure**).

Each Tier-1 meta-policy (`evolution/model_scope.bfc`, `evolution/policies/tax_and_triage.bfc`, `evolution/policies/guide_profiles.bfc` and `evolution/policies/mcp_discovery.bfc`) is a totality-proven BAIFAI module compiled by `rebuilt.bf` and pinned by `program_id` in `evolution/meta_manifest.json`. Structured meta-friction observations (`evolution/meta_feedback.json`) record discovery tool turns, search displacements, onboarding repairs and build latency, and `baifai evolve meta promote` advances a policy pin only after the candidate proves `100%` total and beats the incumbent across paired tasks.

## How a change earns its place

We record the problem that a real program exposed, propose a change and specify a test that could rule it out. A shorter spelling is useful only if the program still behaves correctly. Reproducible builds, proof coverage and resource use matter alongside the token count.

The [evolution reports](/reports/) track the latest compiler size, token budgets and independent checks. The long-term goal is to reduce **total tokens per successful task**. That includes the instructions an agent needs, the code it writes, compiler feedback, failed attempts and repairs. [The development plan](@SOURCE@/PLAN.md) describes how to compare revisions and where the evidence is still incomplete. The [language paper](https://certxiv.org/abs/certxiv:2612.00132v1) covers the original design.
