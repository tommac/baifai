# Dripstone

A database for AI agents, written entirely in BAIFAI, with a request language of its own. The database is [dripstone.bfc](dripstone.bfc) and its tests are [check.bfc](check.bfc). There is no other code in this directory.

## Build and run

```bash
make dripstone
```

This needs a Mac with Apple silicon, and `make rebuild` to have run once. The BAIFAI guest compiler builds the source. BAIFAI's own backend, [native.bfc](../toolchain/native.bfc), then writes the program, together with BAIFAI's own runtime, [native_rt.bfc](../toolchain/native_rt.bfc). No C compiler, assembler or linker takes part. The build stops on any guest failure. The binary is `target/dripstone/dripstone`.

```bash
target/dripstone/dripstone ./mydb "put task/1 title='fix login' status=open"
```

`dripstone DIR` runs the statements on stdin instead. `dripstone serve` is an MCP server with a single tool, `db`, whose one argument `q` is the statements:

```json
{"mcpServers":{"db":{"command":"/path/to/target/dripstone/dripstone","args":["serve"],"env":{"DRIPSTONE_DIR":"/path/to/mydb"}}}}
```

Any number of processes can use the same directory at once.

## The language

This is the whole manual. It is the text an agent sees as the tool description, and `help` prints it. It is 2,243 `o200k_base` tokens: about 300 for the basics, 1,190 for relationships and 750 for worked examples and the remaining commands. It is written for a model that can hold a dense rule, not for a person skimming.

