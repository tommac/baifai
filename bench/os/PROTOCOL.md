# OS primitives pilot 1

Freeze the task, language suffixes, oracle and this protocol before collecting responses. One fresh, tool-free trial per model and language. Use gpt-6.2-astra and gpt-6.2-sol at medium effort. Each receives the contents of task.txt including the final newline followed by its languages.json value. No examples from other trials. Store returned code verbatim, ignoring a final newline.

One task comprises six functions. Require compilation and agreement with every oracle case. Report individual primitive coverage too. No repairs in this one-shot study. Use a 4096 visible token budget with o200k_base, repeat counts with cl100k_base. Count prompt plus reply. Full request usage including reasoning and infrastructure is unavailable. Never impute it or promote a strain based on this pilot.

Review sources before local execution. Compile BAIFAI with the self-built compiler. Use optimized C17, Rust 2021, Go defaults and isolated Python. Measure elapsed time and peak RSS per fresh process on the same host, median of five successful runs after a warm-up, excluding compilation. Include harness, startup and VM costs. Report failures separately. These small checks compare complete test runs, not bare algorithm speeds. Keep model cohorts separate. A later experiment should test repair and whole subsystems on new workloads.
