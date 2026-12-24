# BAIFAI engineering rules

- Follow the [charter](docs/CHARTER.md) when goals conflict. A false proof comes before every other task.
- Compile and rebuild BAIFAI with BAIFAI. Use the guest compiler for deliverables, Pi images, tests and benchmark submissions. Keep the native host for bootstrap, compact lowering, independent cross-checks, proof and execution. Fail if the guest build fails. Never substitute host output.
- Every coding iteration, including a successful one, must recommend a concrete BAIFAI language improvement. Record the observation, proposal and acceptance test in the evolution feedback ledger. Check implementation status against build evidence. Keep unsigned proposals separate from signed population changes.
- Measure token use across attempts and retain failures. Distinguish visible text from provider totals, emulation from physical hardware and partial implementations from complete ones.
- The OS, web server and database evolve too, each from its own measured needs in `evolution/products/ledger.json`. Before changing one, run `make products` and work on the need it names. Judge the result with `evolution/products/run.py PRODUCT --judge NEED` and keep rejected attempts. Repair a broken product before improving it. When no need is open, leave the product alone.
