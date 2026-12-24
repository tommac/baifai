# Dripstone

A database for AI agents, written entirely in BAIFAI, with a request language of its own. The database is [dripstone.bfc](dripstone.bfc) and its tests are [check.bfc](check.bfc). There is no other code in this directory.

## Build and run

```bash
make dripstone
```

This needs `make rebuild` to have run once. The BAIFAI guest compiler builds the source, BAIFAI's own C11 backend lowers it, and the result is linked with BAIFAI's stock host. The build stops on any guest failure. The binary is `target/dripstone/dripstone`.

```bash
target/dripstone/dripstone ./mydb "put task/1 title='fix login' status=open"
```

`dripstone DIR` runs the statements on stdin instead. `dripstone serve` is an MCP server with a single tool, `db`, whose one argument `q` is the statements:

```json
{"mcpServers":{"db":{"command":"/path/to/target/dripstone/dripstone","args":["serve"],"env":{"DRIPSTONE_DIR":"/path/to/mydb"}}}}
```

Any number of processes can use the same directory at once.

## The language

This is the whole manual. It is the text an agent sees as the tool description, and `help` prints it. It is 513 `o200k_base` tokens.

```text
Dripstone keeps JSON documents by name. Send statements, one a line. A request is one atomic commit: all of it happens or none, and later lines see earlier ones.
put task/1 title='fix login' status=open pri=3 tags=[auth]   create or replace; also put NAME {json}, or put NAME any text up to the end of the line
put note/1 <<END   text of several lines follows, up to a line that is only END
set task/1 status=done owner.name=ann   change fields, keep the rest; =null removes a field
add task/1 visits=1 tags=urgent   add to a number (-1 subtracts), append to a list; starts what is missing
get task/1 task/2   |   del task/1   |   hist task/1
scan task/ status=open|blocked pri>2 title~login|crash sort -pri,title limit 5 show title,pri   names that start with task/. Tests: = != > >= < <= and ~ (contains, any case); a|b means either; owner=null finds a missing field. -pri is highest first; newest instead of sort is last changed first; from NAME continues a list that was cut
scan order/ paid=true sum total by customer sort -sum limit 2   also avg F, min F, max F, count; by is optional
find refund policy in note/ limit 5   full text, best first
link a REL b   |   unlink a REL b   |   walk a REL depth 3   |   walk b <REL   (backwards: who links to b)
vec NAME [numbers]   |   near [numbers] limit 5
log VERSION   changes after it   |   wait VERSION MS   the same, once there are any
fork NAME   |   merge NAME   |   drop NAME   |   trim VERSION   |   stat   |   check
NAME@7 in put, set, add or del: only if it is still at version 7; NAME@0: only if absent.
First lines may be: on BRANCH, at VERSION (read the whole store as it was), id KEY (a retry with the same key is not run twice), by WHO, max BYTES.
Quote text that has spaces: 'like this'. Replies are NAME@VERSION value, or NAME none. Errors start with ! and change nothing.
```

A request and its reply:

```text
set task/1@1 status=done
add task/1 visits=1 tags=urgent
scan task/ count by status
```

```text
task/1@2
task/1@2 {"visits":1,"tags":["auth","urgent"]}
done 1
```

It is built around how models write:

- **One way to say each thing, in words they already know.** Over 18 common tasks it takes 168 tokens, against 309 for the JSON form below and 353 for SQL.
- **Forgiving where the meaning is clear.** `put` also answers to `insert`, `status = 'done'` to `status=done`, `sort -pri` to `order by pri desc`. An apostrophe inside `'don't stop'` needs no escape.
- **Strict where a guess could lose data.** A `;` after a field value, a missing comma, an unclosed bracket or two branches in one request are refused, never stored as text. So is a version check in the wrong place: `set task/1 status=done@3`, `put task/1 @3 status=done` and `del task/1 @3` change nothing and answer that it goes after the name, `task/1@3`. Unquoted text that ends in `@` and a number is refused for the same reason; `pkg='react@18'` stores it. An earlier version stored such a check as text, or ignored it.
- **An error says what would have been right**, and a failed version guard already contains the current value, so the retry needs no extra read.
- **Nothing is cut silently.** A list that stops early ends with how to continue.
- `sum` is exact to 18 digits or says `"over 18 digits"`. `avg` is rounded to six more decimals than its input.

### JSON form