```text
Dripstone keeps JSON documents by name. Send statements, one a line. A request is one atomic commit: all of it happens or none, and later lines see earlier ones.
put task/1 title='fix login' status=open pri=3 tags=[auth]   create or replace; also put NAME {json}, or put NAME any text up to the end of the line
put note/1 <<END   text of several lines follows, up to a line that is only END
set task/1 status=done owner.name=ann   change fields, keep the rest; =null removes a field
add task/1 visits=1 tags=urgent   add to a number (-1 subtracts), append to a list; starts what is missing
get task/1 task/2   |   del task/1   |   hist task/1
scan task/ status=open|blocked pri>2 title~login|crash sort -pri,title limit 5 show title,pri   names that start with task/. Tests: = != > >= < <= and ~ (contains, any case); a|b means either; owner=null finds a missing field. -pri is highest first; newest instead of sort is last changed first; from NAME continues a list that was cut
scan order/ paid=true sum total by customer sort -sum limit 2   also avg F, min F, max F, count; by is optional
Relationships. A field that holds a document's name (book='book/7') leads there, a list leads to all: scan loan/ book.author.name=Eco show reader.name,book.title
<loan/reader   the way back: the loans whose reader is this document; <sale/items.what the sales with this book in any line: scan reader/ count(<loan/reader[late=true])>2 show name,max(<loan/reader.day)
A path gives every value it reaches, repeats too; uniq(PATH) once each; (knows|<person/knows) what either gives, once each. A test holds if any value passes, != if none is equal: reader=reader/[town=Ulm]. Days are text and compare as written: day>=2025-06 day<2026. A space between tests is and; (a=1 or b=2); not a=1.
parent+ all above, parent* with itself, parent{1,2} one or two steps, <topic/parent+ all below, (<use/whole.piece)+ any path: each document once.
PATH[tests sort -day limit 3]   part of it, one value with limit 1; reader/[...] of a whole collection, no link needed. Inside [ ] and .( ) plain fields belong to the inner document or list element; name the outer row with as: scan reader/ as a show count(reader/[town=a.town born<a.born]),<loan/reader[back=null sort -day limit 1].book.title. Or ^ is one bracket out: reader/[town=^.town]. A name the inner things lack is that of the nearest thing outside that has it; an added field (let N) goes to the nearest that has what it is made from.
PATH.(E)   E for each: sum(items.(n*what.price)); .(a,b) pairs
let N=E   makes N a field of every document, used like any other: scan reader/ as a let owed=sum(<fine/reader.sum) let r=1+count(reader/[town=a.town owed>a.owed]) r<=3 show town,r,owed is the top 3 of each town. It may use itself along any chain or network, each document is worked out once, so totals roll up: let cost=price+sum(<use/whole.(n*piece.cost)) scan part/ show cost. Longest chain: let far=1+max(0,max(<use/whole.piece.far)); what lies on it: let next=<use/whole.piece[sort -far,@ limit 1] let end=if(next=null,@,next.end). Nearest above that passes a test: let near=if(parent=null,null,if(parent.open=true,parent,parent.near)).
With arguments: let ways(t)=sum(<use/whole.(if(piece=t,1,0)+piece.ways(t))) counts all routes down to t; let f(a,b)=... too; f may give many values, as in let since(d)=<loan/reader[day>d]. It may call itself with arguments that carry what was found so far, so anything worked out step by step is one statement: let f(n,s)=if(n=0,s,f(n-1,s+n)). A let may use lets that come later.
each i=items   a row for each element: scan sale/ day>2026-01 each i=items i.n>1 by i.what.author show sum(i.n). i may be any path, and several each multiply. Pairs: scan reader/ as a each b=reader/[@>a town=a.town] show b,count(both(a.wants,b.wants))
by E,E show count(),sum(n)   groups; tests after by are on groups: count()>5. Name what you compute with NAME=E, in by too. The best of each group: let it be a row of its own, as r above. A share of all: 100*sum(n)/sum(loan/.n); a whole collection with tests, as in first(loan/[reader=^.reader sort day limit 1]), counts once a group; for one that differs from row to row, sum(count(...)). A total inside a total is the group's: sum(if(n>avg(n),1,0)), min(if(day=max(day),@,null)). Without by, show with nothing but totals, as in show max(born), is one row for all; show @,count(wants) is a row for each.
Functions: count sum avg min max any no uniq first last over many values (any: is there one, no: none), both(a,b) minus(a,b) has(a,b) sets in common, in a but not b, a has all of b; if(test,x,y) round(x,2) abs floor len(text) lower cut(day,0,7) the month, from character 0, 7 long (cut(day,5,2)=7 is July); cat days(day); + - * / %, 7/2 is 3.5; x or 0 when x is null.
All: no(PATH[no(...)]), every wanted book has a loan: no(wants[no(<loan/book)]).
Nothing: sum and count give 0, min max avg null; null in arithmetic gives null, sorts below every value and is a group of its own.
@ is the document's name; names compare by number, book/9<book/10. Rows start with that name, or the by values; then show. 50 rows or 1000 groups unless limit N.
Hard questions: put each step in a let, then show. Worked out:
Q: The reader with the most fines in each town (lower number first), the sum, and its share of the town's in percent
scan reader/ as a let f=sum(<fine/reader.sum) no(reader/[town=a.town (f>a.f or (f=a.f @<a))]) show town,@,f,round(100*f/sum(reader/[town=a.town].f),2)
Q: For each author and month of 2025 with over 3 loans: loans, different readers
scan loan/ day>=2025 day<2026 by book.author,cut(day,0,7) count()>3 show count(),count(uniq(reader))
Q: For each topic at the top: the books in it and all below, and how many levels lie below
scan topic/ parent=null let deep=if(parent=null,0,1+parent.deep) show count(<topic/parent*.<book/topic),max(<topic/parent*.deep)
Q: For each part that is in no other: its cost with all in it, how many different basic parts (nothing in them) it needs, which of these costs most counting pieces, and how many of it
scan part/ as a no(<use/piece) any(<use/whole) let cost=price+sum(<use/whole.(n*piece.cost)) let amt(t)=if(@=t,1,sum(<use/whole.(n*piece.amt(t)))) let low=(<use/whole.piece)+[no(<use/whole)] let top=a.low[sort -(price*a.amt(@)),@ limit 1] show cost,count(low),top,amt(top)
Q: Pairs of readers of one town who both had at least 2 of the same books: how many
scan reader/ as a let had=uniq(<loan/reader.book) each b=reader/[@>a town=a.town] count(both(a.had,b.had))>1 show b,count(both(a.had,b.had))
Q: For each reader: the longest time in days between two loans that follow each other, and the later one
scan loan/ let prev=loan/[reader=^.reader (day<^.day or (day=^.day @<^.@)) sort -day,-@ limit 1] let gap=days(day)-days(prev.day) by reader show max(gap),first(loan/[reader=^.reader sort -gap,@ limit 1])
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

### Relationships

A field that holds the name of another document is a relationship. Nothing has to be declared, and there are no join clauses: a path follows names in either direction, as far as asked, and a value can be worked out from other documents, which can themselves be worked out.

```text
scan order/ by customer.region show count(),sum(total)
scan emp/ sal>1.9*avg(emp/[dept=^.dept].sal) show sal
scan customer/ count(uniq(<order/customer.lines.sku.cat))<4 show name
scan part/ let cost=price+sum(<bom/part.(qty*sub.cost)) show cost
```

The last line gives the full cost of every part, with all parts inside it at any depth. In SQL it is a recursive query with a temporary table of paths:

```sql
with recursive t(r,x,q) as(select id,id,1 from part union all select t.r,b.sub,t.q*b.qty from t join bom b on b.part=t.x)
select r,sum(q*p.price) from t join part p on p.id=t.x group by r
```

SQL follows every path and adds up; Dripstone works each part out once. A question of this kind that branches a lot can therefore stop being answerable in SQL as the data grows, unless it is written in several steps.

It is built around how models write:

- **One way to say each thing, in words they already know.** Over 18 common tasks it takes 168 tokens, against 309 for the JSON form below and 353 for SQL. Statements for hard relationship questions are 33% to 47% as long as in SQL.
- **Forgiving where the meaning is clear.** `put` also answers to `insert`, `status = 'done'` to `status=done`, `sort -pri` to `order by pri desc`. An apostrophe inside `'don't stop'` needs no escape, in names too. Before a space or a sign it needs one, `\'`, because there it ends the text.
- **Strict where a guess could lose data.** A `;` after a field value, a missing comma, an unclosed bracket or two branches in one request are refused, never stored as text. So is anything but a comma, `{`, `[` or `(` that touches a name in quotes, as in `put 'task/1'=5`, and a value that begins with a comma. So is a version check in the wrong place: `set task/1 status=done@3`, `put task/1 @3 status=done` and `del task/1 @3` change nothing and answer that it goes after the name, `task/1@3`. Unquoted text that ends in `@` and a number is refused for the same reason; `pkg='react@18'` stores it. An earlier version stored such a check as text, or ignored it.
- **An error says what would have been right**, and a failed version guard already contains the current value, so the retry needs no extra read.
- **Nothing is cut silently.** A list that stops early ends with how to continue.
- `sum` is exact to 18 digits or says `"over 18 digits"`. `avg` is rounded to six more decimals than its input.

