#!/usr/bin/env bash
# Controlled Snippy 4.6.0 / NEXCISION interoperability experiment.
# Usage: bash validate-snippy-controlled.sh /path/to/nexcision /path/to/new-run-directory
set -euo pipefail
if [[ $# != 2 ]]; then echo "Usage: $0 NEXCISION_REPO NEW_RUN_DIRECTORY" >&2; exit 2; fi
repo=$(cd "$1" && pwd)
[[ -f "$repo/src/nexcision/snippy.py" ]] || { echo 'Snippy feature branch required' >&2; exit 2; }
for tool in snippy snippy-core python git; do command -v "$tool" >/dev/null; done
mkdir "$2" # deliberately refuses an existing directory
cd "$2"
export PYTHONPATH="$repo/src"
{
  git -C "$repo" rev-parse HEAD
  git -C "$repo" status --short
  snippy --version
  snippy-core --version
  python --version
} > versions.txt 2>&1
python - <<'PY'
import random, json
from pathlib import Path
rng = random.Random(20261210)
ref = {c: ''.join(rng.choices('ACGT', k=n)) for c,n in [('chr',40000),('plasmid',16000)]}
names = ['sample1','sample2','sample3']
samples = {s:{c:list(seq) for c,seq in ref.items()} for s in names}
for i,(c,p) in enumerate((c,p) for c in ref for p in (2000,4000,6000,8000,10000)):
    alt = 'ACGT'[('ACGT'.index(ref[c][p-1])+1)%4]
    for j,s in enumerate(names):
        if j == i%3 or (i%4==0 and j==(i+1)%3):
            samples[s][c][p-1] = alt

def fasta(path, seqs):
    with open(path,'w') as out:
        for c,seq in seqs.items():
            out.write(f'>{c}\n')
            seq=''.join(seq)
            for i in range(0,len(seq),80): out.write(seq[i:i+80]+'\n')
fasta('reference.fa',ref)
for s in names: fasta(s+'.fa',samples[s])
rows=[]
for c,seq in ref.items():
    for i,r in enumerate(seq):
        alleles=[samples[s][c][i] for s in names]
        if any(a!=r for a in alleles): rows.append([c,i+1,r,*alleles])
Path('truth.json').write_text(json.dumps({'samples':names,'rows':rows},indent=2)+'\n')
Path('regions.bed').write_text('chr\t3999\t6000\tfirst\nchr\t5999\t8000\toverlap\nplasmid\t3999\t4000\tsingle_site\nplasmid\t11000\t11500\tno_variants\n')
print('Generated two replicons, three assemblies and 10 known variable sites.')
PY
for sample in sample1 sample2 sample3; do
  echo "Running Snippy: $sample"
  snippy --cpus 2 --ref reference.fa --ctgs "$sample.fa" --outdir "$sample" > "$sample.log" 2>&1
done
snippy-core --ref reference.fa --prefix core sample1 sample2 sample3 > core.log 2>&1
snippy-core --ref reference.fa --prefix masked --mask regions.bed sample1 sample2 sample3 > masked.log 2>&1
python -m nexcision core.tab regions.bed --input-format snippy-tab --reference core.ref.fa --regions-format bed --output filtered.tab --counts counts.tsv --report report.json
python -m nexcision core.tab regions.bed --input-format snippy-tab --reference core.ref.fa --regions-format bed --output-format fasta --include-reference --output filtered.aln --site-map sites.tsv --counts fasta-counts.tsv --report fasta-report.json
python - <<'PY'
import csv, hashlib, json
from pathlib import Path
truth=json.loads(Path('truth.json').read_text())
header=['CHR','POS','REF',*truth['samples']]
def check(ok, msg):
    if not ok: raise SystemExit('FAIL: '+msg)
    print('PASS: '+msg)
def table(path):
    with open(path,newline='') as f: return list(csv.reader(f,delimiter='\t'))
def strings(rows): return [list(map(str,r)) for r in rows]
rows=truth['rows']
regions=[(r[0],int(r[1]),int(r[2])) for r in table('regions.bed')]
kept=[r for r in rows if not any(r[0]==c and a<r[1]<=b for c,a,b in regions)]
check(table('core.tab')==[header]+strings(rows),'unmasked Snippy table equals introduced mutation truth (10 sites)')
check(table('masked.tab')==[header]+strings(kept),'native masked Snippy table equals independent truth (6 sites)')
check(Path('filtered.tab').read_bytes()==Path('masked.tab').read_bytes(),'NEXCISION and native Snippy tables byte-identical')
counts=[sum(r[0]==c and a<r[1]<=b for r in rows) for c,a,b in regions]
check([int(r[-1]) for r in table('counts.tsv')[1:]]==counts==[2,2,1,0],'per-region counts 2,2,1,0; overlap counted independently')
check(Path('counts.tsv').read_bytes()==Path('fasta-counts.tsv').read_bytes(),'table and FASTA region counts identical')
check(table('sites.tsv')==[['alignment_column','CHR','POS','REF']]+strings([[i,*r[:3]] for i,r in enumerate(kept,1)]),'site map equals retained reference positions')
def fasta(path):
    result={}; key=None
    for line in Path(path).read_text().splitlines():
        if line.startswith('>'):
            key=line[1:].split()[0]
            if key in result: raise ValueError('Duplicate FASTA name')
            result[key]=''
        else: result[key]+=line.upper()
    return result
expected={s:''.join(r[i+2] for r in kept).upper() for i,s in enumerate(['Reference',*truth['samples']])}
check(fasta('filtered.aln')==expected,'FASTA export equals independent retained allele truth')
for path in ('report.json','fasta-report.json'):
    p=json.loads(Path(path).read_text())
    check(all(p['results'][k]==v for k,v in {'matrix_rows_read':10,'rows_removed':4,'rows_kept':6}.items()),path+' union counts (10/4/6)')
    check(all(hashlib.sha256(Path(v['path']).read_bytes()).hexdigest()==v['sha256'] for group in ('inputs','outputs') for v in p[group].values()),path+' all SHA-256 digests verified')
print('CONTROLLED INTEROPERABILITY: PASS')
PY
