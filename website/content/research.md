The BAIFAI paper describes how a binary language can support coordinated edits, reproducible builds and verification for programs written by agents.

Read [the story behind BAIFAI](/story/) or [compare the measured results](/benchmarks/) for five languages.

## Language paper

**[BAIFAI: A Content-Addressed Flat-SSA Binary Programming Language with Counterexample Verification and Cryptographically Governed Evolution](https://certxiv.org/abs/certxiv:2612.00132v1)**

Tom Maciejewski · December 2026 · [Published in certXiv](https://certxiv.org/abs/certxiv:2612.00132v1)

[Read the paper on certXiv](https://certxiv.org/abs/certxiv:2612.00132v1) or consult the [Zenodo archive](https://doi.org/10.5281/zenodo.25430181). The article’s reproducibility check applies to the submitted computation. Check individual program properties with the [verifier](/docs/verification/).

## Reproduce the demonstration

From the [source checkout](@SOURCE@), review the [verification script](@SOURCE@/verify_baifai_paper.py) and the [paper materials](@SOURCE@/paper). Run the script from the root of the repository with Python 3.9 or later.

```sh
python3 verify_baifai_paper.py
```

## Cite the paper

```bibtex
@article{certxiv_2612_00132v1,
  author = {Tom Maciejewski},
  title = {{BAIFAI}: A Content-Addressed Flat-SSA Binary Programming Language
    with Counterexample Verification and Cryptographically Governed Evolution},
  journal = {certXiv: Journal of Certified and Reproducible Science},
  year = {2026},
  volume = {1},
  number = {12},
  pages = {certxiv:2612.00132v1},
  url = {https://certxiv.org/abs/certxiv:2612.00132v1}
}
```
