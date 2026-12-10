# Experiment 5A — controlled Snippy interoperability

Status: completed controlled experiment; development commit only. This is separate from the published NEXCISION v0.1.0 validation and does not amend its results.

## Methods

The original `validate-snippy-controlled.sh` generates a deterministic 56,000 bp reference (40,000 bp chromosome and 16,000 bp plasmid) and three synthetic assemblies with ten variable sites, using Python's random generator (seed 20261210). Snippy v4.6.0 runs in assembly mode (`--ctgs`); snippy-core v4.6.0 generates unmasked and BED-masked outputs from the same sample directories. The development NEXCISION adapter filters the unmasked `core.tab` with the same BED file and produces a SNP table and reference-inclusive FASTA with a site map. The tested commit is `afdaaabec50c85de8e02815a0e434b4a1d3f1194` (Python 3.10.14; version string 0.2.0 was unchanged on the development branch). See `observed/versions.txt` and the original script for exact commands.

## Observed results

Ten input sites; four uniquely excluded; six retained. Individual region removal counts: 2, 2, 1, 0. The four intervals cover 4,503 bp summed or 4,502 bp in union. Both filtered SNP table and reference-inclusive FASTA are byte-identical to their native masked Snippy counterparts for this fixture. All 11 original manifest hashes and both reports' input/output hashes were verified. Independent reconstruction of mutation truth from the actual reference and assemblies confirmed the expected sites and states. The independent audit passed 20 grouped assertions; see `audit-results.txt`.

## Audit without Snippy

From this directory run:

```bash
python audit.py
(cd observed && sha256sum -c validation.sha256)
sha256sum -c observed-files.sha256
```

The audit uses the standard library only and does not import NEXCISION. The included observed fixtures are copied unmodified from the original run. The compact fixture set omits intermediate BAM, VCF, full alignments, indexes and logs. The checksum of the original complete archive is recorded in `original-archive.sha256`; the archive itself is retained separately and is not included here. Review the complete archive for local paths before public deposition.

## Rerun the original experiment

Use a separate clean checkout of the exact NEXCISION development commit above and an environment with Snippy and snippy-core 4.6.0, their dependencies, and Python 3.10.14. The original script requires an absent output directory and writes generated files outside the software repository. For example:

```bash
bash validate-snippy-controlled.sh /path/to/nexcision /path/to/new-run-directory
```

The original run script does not create `validation.sha256`; that file was recorded after the run. To audit a rerun, first create that manifest using the same 11 filenames as `observed/validation.sha256`, and then run `python audit.py /path/to/new-run-directory`. The audit checks exact recorded versions as well as results, so a different environment or commit should be recorded as a separate experiment rather than altering this fixture.

## Scope and limitations

One controlled synthetic assembly dataset processed through genuine Snippy, not biological isolate validation. No claim of general equivalence of `core.tab`-derived alignments and `core.aln`, no full-alignment filtering validation, and no production-scale performance measurement. All sample full alignments had 400 low-coverage bases according to `core.txt`, but the controlled SNP sites were fully callable; this is not a targeted missing-data or indel experiment. Cross-platform testing and biological validation remain separate. The original archive was checked, not independently rerun through Snippy in the audit environment.