### JSON form

A program can send `{"o":[ops],"b":branch,"at":version,"max":reply bytes,"id":retry key,"by":author}`, or a bare array of ops, and gets `{"n":version,"r":[results]}` or `{"e":[op index,code,detail],"n":version}`. `{"q":"statements"}` returns `{"t":"reply"}`; a branch, version or retry key goes into the first lines of `q`, and one beside it is refused. In `serve`, a line that is not JSON is one statement, and its reply ends with an empty line.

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

A commit is appended to a log and flushed. Writers take turns through a file lock, so version guards always hold. The system releases the lock when a process ends, also when it is killed. **A process that is stopped but not ended while it holds the lock blocks other writers for as long as it is stopped.** Readers do not take the lock. A torn tail left by a crash is recognised by its checksum and written over.

When the log reaches 256 KB it is merged into sorted files and a new log starts. Sorted files never change once they are named, and a process that was asleep notices that its log was replaced before it writes.

The file `v1` beside the data holds what was worked out before: columns of fields, parsed lists and the word index. It makes the first question of a new process fast. It can be deleted at any time; the next processes build it again. `check` compares it with the data.

**Stores from before 24 December 2026 are not read.** That version kept one file per commit. This one says so and changes nothing. To move the current values, use the old program: `scan` each collection and send the rows back as `put NAME {json}`. History does not move.

## What is not BAIFAI

The database, its tests, the backend that turns them into programs and the runtime inside those programs are all BAIFAI. There is no C, and nothing is linked in: the program talks to macOS directly. What remains outside:

- **To build:** `make`, a few shell tools, and BAIFAI's bootstrap host `target/release/baifai`, which is written in Rust. It runs the guest compiler, checks its output against its own, and runs the backend once on itself. The program that comes out must then write exactly the same program.
- **To run:** `/bin/sleep`, used by `wait`. [feedback.json](feedback.json) proposes the BAIFAI change that would remove it.

The backend writes programs for macOS on ARM64 and nothing else. The C it replaced could in principle have been built for Linux, though that was never tried.

## Guarantees and limits

