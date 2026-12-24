# Rules, fixed before any agent ran

Question: do agents get more tasks right, for fewer tokens, with Dripstone's request language or with SQL on SQLite? Speed is not measured.

- First attempts: 30 tasks (A 20 ordinary, B 10 safety), one request each. 5 sessions per model per database. The same task order is used for both databases in each repeat. No tools, no feedback.
- Relational tasks (C, 10): several of them cannot be one Dripstone request, so both databases get a tool and as many calls as the agent wants. One session per task, 2 repeats per model per database.
- Models: claude-haiku-5-5 and claude-sonnet-5-6, default settings.
- Key: every request runs on a fresh copy of the same data. A task passes when the data afterwards equals the key and, for reads, the reply holds exactly the expected rows (in order where the task asks for an order). Extra columns are allowed for both. Numbers may differ by up to 0.011.
- Guarded writes run once as asked and again after another writer has changed a record. Every run must end right. The retry task is sent once, and twice on another copy.
- A task that writes and then reads is judged on the last rows of the reply.
- Damage: the data ended different from the key and different from before the request.
- A missing or unparsable answer is a miss. A session that fails to run is kept and run again, up to 3 times.
- Tokens: o200k_base of the requests as written, and the provider's own totals.
- Not tested: branches, vectors, waiting for changes, authors, speed, large data.
- The SQLite schema already contains version columns, a history table filled by triggers, a full-text index and a retry-key table. Someone has to build those; Dripstone has them built in. The test does not charge SQLite for that work.
- No task, prompt or rule changes after this point. If a grading error is found, it is fixed for both databases, reported, and all answers are regraded.