A program can send `{"o":[ops],"b":branch,"at":version,"max":reply bytes,"id":retry key,"by":author}`, or a bare array of ops, and gets `{"n":version,"r":[results]}` or `{"e":[op index,code,detail],"n":version}`. `{"q":"statements"}` returns `{"t":"reply"}`. In `serve`, a line that is not JSON is one statement, and its reply ends with an empty line.

| Op | Result |
|---|---|
| `["put",k,v,ver?]` `["patch",k,{fields},ver?]` `["del",k,ver?]` | version |
| `["edit",k,[["=" or "+",field,value]],ver?]` | version, or `[version,{added fields},"new"?]` |
| `["get",k,offset?,len?]` | `[ver,value]` or null |
| `["scan",prefix,limit?,from?,{field:value}?]` | `[[[k,ver,v]],next]` |
| `["scan",prefix,{where:[[field,op,value...]],sort:[fields],show:[fields],limit,from,agg,of,by}]` | the same; `[rows,null,more]` when sorted; a value or `[[group,value]]` with `agg` |
| `["find","words pre*",limit?,prefix?]` | `[[k,score,snippet]]`, ranked |
| `["hist",k,limit?]` | every version: `[[ver,ms,by,v]]` |
| `["log",since,limit?]` `["wait",since,ms]` | commits after `since`; `wait` blocks until there is one |
| `["link",a,rel,b]` `["unlink",a,rel,b]` `["walk",a,rel or "<rel" or null,depth?,limit?]` | graph edges, readable from both ends |
| `["vec",k,[numbers]]` `["near",[numbers],limit?]` | cosine search over 8-bit vectors |
| `["fork",name,seq?]` `["merge",name,"child" or "parent"?]` `["drop",name]` | branches |
| `["trim",seq]` `["stat"]` `["check"]` `["help"]` | upkeep |

## How it stores data

Files never change once they are named. A commit is a new file, flushed and then named with BAIFAI's `fs_write`, which reports false if another process already took that number. The loser recomputes against the new state, so version guards always hold. There are no locks, so a killed process cannot block anyone.

Every 512 commits or 1 MB, the log is merged into sorted files and a new log starts. The old log is retired by one rename, so a process that was asleep can neither read nor write it by mistake.

## What is not BAIFAI

BAIFAI cannot yet produce a program without C. Underneath this database are:

- BAIFAI's own runtime: [baifai_shim.c](../runtime/baifai_shim.c) (224 lines), [baifai_rt.h](../runtime/baifai_rt.h) (732 lines) and [baifai_fs.h](../runtime/baifai_fs.h) (194 lines), plus a C compiler.
- One system tool, `/bin/sleep`, used by `wait`. Reading and writing no longer start any other program.

[feedback.json](feedback.json) proposes the BAIFAI changes that would remove both.

## Guarantees and limits

- **A reply to a write means it is on the drive.** On macOS that includes flushing the drive's own cache; on Linux it is `fsync` on the file and its directory. Every point where a process can die or a disk call can fail is tested. A real power cut is not, and the Linux path has never run.
- `BAIFAI_FS_FLUSH=os` makes a write about ten times faster. Commits then survive a crash of the process, but a power cut can lose the latest ones.
- Every file has a checksum. Log and manifest checksums are verified when read. Data files are verified by `check` and before each merge, **not on each read**.
- **Each process keeps the whole store in memory.** A 29 MB store used 435 MB.
- The commit that triggers a merge waits for it: up to 1.2 seconds while loading 20,000 documents, and longer for larger stores.
- If BAIFAI traps, the process exits and the client must restart it. On a full disk it may also exit without replying. In both cases stored data stays intact. Send an `id` so that a retry cannot write twice.
- Limits: names 512 bytes, requests 32 MB and 100,000 ops, JSON depth 64, branches 16 deep, vectors 4,096 numbers.
- `scan` filters, sorts and totals, and `near`, read every candidate: there are no secondary indexes. A value over about 1 KB is cut in a `scan` row; read it with `get`.
- No network listener, user accounts or encryption. File permissions are the only access control.
- Built and tested only on macOS on Apple silicon.
- `baifai verify` does not certify the whole program. Of 384 functions it proves 18, finds no fault in 147 and reports 219 counterexamples: 204 overflows and 15 recursions that do not shrink, at argument values the program never passes on purpose. Hostile requests, including the largest and smallest integers, triggered none of them.

## Tests

```bash
make dripstone-check
```

