# Experiment 5 — Snippy interoperability

These post-publication experiments are independent of the frozen v0.1.0
validation and do not change the published study or its archive. The tested
software was development commit `afdaaabec50c85de8e02815a0e434b4a1d3f1194`,
not the v0.3.0 release tag. The adapter's filtering code is retained unchanged
in the published NEXCISION v0.3.0 release ([software archive](https://doi.org/10.5281/zenodo.25028271)).

- [5A — Controlled interoperability](5A_controlled/README.md): two synthetic replicons and three assemblies processed using Snippy 4.6.0. Ten core SNPs; four removed, six retained. Exact native masked table and reference-inclusive FASTA bytes; independent archive audit.
- [5B — Biological validation runner](5B_biological/README.md): general-purpose runner only; no biological inputs or observed results distributed.
- [5D — Scale and repeatability](5D_scale/README.md): 24 generated-matrix runs; independent output checks and repeatability passed. The largest input was 100,000 sites × 500 samples.

From this directory, verify the retained evidence:

```bash
sha256sum -c package.sha256
(cd 5A_controlled && python audit.py)
```

No direct `core.full.aln` filtering or comparison of performance against Snippy
is claimed. The release's separate regression tests cover malformed input and
output safety. All supplied sequence fixtures here are synthetic.