- **A reply to a write means it is on the drive.** That includes flushing the drive's own cache. Every point where a process can die or a disk call can fail is tested. A real power cut is not.
- `BAIFAI_FS_FLUSH=os` makes a write about a hundred times faster, 30 to 45 µs instead of 4 to 5 ms. Commits then survive a crash of the process, but a power cut can lose the latest ones.
- Every file has a checksum. Log and manifest checksums are verified when read. Data files are verified by `check` and before each merge, **not on each read**.
- **A process that asks about all documents keeps them in memory.** Opening a store takes 2 MB. After a question over all of 20,000 documents, 7 MB on disk, a process used 141 MB; with 100,000 documents, 34 MB on disk, 128 MB. Loading took up to 141 and 231 MB.
- Merging is done in small steps. The longest commit was 14 ms while loading 100,000 documents, and 40 ms while loading 20,000 with the drive flushed each time.
- If BAIFAI traps, the process exits and the client must restart it. On a full disk it may also exit without replying. In both cases stored data stays intact. Send an `id` so that a retry cannot write twice.
- **Update if more than one process writes to a store.** From commit `c495238` of 24 December 2026 until [pull request 11](https://github.com/tommac/baifai/pull/11), Dripstone could lose confirmed writes. The source tagged `v2.0.0` has this fault. When enough commits of other processes, about 16 or more, arrived during one merge, the next process to open the store could read wrong data without an error, write that into the next merge, or die with `E_HEAP_LIMIT`. Then every later process died at the same point. In a test with eight writers that did not wait for the drive, three runs of about 44,000 confirmed additions lost 0, 9 and 15. With the default setting, after 6,194 confirmed changes by eight writers, a new process read 27 of 20,000 documents wrong; the fixed version read all of them right from the same store. The fixed version opens the 20 stores at hand that had got stuck, merges them and goes on. It cannot bring back what an earlier merge left out, and `check` does not report that.
- Limits: names 512 bytes, requests 32 MB and 100,000 ops, JSON depth 64, branches 16 deep, vectors 4,096 numbers.
- There are no indexes to declare. A question over a collection reads the columns it needs, in memory. `near` reads every candidate. A value over about 1 KB is cut in a `scan` row; read it with `get`.
- No network listener, user accounts or encryption. File permissions are the only access control.
- Runs only on macOS on Apple silicon.
- The backend is new. It is tested against BAIFAI's virtual machine, not proved correct. 60 functions have a second, hand-tuned version in [native_rt.bfc](../toolchain/native_rt.bfc). It is used only while the function it stands for is unchanged, and both are compared on random input.
- `baifai verify` does not certify the whole program. Of 1,346 functions it proves 54, finds no fault in 398 and reports 894 counterexamples: 689 overflows and 205 recursions that do not shrink, at argument values the program is not meant to pass. None of the tests triggered one.
- At an earlier version (`at N`) the remarks under a reply can be worded differently. The rows are the same.

## Tests

```bash
make dripstone-check
```

| Test | What it does |
|---|---|
| crash | kills the process before and after every disk step, and makes every step fail: 735 faults |
| model | random writes, guards, branches, trims and reads of the past, checked against a model |
| procs, stale | processes race on one counter; an open process follows 12 log replacements |
| order | every step of a writer that replaces the log, with a second writer run or killed at each of its own steps in between: more than 2,200 orders, none left to timing |
| carry | a writer replaces the log while another commits 70 documents, before each of its 42 steps in turn: a new process must read all of them, before and after the next merge |
| damage | flips one bit anywhere: it must be reported or harmless |
| lang | 72 programs in the language against exact replies, 37 of them refusals |
| quotes | 400 texts full of quotes at each of 17 places that take a text or a name, written as they are and in JSON: both must mean the same |
| query | random filters, totals, orders and groups, checked against a model |
| joins | 222 statements with joins, recursion and ranking, compared with SQLite's answers to the same questions |
| ways | the same question by two ways: from stored columns and from the documents, now, at an earlier version, after undone commits and page by page |
| ranks | 320 questions about what comes before a row, each by the short and the long way |
| keys | keys that would be ignored are refused; a store of the earlier version is left alone |
| lfuzz, fuzz, proto | damaged programs and requests; every op, MCP and errors against exact replies |

All 47 cases pass. They take a few minutes on a busy machine, most of it in `order`. Faults were planted to test the tests. In earlier versions there were 21 in the language and nine in the storage code, and cases were added until all were caught. In this one there were seven in the stored columns and one in the ranking rule, and all eight were caught. So were seven in how a quote ends and six in what may follow a name in quotes. `make files-check` tests the file-write effect by itself, including 10,000 names raced by two processes.

`make backend-check` tests the backend and runtime ([native.bfc](../tests/native.bfc)): the answers must match the virtual machine's, 27 programs must stop with the right error, and values must survive repeated memory collection. The hand-tuned routines must agree with the plain ones in 8,000 random cases, also on maps of more than 32 entries, which are stored in two forms, and every one of them must still be in use. Of 14 bugs planted there it catches 12. The other two only waste memory. Outside this repository, 570 random programs were run on the virtual machine and as machine code, normally and while collecting memory after every kilobyte. One differed: slicing a text in the middle of a character. The C runtime had the same fault. It is fixed, and that program now agrees.

Outside this repository, random questions were compared with SQLite 3.55.0's answers on the final builds: 8,000 with nested joins and 2,400 about ranking, with no difference. SQLite could not parse some of the deepest ones; those are left out. While this version was built the same comparison found real faults, among them sort keys that were ignored, rows repeated between pages and totals taken over the wrong group. All are fixed. An older comparison, of the basic statements, ran 52,043 against an independent model.

### Agents writing it from the manual

These rounds used the first manual, of 513 tokens, before relationships were added. Fresh agents got only the manual and tasks in plain English, ran nothing, and were graded on their first attempt.

| Round | Tasks | Small model | Small model | Mid-size model |
|---|---:|---:|---:|---:|
| 1 | 30 | 26 | 28 | 27 |
| 2, new tasks, manual revised | 30 | 26 | 27 | 30 |
| 3, weak spots only, revised again | 12 | 12 | 12 | not run |

A task counts only when the reply and the stored data match the reference exactly. No failed attempt in these rounds damaged existing data. In round 1 most misses were things the manual did not say. In round 2 two misses were two agents dropping the dashes from a text, two were a correct answer by another route, and three were wrong: two sorts and one backwards walk. Both forms are now accepted or explained. The agents all came from one model family, the samples are small, and round 3 was aimed at known problems, so its score is not an estimate of general use.

### Against SQL, relationship questions

Fresh agents wrote one statement for each question, with no tools and one attempt, from the manual or from the SQL schema. The last two exams are much harder than ordinary reporting. Right on the first attempt, of 24:

| Exam, new to the agents and to the database | Opus 5.6: SQL, Dripstone | Sonnet 5.6: SQL, Dripstone | Haiku 5.5: SQL, Dripstone |
|---|---:|---:|---:|
| unseen-1 | 24, 24 | 24, 22 | 23, 17 |
| unseen-2 | 24, 24 | 24, 24 | 24, 11 |
| unseen-3, much harder | 24, 23 | 23, 24 | 15, 1 |
| unseen-4, much harder | 24, 24 | 24, 23 | 20, 1 |

- **The two larger models do equally well with both**, and write 33% to 47% as much text with Dripstone.
- **The smallest model does far better with SQL.** It knows SQL from its training and does not master this manual.
- The total bill, manual and thinking included, is about the same on the hardest exams and higher with Dripstone on the easier ones.

The [full record](../bench/dripstone/joins/README.md) has every question, answer and attempt, and an earlier exam in which SQL also led.

### Against SQL, single requests

These sessions used the first manual. Other fresh agents got the same 30 one-request tasks for either Dripstone or SQLite, whose schema already had versions, history, full-text search and retry keys. Again only first attempts count. The table shows 5 sessions per model and database.

| | Tasks right | Request tokens per session | All tokens per session |
|---|---:|---:|---:|
| Small model, Dripstone | 142 of 150 | 407 | 6,485 |
| Small model, SQL | 149 of 150 | 947 | 12,301 |
| Mid-size model, Dripstone | 148 of 150 | 395 | 5,123 |
| Mid-size model, SQL | 147 of 150 | 972 | 6,985 |

- **SQL was slightly more accurate.** Over three such runs Dripstone got 870 of 900 right and SQL 883.
- **Nine Dripstone writes damaged data, and no SQL write did.** All nine came from two small-model sessions that did no thinking. No SQL session skipped thinking, so how SQL would do there is unknown. Five of the nine were a misplaced version check, which is refused since then. The comparison has not been repeated.
- **Ten relational tasks through a tool:** both got 40 of 40. Dripstone needed 83 calls against 65 and about 7% more tokens in all.

The models come from one family and the data held only 12 tickets. Dripstone had no joins then. The [full comparison](../bench/dripstone/README.md) has every request, the misses and the limits.

## Speed

Against SQLite 3.55.0, the newest release on 24 December 2026, on an Apple M4 Pro that was busy with other work. SQLite is built with `-O3 -mcpu=native` and without locking between threads, and runs in WAL mode with `synchronous=full`, a 256 MB cache and memory mapping. "Times" above 1 means Dripstone is faster. Processor time is counted in cycles, which other work disturbs less.

**Joins,** 20,000 orders, 40,000 lines and seven smaller collections. SQLite has nine indexes and statistics; Dripstone was told nothing. Each question is asked again in a process that is already warm. SQLite runs inside the measuring program with its statements prepared once, its best case. Dripstone reads a request from a pipe, parses it and writes the reply.

| Question | Dripstone, 1,000 cycles | SQLite, 1,000 cycles | Times |
|---|---:|---:|---:|
| One order and its customer | 7.1 | 5.0 | **0.70** |
| One customer, order totals | 8.8 | 13.3 | 1.51 |
| Filter by a joined field, top 10 | 1,219 | 3,470 | 2.85 |
| Group by a joined field | 2,349 | 20,586 | 8.76 |
| Four collections, sum by category | 3,402 | 16,895 | 4.97 |
| Without any match | 2,007 | 5,325 | 2.65 |
| Above the average of its own group | 593 | 1,605 | 2.70 |
| Everyone below each person | 2,015 | 10,138 | 5.03 |
| Everyone below one person | 71 | 140 | 1.97 |
| Rolled-up costs of all parts | 1,423 | 6,789 | 4.77 |
| Everything reachable from one node | 425 | 3,424 | 8.07 |
| Distinct values through three joins | 6,095 | 57,234 | 9.39 |
| **Geometric mean** | | | **3.50** |

If SQLite has to parse its statement each time, the mean is 4.03, and behind the same kind of pipe 4.17; the first row is then 1.68 and 2.01.

**One collection,** 20,000 documents of about 25 words, both databases as servers on a pipe, SQLite with a full-text index. Median time of one request:

| | Dripstone | SQLite | Times | Times, in cycles |
|---|---:|---:|---:|---:|
| Load, a document | 2.0 µs | 4.5 µs | 2.25 | 2.08 |
| One new document, safe against a crash | 31 µs | 90 µs | 2.89 | 4.48 |
| One new document, safe against a power cut | 4.8 ms | 5.0 ms | 1.05 | 2.55 |
| Change one field, safe against a crash | 29 µs | 31 µs | 1.06 | **0.86** |
| Change one field, safe against a power cut | 4.1 ms | 4.0 ms | **0.99** | **0.87** |
| One `get` | 9.0 µs | 11.3 µs | 1.24 | 1.62 |
| `scan`, 50 rows | 22 µs | 24 µs | 1.11 | 1.22 |
| Filter all documents | 31 µs | 318 µs | 10.3 | 0.99 |
| Filter and sort, top 10 | 107 µs | 560 µs | 5.21 | 1.29 |
| Count in groups | 280 µs | 2,395 µs | 8.55 | 8.99 |
| Sum in 500 groups | 189 µs | 1,039 µs | 5.49 | 2.40 |
| `find`, one word | 38 µs | 88 µs | 2.33 | **0.28** |
| `find`, three words | 64 µs | 233 µs | 3.66 | 3.47 |
| Disk | 15 MB | 11 MB | **0.73** | |

Both run on one thread. The time is that of a typical request, the median. The cycles are the average of all requests of a kind, and the first one after loading also builds the columns or the word index, once: that is why the averages for filtering and for `find` with one word look so much worse than their times. Counted without that first request, one word takes 346,000 cycles against 532,000 for SQLite, and filtering all documents 210,000 against 4,907,000. A new document is four statements for SQLite, each a round trip.

**A new process for every question** is a different matter, because starting costs both about 7 million cycles or more.

- Over 20,000 documents, both took 7 to 14 ms for a question. Dripstone used 1.1 to 2.2 times fewer cycles in one run. In another, `find` took 0.86 times as many as SQLite's, so SQLite was ahead there.
- The 36 questions of the last three exams, as the agents wrote them: on the exam's data Dripstone was faster in 25 of 36, 1.17 times in the geometric mean. On ten times the data it was faster in 24 of 36, 2.59 times in the mean. **In the other 12 it was up to 6 times slower**, and over all 36 together the two are about equal (0.96).
- **When many small writes alternate with questions from new processes, SQLite wins:** with 5 new documents between questions 11.7 against 10.9 million cycles, with 400 of them 78 against 11.

The first version of Dripstone was slower than SQLite at everything measured. It is now faster at most things, not at all of them.
