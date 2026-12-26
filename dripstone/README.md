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

This is what an agent sees as the tool description, and what `help` prints: 630 `o200k_base` tokens. Questions over related documents have a text of their own, `help relations`, of 1,735 tokens, and the first text says when to ask for it. Until 26 December 2026 both were one text, sent with every request, and [agents did worse with it](../bench/dripstone/README.md#three-manuals) than with the first, short one. Both are written for a model that can hold a dense rule, not for a person skimming.

```text
Dripstone keeps JSON documents by name. Send statements, one a line. A request is one atomic commit: all of it happens or none, and later lines see earlier ones.
put task/1 title='fix login' status=open pri=3 tags=[auth]   create or replace; also put NAME {json}, or put NAME any text up to the end of the line
put note/1 <<END   the document is the text of several lines that follows, up to a line that is only END; in a field: {"body":"one\ntwo"}
set task/1 status=done owner.name=ann   change fields, keep the rest; =null removes a field
add task/1 visits=1 tags=urgent   add to a number (-1 subtracts), append to a list; starts what is missing
get task/1 task/2   |   del task/1   |   hist task/1
scan task/ status=open|blocked pri>2 title~login|crash sort -pri,title limit 5 show title,pri   names that start with task/. Tests: = != > >= < <= and ~ (contains, any case); a|b means either; owner=null finds a missing field. -pri is highest first; newest instead of sort is last changed first; from NAME continues a list that was cut
scan order/ paid=true sum total by customer sort -sum limit 2   also avg F, min F, max F, count; by is optional
Counts, sums, averages, groups and chains of links need only this page. When one question follows names in fields from document to document (orders by their customer's region), ranks within each group or recurses through fields, first send help relations by itself: it shows how one scan answers that.
find refund policy in note/ limit 5   full text, best first; no other options
link a REL b   |   unlink a REL b   |   walk a REL depth 3   |   walk b <REL   (backwards: who links to b). A link is not a field: walk finds it, scan does not
vec NAME [numbers]   |   near [numbers] limit 5
log VERSION   changes after it   |   wait VERSION MS   the same, once there are any
fork NAME   |   merge NAME   |   drop NAME   |   trim VERSION   |   stat   |   check
Every commit gives what it writes the next version, one count for the whole store. NAME@7 in put, set, add or del: only if it is still at version 7; NAME@0: only if absent.
First lines may be: on BRANCH, at 7 (read the whole store as it was at version 7), id KEY (a retry with the same key is not run twice), by WHO, max BYTES.
Quote text that has spaces: 'like this'. Replies are NAME@VERSION value, or NAME none. Errors start with ! and change nothing.
```

`help relations` prints this:

```text
Relationships. A field that holds a document's whole name (book='book/7', not 7) leads there, a list leads to all: scan loan/ book.author.name=Eco show reader.name,book.title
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
- **A request that means something else than it says is refused, with the right form.** `set` stores and does not calculate, so `set credit/acme balance=balance-40` answers `add credit/acme balance=-40`; before, it replaced the number by that text. The same goes for `balance-=40`. Text such as `slot=slot-4` is stored where the field holds no number, and quoted text always. A total gets its name in `show`: `by who n=count()` tests a field `n`, and `sort -count` sorts by a field `count`, so both are refused when no document has that field. `find` takes nothing after `in PREFIX/` and `limit N`; before, `show title` there turned the whole line into search words.
- **A link is not a field.** `scan ticket/ duplicate_of=ticket/3` finds fields only. When it finds nothing and there are such links, the reply says so and gives the `walk` that lists them.
- **An error says what would have been right**, and a failed version guard already contains the current value, so the retry needs no extra read.
- **Nothing is cut silently.** A list that stops early ends with how to continue.
- **Numbers are exact where they fit, and floats where they don't.** The values of a field, or of one calculation over all rows, are exact numbers as long as each of them fits in 18 digits with up to 9 decimals. Money, counts and percentages stay exact. Otherwise all of them are decimal floats: 17 digits and a power of ten, from 10^-38 to 10^38. 0.1 + 0.2 is 0.3 either way, and a sum does not depend on the order of the rows. `/` and `avg` show 6 decimals, more for small results, and go on with all 17 digits: `1/3*3` is 1. A result that is too large says `"too many digits"`.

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
| `["trim",seq]` `["stat"]` `["check"]` `["help","relations"?]` | upkeep |

## How it stores data

A commit is appended to a log and flushed. Writers take turns through a file lock, so version guards always hold. The system releases the lock when a process ends, also when it is killed. **A process that is stopped but not ended while it holds the lock blocks other writers for as long as it is stopped.** Readers do not take the lock. A torn tail left by a crash is recognised by its checksum and written over.

When the log reaches 256 KB it is merged into sorted files and a new log starts. Sorted files never change once they are named, and a process that was asleep notices that its log was replaced before it writes.

Files beside the data hold what was worked out before, so that the first question of a new process is fast: `v1` columns of fields and parsed lists, `v2` the word index, which is read only when a search needs it. Documents changed since then are caught up with when a question uses their columns, and once enough has changed, a write brings the files up to date. `v0` and `v3`, 16 bytes each, count how much processes had to work out or read again because the files did not have it yet; that decides when they are written again. All can be deleted at any time; the next processes build them again. `check` compares them with the data. Files that an earlier version left are replaced.

**Stores from before 24 December 2026 are not read.** That version kept one file per commit. This one says so and changes nothing. To move the current values, use the old program: `scan` each collection and send the rows back as `put NAME {json}`. History does not move.

## What is not BAIFAI

The database, its tests, the backend that turns them into programs and the runtime inside those programs are all BAIFAI. There is no C, and nothing is linked in: the program talks to macOS directly. What remains outside:

- **To build:** `make`, a few shell tools, and BAIFAI's bootstrap host `target/release/baifai`, which is written in Rust. It runs the guest compiler, checks its output against its own, and runs the backend once on itself. The program that comes out must then write exactly the same program.
- **To run:** `/bin/sleep`, used by `wait`. [feedback.json](feedback.json) proposes the BAIFAI change that would remove it.

`make` writes programs for macOS on ARM64. A second backend, [toolchain/native_x86.bfc](../toolchain/native_x86.bfc), writes static programs for Linux on x86-64 from the same modules: after `make zero-linux`, `target/cli/linux-x86_64/native_x86 --allow fs.read,fs.write,clock,proc target/dripstone/dripstone.bf target/cli/linux-x86_64/native_linux.bf OUT` makes the database. It passes the 68 checks that `make dripstone-check` had until 26 December 2026 in a container that emulates the processor. No real x86-64 processor has run it, so its speed there is not known. There is no backend for Linux on ARM64.

## Guarantees and limits

- **A reply to a write means it is on the drive.** That includes flushing the drive's own cache. Every point where a process can die or a disk call can fail is tested. A real power cut is not.
- **At most one commit is unanswered** when the process dies, also when requests are sent without waiting and with `BAIFAI_FS_FLUSH=os`. Replies to reads can arrive together.
- `BAIFAI_FS_FLUSH=os` makes a write about a hundred times faster, 30 to 45 µs instead of 4 to 5 ms. Commits then survive a crash of the process, but a power cut can lose the latest ones.
- Every file has a checksum. Log and manifest checksums are verified when read. Data files are verified by `check` and before each merge, **not on each read**.
- **A process that asks about all documents keeps them in memory.** Opening a store takes 2 MB. After questions over all of 20,000 documents, 7 MB on disk, a process used 36 MB; with 100,000 documents, 34 MB on disk, 136 MB. Loading took up to 204 and 349 MB. SQLite needs far less: 3 to 4 MB for questions about hierarchies of 22,000 parts, where Dripstone took 10 to 38.
- **A question that explodes ends the process.** One that works out many millions of combinations can run out of memory. The process then stops with `E_HEAP_LIMIT` instead of a reply, and a server has to be started again; stored data stays intact. A BAIFAI program cannot catch this limit yet; [feedback.json](feedback.json) proposes the change.
- Merging is done in small steps. The longest commit was 151 ms while loading 100,000 documents and 5 ms while loading 20,000, on a machine busy with other work. A write by a process of its own now and then also brings `v1` up to date: one of 400 changes did, with nine times the work of the others.
- Beside floats, a number of 18 digits is rounded to 17. A stored number that is longer than that can be read, compared with a constant, sorted and summed, but a calculation or a join with its field is refused with `LIMIT`. Keep IDs of 18 digits and more as text. A result past 10^38 matches no comparison.
- If BAIFAI traps, the process exits and the client must restart it. On a full disk it may also exit without replying. In both cases stored data stays intact. Send an `id` so that a retry cannot write twice.
- Limits: names 512 bytes, requests 32 MB and 100,000 ops, JSON depth 64, branches 16 deep, vectors 4,096 numbers.
- There are no indexes to declare. A question over a collection reads the columns it needs, in memory. `near` reads every candidate. A value over about 1 KB is cut in a `scan` row; read it with `get`.
- No network listener, user accounts or encryption. File permissions are the only access control.
- Runs only on macOS on Apple silicon.
- The backend is new. It is tested against BAIFAI's virtual machine, not proved correct. 98 functions have a second, hand-tuned version in [native_rt.bfc](../toolchain/native_rt.bfc). It is used only while the function it stands for is unchanged, and both are compared on random input.
- `baifai verify` does not certify the whole program. It was last run on the version of 24 December, not on this one, which has 1,824 functions. Of 1,629 functions then it proved 63, found no fault in 478 and reported 1,088 counterexamples: 813 overflows, 273 recursions that do not shrink and 2 divisions by zero, at argument values the program is not meant to pass. None of the tests triggered one.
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
| wait | the same with a client that waits for each reply before it sends the next request: 729 faults |
| order | every step of a writer that replaces the log, with a second writer run or killed at each of its own steps in between: 2,254 orders, none left to timing |
| damage | flips one bit anywhere: it must be reported or harmless |
| lang | 104 programs in the language against exact replies, 58 of them refusals; the size of the manual |
| quotes | 400 texts full of quotes at each of 17 places that take a text or a name, written as they are and in JSON: both must mean the same |
| query | random filters, totals, orders and groups, checked against a model |
| joins | 222 statements with joins, recursion and ranking, compared with SQLite's answers to the same questions |
| args | 11 programs with fields that take arguments, one of them an agent's answer to a hard question: a path as an argument is the one name it gives, null, or a refusal, with one argument and with several |
| ways | the same question by two ways: from stored columns and from the documents, now, at an earlier version, after undone commits and page by page |
| routes | 160 questions about 200 things at once, where the database starts from what can matter and works back, and about 37 at a time, where it looks at every pair |
| pairs | 240 joins on two or three fields, each side with no, one or several values, against looking at every pair |
| nums | 32 rounds of whole numbers written with random powers of ten: sums, products, differences, comparisons and largest values, scaled back, must be exactly those of the whole numbers |
| waits | 120 fields with arguments that need themselves in the rows before, chains through 600 things and wide numbers with gaps, against looking at each; chains through 3,000 things, all at once and 100 at a time |
| carry | a process that replaces the log while another commits 70 documents, at each of 42 steps: the new log must have them |
| ranks | 320 questions about what comes before a row, each by the short and the long way |
| keys | keys that would be ignored are refused; a store of the earlier version is left alone |
| lfuzz, fuzz, proto | damaged programs and requests; every op, MCP and errors against exact replies |

All 69 cases pass. They take two to three minutes on a busy machine, most of it in `order`. Faults were planted to test the tests. In earlier versions there were 21 in the language and nine in the storage code, and cases were added until all were caught. Seven in the stored columns, one in the ranking rule, seven in how a quote ends and six in what may follow a name in quotes were caught too. `waits` was written for two faults found in this version, and shows both, and two planted in how long chains are followed; its first form missed those two, because its chains were too short for the faster way. In the code that picks the way to answer a question, most planted changes go unnoticed, because they only make it pick another way: of 30, 26 passed the tests, and those 26 gave the same answers as the real build to 5,900 random questions. **So the tests do not show when a question becomes slower.** `make files-check` tests the file-write effect by itself, including 10,000 names raced by two processes.

`make backend-check` tests the backend and runtime ([native.bfc](../tests/native.bfc)): the answers must match the virtual machine's, 27 programs must stop with the right error, and values must survive repeated memory collection. The hand-tuned routines must agree with the plain ones in 8,000 random cases, and every one of them must still be in use. Of 14 bugs planted there it catches 12. The other two only waste memory. Outside this repository, the tests of 873 programs of the [code library](https://github.com/tommac/baifai-library) hold as machine code, with the hand-tuned routines and without. 570 random programs were run on the virtual machine and as machine code, normally and while collecting memory after every kilobyte. One differed: slicing a text in the middle of a character. The C runtime had the same fault. It is fixed, and that program now agrees.

Outside this repository, random questions were compared with SQLite's answers on the final build, or with a plain model where SQL cannot say it: 3,000 with nested joins, 4,800 about ranking, 12,000 with fields that need themselves and 24,000 with such fields that also take arguments, with no difference. SQLite could not parse some of the deepest ones; those are left out. The same comparisons found real faults while the database was built. The last ones, both in fields with arguments that need themselves in earlier rows, as in `let f(t)=max(n/[i<^.i f(3)<=9].c) or 0`: with 20 rows or more, a row could keep a value read before it was final. Eleven questions in 3,600 of that kind showed the first fault and one the second. The version of 24 December also gave wrong totals, without a word, when a scan was named `as a` and a path like `<line/a` in a `let` met a field `a`. All are fixed.

One more stood in every version from 24 to 26 December. With two or more arguments, a path that gives one name reached the definition as a list of that name, so in `let bl(x,k)=if(@=x,v,bl(parent*[parent=x],k))` the test `@=x` never held, and the answer was null or `none` without a word. With one argument it was right. Now both are the same: one name is that name, nothing is null, and several are refused with what to write instead. And a definition that says what is to be for a missing argument, as `let f(x)=if(x=null,0,1+f(x.parent))` does, is followed also when it has only one argument and needs itself; before, that gave null. A definition that doesn't say it still gives null there, so that a chain ends.

**With several writers at once, the version of 24 December, which is in the source of releases 2.0.0 and 2.0.1, can lose writes it has confirmed.** A merge of the log carries over the commits that arrive meanwhile. From about 16 of them on, the map that holds them is a tree, and a routine of the runtime read it as a flat list. This version reads both forms. Eight writers now made 766,302 changes in 45 seconds, and none was missing afterwards. `carry` in the tests shows the fault. This version also opens stores that had got stuck in this way: 20 of 20 took 3,000 more writes each. What an earlier merge left out stays lost, and `check` does not report it.

Numbers have a comparison of their own, with exact decimal arithmetic as the judge: whole numbers, decimals, floats of 17 digits and powers of ten from 10^-25 to 10^26 in one collection. 13,200 questions gave no wrong answer. It found that `sum` and `avg` left out every number of more than 18 digits without a word, and that a product beside a very large one lost its decimals. Both faults were in every version before this one, and both are fixed. In 1.4% of the questions a field had a number of more than 17 digits beside floats, and the calculation was refused.

An older comparison, of the basic statements, ran 52,043 against an independent model.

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
- **Nine Dripstone writes damaged data, and no SQL write did.** All nine came from two small-model sessions that did no thinking. No SQL session skipped thinking, so how SQL would do there is unknown. Five of the nine were a misplaced version check, which is refused since then.
- **Three later runs of the same tasks:** 817, 850 and 856 of 900 right, with 19, 3 and 3 damaging writes. SQL got 887 in the first of them and was not run on these tasks again. The first came after the manual had grown to 2,243 tokens, the second after it was split, the third after a misleading sentence was corrected. The mid-size model now gets 449 of 450. The small model gets 407, below its 427 in the first run: 39 of its 43 misses are in two sessions that did no thinking.
- **20 new tasks nobody had seen:** SQL 196 of 200, Dripstone 175, for fewer tokens. Dripstone cannot do two of them in one request: titles in a `walk`, and `hist` with the oldest first. The mid-size model missed a third, because `find` returns documents with any of the words and the manual does not say so. [All runs](../bench/dripstone/README.md#four-runs).
- **Ten relational tasks through a tool:** both got 40 of 40. Dripstone needed 83 calls against 65 and about 7% more tokens in all.

The models come from one family and the data held only 12 tickets. Dripstone had no joins then. The [full comparison](../bench/dripstone/README.md) has every request, the misses and the limits.

## Speed

Measured on 25 December 2026 against SQLite 3.53.2 on an Apple M4 Pro that was busy with other work. The version before this one was measured against 3.55.0, the newest. SQLite has the indexes that fit the questions and its statistics (`ANALYZE`); Dripstone was told nothing. "Times" above 1 means Dripstone is faster.

**Questions over related documents:** the 36 of the last three exams, as the agents wrote them, on the exam's data and on ten times as much. In a running process both are servers on a pipe and are asked the same question again and again; in a new process, starting and opening the database count too.

| 36 questions | Faster in | Geometric mean | Least | Most | All together |
|---|---:|---:|---:|---:|---:|
| Running process, exam data, cycles | 33 | 3.26 | **0.75** | 46 | 3.38 |
| Running process, ten times the data, cycles | 36 | 7.66 | 1.34 | 566 | 5.20 |
| New process, exam data, cycles | 35 | 1.85 | **0.92** | 9 | 1.52 |
| New process, exam data, time | 35 | 1.44 | **0.94** | 4 | |
| New process, ten times the data, cycles | 36 | 5.40 | 1.11 | 238 | 4.08 |
| New process, ten times the data, time | 36 | 4.27 | 1.04 | 148 | |

**Three questions are still slower than in SQLite, all on the small data in a running process:** 0.75, 0.88 and 0.94 times its speed, a difference of at most 2 million cycles, about half a millisecond. The slowest settles debts in 14 steps that each depend on the one before, for one to 14 rows at a time, and Dripstone's work for each step costs more than the rows do.

Following chains to any depth in hierarchies of 22,000 parts takes 15 million cycles upwards (SQLite 28), 13 downwards (18) and 39 for the depth of every part (62), each in a new process.

**One collection,** 20,000 documents of about 25 words, both as servers on a pipe, SQLite in WAL mode with `synchronous=full`, a 256 MB cache, memory mapping and a full-text index. Median time of a request, middle of five runs:

| | Dripstone | SQLite | Times | Lowest and highest run |
|---|---:|---:|---:|---:|
| Load, a document | 2.2 µs | 6.5 µs | 2.95 | 2.65 to 3.48 |
| One new document, safe against a crash | 51 µs | 170 µs | 3.25 | 2.79 to 3.45 |
| One new document, safe against a power cut | 4.0 ms | 4.0 ms | 1.00 | 0.99 to 1.39 |
| Change one field, safe against a crash | 49 µs | 51 µs | 1.04 | 1.02 to 1.16 |
| Change one field, safe against a power cut | 4.0 ms | 4.0 ms | 1.01 | 1.00 to 1.08 |
| One `get` | 17 µs | 27 µs | 1.48 | 1.17 to 1.60 |
| `scan`, 50 rows | 32 µs | 45 µs | 1.41 | 1.22 to 1.46 |
| Filter all documents | 45 µs | 438 µs | 9.00 | 7.76 to 10.80 |
| Filter and sort, top 10 | 109 µs | 732 µs | 6.46 | 6.04 to 7.59 |
| Count in groups | 326 µs | 3,563 µs | 11.02 | 10.46 to 11.20 |
| Sum in 500 groups | 143 µs | 1,564 µs | 11.02 | 10.06 to 12.67 |
| `find`, one word | 47 µs | 135 µs | 2.94 | 2.49 to 3.04 |
| `find`, three words | 71 µs | 356 µs | 5.10 | 4.59 to 5.45 |
| First `find` after loading | 70 ms | 0.3 ms | **0.004** | |
| Disk | 15 MB | 11 MB | **0.73** | |

The first `find` after loading builds the word index, once; SQLite builds its own while loading. Loading and the first `find` together take 114 ms, against 130. Of the time of one change, 60% is the system call that hands the data to the drive, which both make. Where the drive itself is waited for, nothing else counts. Sent back to back, without waiting for each reply, one change takes 40 µs against 48.

**A new process for every request,** over the same 20,000 documents, after 10 to 1,000 single changes, each by a process of its own:

| Million cycles | Dripstone | SQLite | Times |
|---|---:|---:|---:|
| Change one document | 5.6 to 6.3 | 8.3 to 9.3 | 1.42 to 1.48 |
| Filter and sort | 7.9 to 10.1 | 20.9 to 26.6 | 2.2 to 3.3 |
| Sum | 7.6 to 10.2 | 15.1 to 17.9 | 1.8 to 2.0 |
| `find` | 7.8 to 10.5 | 10.0 to 13.5 | 1.3 |
| `get` | 5.9 to 6.9 | 7.5 to 9.9 | 1.3 to 1.4 |

The version before was slower than SQLite in five of the 36 questions on ten times the data, and in new processes after many small writes, `find` most of all. Neither is so any more.