| Test | What it does |
|---|---|
| crash | kills the process before and after every disk step, and makes every step fail: 549 faults |
| model | random writes, guards, branches, trims and reads of the past, checked against a model |
| procs, stale | processes race on one counter; an open process follows 12 log replacements |
| order | every step of a writer that replaces the log, with a second writer run or killed at each of its own steps in between: 1,690 orders, none left to timing |
| damage | flips one bit anywhere: it must be reported or harmless |
| lang | 64 programs in the language against exact replies, 35 of them refusals |
| query | random filters, totals, orders and groups, checked against a model |
| lfuzz, fuzz, proto | damaged programs and requests; every op, MCP and errors against exact replies |

All 32 cases pass. Of 21 bugs planted in the language, 17 were caught at first; cases were added and all 21 are caught now. All nine planted in the storage code are caught. One of them, deleting an old log without renaming it first, loses a write that was reported as done; until `order` was added it was caught in only 1 of 10 runs. `make files-check` tests the file-write effect by itself, including 10,000 names raced by two processes.

A separate comparison outside this repository ran 23,472 random statements on this build against an independent model, with no difference. Some of them put a version check in the wrong place, and each of those was refused. It had found four real faults on the way, among them sort keys that were always empty.

### Agents writing it from the manual

Fresh agents got only the manual and tasks in plain English, ran nothing, and were graded on their first attempt.

| Round | Tasks | Small model | Small model | Mid-size model |
|---|---:|---:|---:|---:|
| 1 | 30 | 26 | 28 | 27 |
| 2, new tasks, manual revised | 30 | 26 | 27 | 30 |
| 3, weak spots only, revised again | 12 | 12 | 12 | not run |

A task counts only when the reply and the stored data match the reference exactly. No failed attempt in these rounds damaged existing data. In round 1 most misses were things the manual did not say. In round 2 two misses were two agents dropping the dashes from a text, two were a correct answer by another route, and three were wrong: two sorts and one backwards walk. Both forms are now accepted or explained. The agents all came from one model family, the samples are small, and round 3 was aimed at known problems, so its score is not an estimate of general use.

### Against SQL

Other fresh agents got the same 30 one-request tasks for either Dripstone or SQLite, whose schema already had versions, history, full-text search and retry keys. Again only first attempts count. The table shows 5 sessions per model and database.

| | Tasks right | Request tokens per session | All tokens per session |
|---|---:|---:|---:|
| Small model, Dripstone | 142 of 150 | 407 | 6,485 |
| Small model, SQL | 149 of 150 | 947 | 12,301 |
| Mid-size model, Dripstone | 148 of 150 | 395 | 5,123 |
| Mid-size model, SQL | 147 of 150 | 972 | 6,985 |

- **SQL was slightly more accurate.** Over three such runs Dripstone got 870 of 900 right and SQL 883.
- **Nine Dripstone writes damaged data, and no SQL write did.** All nine came from two small-model sessions that did no thinking. No SQL session skipped thinking, so how SQL would do there is unknown. Five of the nine were a misplaced version check, which is refused since then. The comparison has not been repeated.
- **Ten relational tasks through a tool:** both got 40 of 40. Dripstone needed 83 calls against 65 and about 7% more tokens in all.

The models come from one family and the data held only 12 tickets. On larger data Dripstone would probably need more tokens for relational tasks, because it has no joins. The [full comparison](../bench/dripstone/README.md) has every request, the misses and the limits.

## Speed

Apple M4 Pro, 20,000 documents of about 25 words, medians over three runs on a machine busy with other work. SQLite 3 runs inside the measuring process with an FTS5 index, in WAL mode with `synchronous=full`. Dripstone is a separate process behind a pipe.

| | Dripstone | SQLite |
|---|---:|---:|
| Load, documents per second | 1,729 to 1,835 | 108,081 |
| One `get` | 115 to 174 µs | 5 µs |
| `scan`, 50 rows | 377 to 647 µs | 16 µs |
| Filter all documents | 130 to 140 ms | 3.3 ms |
| Count in groups | 115 ms | 5.2 ms |
| `find`, one word | 548 to 1,080 µs | 165 µs |
| One write, safe against a power cut | 5.1 ms | 0.41 ms |
| One write, safe against a crash only | 0.31 to 0.65 ms | 0.05 ms |
| Disk | 29 MB | not measured |

SQLite is much faster at everything measured. A safe write is slow because each commit is a new file with its own directory entry to flush, where SQLite appends to one that is already open. Send many statements in one request.
