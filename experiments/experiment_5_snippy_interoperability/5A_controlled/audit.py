#!/usr/bin/env python3
"""Independent audit of archived Experiment 5A outputs; standard library only."""
import csv
import hashlib
import json
import sys
from pathlib import Path

root = Path(sys.argv[1]) if len(sys.argv) == 2 else Path(__file__).parent / 'observed'
checks = []
def check(condition, description):
    if not condition:
        raise SystemExit('FAIL: ' + description)
    checks.append(description)
    print('PASS: ' + description)
def read(name):
    return (root / name).read_bytes()
def digest(name):
    return hashlib.sha256(read(name)).hexdigest()
def tsv(name):
    with (root / name).open(newline='') as f:
        return list(csv.reader(f, delimiter='\t'))
def fasta(name):
    seqs = {}
    key = None
    for line in read(name).decode().splitlines():
        if line.startswith('>'):
            key = line[1:].split()[0]
            if key in seqs:
                raise ValueError('duplicate FASTA ID: ' + key)
            seqs[key] = []
        elif key is None:
            raise ValueError('sequence before header')
        else:
            seqs[key].append(line.upper())
    return {k: ''.join(v) for k, v in seqs.items()}

def main():
    manifest = [line.split(maxsplit=1) for line in read('validation.sha256').decode().splitlines()]
    check(len(manifest) == 11 and len({name for _, name in manifest}) == 11 and all(digest(name) == sha for sha,name in manifest), '11 original artifact hashes')
    ref = fasta('reference.fa')
    check({c:len(s) for c,s in ref.items()} == {'chr':40000,'plasmid':16000}, 'reference replicon lengths 40000 and 16000')
    check(ref == fasta('core.ref.fa') == fasta('masked.ref.fa'), 'all reference sequences identical')
    names = ['sample1','sample2','sample3']
    samples = [fasta(s+'.fa') for s in names]
    check(all({c:len(s) for c,s in x.items()} == {c:len(s) for c,s in ref.items()} for x in samples), 'sample reference axes identical')
    rows = []
    for c, seq in ref.items():
        for i, base in enumerate(seq):
            alleles = [s[c][i] for s in samples]
            if any(a != base for a in alleles):
                rows.append([c,str(i+1),base,*alleles])
    truth = json.loads(read('truth.json'))
    check(truth['samples'] == names and [list(map(str,r)) for r in truth['rows']] == rows and len(rows)==10, 'mutation truth independently reconstructed from assemblies (10 sites)')
    header = ['CHR','POS','REF',*names]
    check(tsv('core.tab') == [header]+rows, 'unmasked Snippy SNP table matches assembly truth')
    intervals = [(c,int(a),int(b),n) for c,a,b,n in tsv('regions.bed')]
    def hit(row, interval):
        c,a,b,_ = interval
        return row[0]==c and a < int(row[1]) <= b
    kept = [r for r in rows if not any(hit(r, x) for x in intervals)]
    check(len(kept)==6 and tsv('masked.tab')==[header]+kept, 'native masked table matches independent truth (6 sites)')
    check(read('masked.tab')==read('filtered.tab'), 'native and NEXCISION tables byte-identical')
    expected_counts=[['region_id','region_name','chromosome','start','end','removed_rows']]
    for i,interval in enumerate(intervals,1):
        c,a,b,n=interval
        expected_counts.append(list(map(str,[i,n,c,a+1,b,sum(hit(r,interval) for r in rows)])))
    check(tsv('counts.tsv')==expected_counts and [int(r[-1]) for r in expected_counts[1:]]==[2,2,1,0], 'per-region counts and coordinate conversion independently verified')
    check(read('counts.tsv')==read('fasta-counts.tsv'), 'table and FASTA counts byte-identical')
    expected_map=[['alignment_column','CHR','POS','REF']]+[[str(i),*r[:3]] for i,r in enumerate(kept,1)]
    check(tsv('sites.tsv')==expected_map, 'alignment-column map exact')
    expected_fasta={s:''.join(r[i+2] for r in kept) for i,s in enumerate(['Reference',*names])}
    check(fasta('filtered.aln')==expected_fasta, 'FASTA allele truth exact')
    check(read('filtered.aln')==read('masked.aln'), 'native and NEXCISION FASTA byte-identical (this fixture)')
    union={(c,p) for c,a,b,_ in intervals for p in range(a+1,b+1)}
    check(len(union)==4502 and sum(b-a for _,a,b,_ in intervals)==4503, 'mask union 4502 bp; summed interval lengths 4503 bp')
    stats=list(csv.DictReader(read('masked.txt').decode().splitlines(),delimiter='\t'))
    check({r['ID'] for r in stats}==set(names+['Reference']) and all(int(r['MASKED'])==len(union) for r in stats), 'native masked alignment statistics match mask union')
    for name in ['report.json','fasta-report.json']:
        report=json.loads(read(name))
        check(report['results']=={'contigs':2,'matrix_rows_read':10,'regions_loaded':4,'rows_kept':6,'rows_removed':4,'samples':3}, name+' result counts exact')
        check(all(digest(v['path'])==v['sha256'] for g in ('inputs','outputs') for v in report[g].values()),name+' all input/output digests verified')
    check(read('versions.txt').decode().splitlines()==['afdaaabec50c85de8e02815a0e434b4a1d3f1194','snippy 4.6.0','snippy-core 4.6.0','Python 3.10.14'], 'development commit and tool versions recorded')
    print(f'INDEPENDENT AUDIT: PASS ({len(checks)} checks)')

if __name__=='__main__':
    main()
