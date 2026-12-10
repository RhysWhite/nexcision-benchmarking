#!/usr/bin/env python3
"""Experiment 5B: real-data concordance, Snippy 4.6.0 vs NEXCISION.
Standard-library runner; needs Snippy and a clean NEXCISION feature checkout.
Manifest: sample<TAB>assembly<TAB>r1<TAB>r2; use either assembly or both reads.
Paths are relative to manifest directory, or absolute. No inputs are modified.
"""
import argparse
import csv
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path

DNA = set('ACGT')

def require(condition, message):
    if not condition:
        raise RuntimeError(message)

def sha(path):
    with Path(path).open('rb') as f:
        h = hashlib.sha256()
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()

def dump(path, obj):
    Path(path).write_text(json.dumps(obj, indent=2, sort_keys=True) + '\n')

def fasta(path):
    result = {}; current = None
    with Path(path).open() as f:
        for line in f:
            line = line.strip()
            if not line: continue
            if line.startswith('>'):
                current = line[1:].split()[0]
                require(current not in result, f'Duplicate FASTA identifier: {current}')
                result[current] = []
            else:
                require(current is not None, f'Invalid FASTA: {path}')
                result[current].append(line)
    require(result and all(result.values()), f'Empty FASTA record: {path}')
    return {k: ''.join(v).upper() for k, v in result.items()}

def table(path):
    with Path(path).open(newline='') as f:
        return list(csv.reader(f, delimiter='\t'))

def bed(path, ref):
    rows = []
    for i, line in enumerate(Path(path).read_text().splitlines(), 1):
        if not line.strip(): continue
        f = line.split('\t')
        require(len(f) >= 3 and f[0] in ref and f[1].isdigit() and f[2].isdigit(), f'Invalid BED {path}:{i}; use headerless tab-delimited intervals')
        a, b = map(int, f[1:3]); c = f[0]
        require(0 <= a < b <= len(ref[c]), f'Invalid BED bounds {path}:{i}')
        rows.append((c, a, b, f[3] if len(f) > 3 and f[3] else f'region_{len(rows)+1}'))
    return rows

def write_bed(path, regions):
    Path(path).write_text(''.join('\t'.join(map(str, r))+'\n' for r in regions))

def covered(row, region):
    return row[0] == region[0] and region[1] < int(row[1]) <= region[2]

def oracle(rows, regions):
    return [r for r in rows if not any(covered(r, b) for b in regions)]

def scenarios(ref, rows):
    # Predeclared seed and coordinate strategy; selection is based only on unmasked table.
    rng = random.Random(20261210)
    require(len(rows) >= 5, 'Need at least five core SNP rows; choose a more diverse same-lineage panel')
    selected = rng.sample(rows, min(8, len(rows)-1))
    single = [(r[0], int(r[1])-1, int(r[1]), f'site_{i}') for i, r in enumerate(selected,1)]
    c, p = selected[0][0], int(selected[0][1]); n = len(ref[c])
    overlap = [(c,max(0,p-2),p,'left'),(c,p-1,min(n,p+1),'right'),(c,p-1,p,'duplicate_site')]
    random_regions = []
    for c, seq in ref.items():
        length = max(1, len(seq)//100)
        for i in range(3):
            a = rng.randrange(len(seq)-length+1)
            random_regions.append((c,a,a+length,f'random_{len(random_regions)+1}'))
    edges = [(c, a, b, f'{i}_{side}') for i,(c,s) in enumerate(ref.items(),1) for a,b,side in [(0,1,'first'),(len(s)-1,len(s),'last')]]
    # A no-match interval is optional, not manufactured when every base is a SNP.
    occupied = {(r[0],int(r[1])) for r in rows}
    zero = next(((c,p-1,p,'no_snp') for c,s in ref.items() for p in range(1,len(s)+1) if (c,p) not in occupied), None)
    result = {'no_mask':[], 'single_sites':single, 'overlap':overlap, 'random_1pct':random_regions, 'contig_edges':edges, 'combined':single+overlap+random_regions+edges}
    if zero: result['no_snp'] = [zero]
    return result

def read_manifest(path):
    path = path.resolve(); data = []
    with path.open(newline='') as f:
        reader = csv.DictReader(f,delimiter='\t')
        require(reader.fieldnames == ['sample','assembly','r1','r2'], 'Manifest header must be sample<TAB>assembly<TAB>r1<TAB>r2')
        for row in reader:
            require(None not in row and all(v is not None for v in row.values()), 'Wrong number of manifest fields')
            name = row['sample']
            require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', name) and name.lower() != 'reference', f'Invalid sample ID: {name}')
            files = {k: (path.parent / row[k]).resolve(strict=True) for k in ('assembly','r1','r2') if row[k]}
            require(set(files) in ({'assembly'},{'r1','r2'}), f'{name}: provide assembly OR both reads')
            require(all(p.is_file() for p in files.values()) and len(set(files.values())) == len(files), f'{name}: invalid or repeated input files')
            data.append((name, files))
    require(len(data)>=3 and len({n.casefold() for n,_ in data}) == len(data), 'Need at least three uniquely named samples')
    require(len({tuple(v.values()) for _,v in data}) == len(data), 'Duplicate sample inputs')
    return data

def audit_case(root, header, rows, regions, native, name):
    expected = oracle(rows,regions)
    require(bool(expected), f'{name}: all rows excluded; native SNP-sites may fail, use a smaller mask')
    require(table(native+'.tab') == [header]+expected, f'{name}: native Snippy differs from independent oracle')
    d = Path('cases')/name
    require((d/'filtered.tab').read_bytes() == Path(native+'.tab').read_bytes(), f'{name}: native and NEXCISION tables differ')
    counts = [sum(covered(r,b) for r in rows) for b in regions]
    c = table(d/'counts.tsv')
    require(c[0]==['region_id','region_name','chromosome','start','end','removed_rows'], f'{name}: counts header mismatch')
    require(c[1:]==[[str(i),label,chrom,str(a+1),str(b),str(n)] for i,((chrom,a,b,label),n) in enumerate(zip(regions,counts),1)], f'{name}: count mismatch')
    expect_map = [['alignment_column','CHR','POS','REF']]+[[str(i),*r[:3]] for i,r in enumerate(expected,1)]
    expect_seq = {s: ''.join(r[i+2] for r in expected).upper() for i,s in enumerate(['Reference',*header[3:]])}
    require(fasta(d/'filtered.aln')==expect_seq, f'{name}: FASTA mismatch')
    nexus_lines = (d/'filtered.nex').read_text().splitlines()
    require(nexus_lines[:4]==['#NEXUS','Begin data;',f'    Dimensions ntax={len(expect_seq)} nchar={len(expected)};','    Format datatype=dna missing=? gap=-;'] and nexus_lines[4]=='    Matrix' and nexus_lines[-2:]==['    ;','End;'], f'{name}: NEXUS dimensions/structure mismatch')
    parsed = {}
    for line in nexus_lines[5:-2]:
        m = re.fullmatch(r"    '([A-Za-z0-9_.-]+)' ([ACGTacgt]+)",line)
        require(m and m[1] not in parsed, f'{name}: invalid NEXUS row')
        parsed[m[1]] = m[2].upper()
    require(parsed==expect_seq, f'{name}: NEXUS alleles differ')
    for fmt in ('fasta','nexus'):
        require((d/f'{fmt}-counts.tsv').read_bytes()==(d/'counts.tsv').read_bytes(), f'{name}: {fmt} counts differ')
        require(table(d/f'{fmt}-sites.tsv')==expect_map, f'{name}: {fmt} site map differs')
    for report in ('report.json','fasta-report.json','nexus-report.json'):
        obj=json.loads((d/report).read_text()); r=obj['results']
        require((r['matrix_rows_read'],r['rows_removed'],r['rows_kept'],r['regions_loaded'])==(len(rows),len(rows)-len(expected),len(expected),len(regions)), f'{name}: report counts differ')
        for group in ('inputs','outputs'):
            for item in obj[group].values():
                require(sha(item['path'])==item['sha256'], f'{name}: report digest mismatch')
    native_seq = fasta(native+'.aln')
    return dict(case=name, input_rows=len(rows), removed=len(rows)-len(expected), retained=len(expected), sum_individual_counts=sum(counts), regions=len(regions), table_byte_identical=True, fasta_oracle=True, nexus_oracle=True, native_fasta_sequence_equal=native_seq==expect_seq, native_fasta_byte_equal=Path(native+'.aln').read_bytes()==(d/'filtered.aln').read_bytes())

def variation_profile(ref, header, rows):
    aln = fasta('core.full.aln'); reference = ''.join(ref.values())
    require(aln.get('Reference')==reference and set(aln)==set(['Reference',*header[3:]]) and all(len(s)==len(reference) for s in aln.values()), 'Unexpected full alignment reference, samples or lengths')
    # Count missing/gap characters and potential SNP sites excluded by incomplete calls.
    per_sample = {s:{k:seq.count(k) for k in ('N','-','X')} for s,seq in aln.items() if s!='Reference'}
    samples = [aln[s] for s in header[3:]]
    incomplete_variable=0; full_callable_variable=0
    for i, col in enumerate(zip(*samples)):
        r=reference[i]; calls=set(col)
        if r in DNA and (calls & DNA)-{r}:
            if calls <= DNA: full_callable_variable+=1
            else: incomplete_variable+=1
    indels={}
    for s in header[3:]:
        n=0
        with (Path('samples')/s/'snps.vcf').open() as f:
            for line in f:
                if line.startswith('#'): continue
                fields=line.split('\t'); n+=sum(len(a)!=len(fields[3]) for a in fields[4].split(','))
        indels[s]=n
    return dict(reference_bases=len(reference),replicons=len(ref),core_table_rows=len(rows),full_alignment_callable_variable=full_callable_variable,full_alignment_incomplete_variable=incomplete_variable,missing_gap_characters=per_sample,indel_alleles_in_sample_vcf=indels)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo',type=Path,required=True); p.add_argument('--reference',type=Path,required=True)
    p.add_argument('--samples',type=Path,required=True); p.add_argument('--out',type=Path,required=True)
    p.add_argument('--cpus',type=int,default=4); p.add_argument('--bed',action='append',default=[],metavar='LABEL=PATH')
    a=p.parse_args(); require(a.cpus>0,'--cpus must be positive')
    repo=a.repo.resolve(strict=True); reference=a.reference.resolve(strict=True); manifest=a.samples.resolve(strict=True)
    require((repo/'src/nexcision/snippy.py').is_file(),'Snippy feature checkout required')
    require(not subprocess.check_output(['git','-C',str(repo),'status','--porcelain']).strip(),'NEXCISION checkout must be clean')
    commit=subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True).strip()
    versions={t:subprocess.check_output([t,'--version'],stderr=subprocess.STDOUT,text=True).strip() for t in ('snippy','snippy-core')}
    require(all(re.search(r'\b4\.6\.0\b',v) for v in versions.values()),f'Expected Snippy 4.6.0: {versions}')
    require(reference.is_file() and reference.suffix.lower()!='.gz','Reference must be uncompressed FASTA')
    ref=fasta(reference); samples=read_manifest(manifest)
    user_beds={}
    for item in a.bed:
        name,sep,path=item.partition('='); require(sep and re.fullmatch(r'[A-Za-z0-9_-]+',name) and name not in user_beds,'Use unique --bed LABEL=PATH')
        user_beds[name]=Path(path).resolve(strict=True)
    root=a.out.resolve(); root.mkdir() # never reuse outputs
    os.chdir(root); Path('logs').mkdir(); Path('inputs').mkdir(); Path('samples').mkdir(); Path('cases').mkdir()
    shutil.copyfile(manifest,'inputs/samples.tsv'); shutil.copyfile(reference,'inputs/reference.fa')
    env=dict(os.environ,PYTHONPATH=str(repo/'src'),LC_ALL='C')
    def run(args,label):
        args=list(map(str,args)); print('Running:',label,flush=True)
        with Path('commands.jsonl').open('a') as f: f.write(json.dumps({'label':label,'argv':args})+'\n')
        with (Path('logs')/(label+'.log')).open('w') as log: subprocess.run(args,check=True,stdout=log,stderr=subprocess.STDOUT,env=env)
    metadata={'nexcision_commit':commit,'versions':versions,'python':sys.version,'cpus':a.cpus,'reference_sha256':sha(reference),'manifest_sha256':sha(manifest),'samples':[],'extra_beds':{n:sha(p) for n,p in user_beds.items()},'seed':20261210}
    dirs=[]
    for name,files in samples:
        links={}; sample_metadata={'sample':name,'files':{}}
        for kind,src in files.items():
            suffix=('.fa' if kind=='assembly' else '.fq')+('.gz' if src.suffix.lower()=='.gz' else '')
            link=Path('inputs')/(name+'_'+kind+suffix); link.symlink_to(src); links[kind]=link
            sample_metadata['files'][kind]={'path':str(src),'sha256':sha(src)}
        metadata['samples'].append(sample_metadata)
        dest=Path('samples')/name; dirs.append(dest)
        args=['snippy','--cpus',a.cpus,'--ref','inputs/reference.fa','--outdir',dest]
        args+=['--ctgs',links['assembly']] if 'assembly' in links else ['--R1',links['r1'],'--R2',links['r2']]
        run(args,'snippy_'+name)
    dump('metadata.json',metadata)
    run(['snippy-core','--ref','inputs/reference.fa','--prefix','core',*dirs],'core')
    require(fasta('core.ref.fa')==ref and list(fasta('core.ref.fa'))==list(ref),'Snippy reference identifiers, order or sequences changed')
    header,*rows=table('core.tab'); require(header==['CHR','POS','REF',*sorted(n for n,_ in samples)],'Unexpected core.tab header')
    seen=set()
    for r in rows:
        require(len(r)==len(header) and r[0] in ref and r[1].isdigit() and 1<=int(r[1])<=len(ref[r[0]]) and r[2]==ref[r[0]][int(r[1])-1] and all(x in DNA for x in r[2:]),'Invalid native core row: '+repr(r))
        key=(r[0],int(r[1])); require(key not in seen,'Duplicate native coordinate'); seen.add(key)
    profile=variation_profile(ref,header,rows); dump('variation-profile.json',profile)
    cases=scenarios(ref,rows)
    for name,path in user_beds.items():
        require(name not in cases,'Custom BED label collides with built-in case'); cases[name]=bed(path,ref)
    results=[]; skipped=[]
    for name,regions in cases.items():
        d=Path('cases')/name; d.mkdir(); write_bed(d/'regions.bed',regions)
        if not oracle(rows,regions):
            skipped.append({'case':name,'reason':'mask removes all SNPs; native SNP-sites may fail'}); print('SKIP:',name,flush=True); continue
        native='core'
        if regions:
            native=str(d/'native'); run(['snippy-core','--ref','inputs/reference.fa','--prefix',native,'--mask',d/'regions.bed',*dirs],name+'_native')
        for fmt,ext in [('snippy-tab','tab'),('fasta','aln'),('nexus','nex')]:
            tag='' if fmt=='snippy-tab' else fmt+'-'
            args=[sys.executable,'-m','nexcision','core.tab',d/'regions.bed','--input-format','snippy-tab','--reference','core.ref.fa','--regions-format','bed','--output-format',fmt,'--output',d/('filtered.'+ext),'--counts',d/(tag+'counts.tsv'),'--report',d/(tag+'report.json')]
            if tag: args+=['--include-reference','--site-map',d/(tag+'sites.tsv')]
            run(args,name+'_'+fmt)
        results.append(audit_case(root,header,rows,regions,native,name)); print('PASS:',name,flush=True)
    require(any(r['removed']>0 and r['retained']>0 for r in results),'No informative exclusion case passed')
    summary={'status':'PASS' if not skipped else 'PASS_WITH_SKIPS','cases':results,'skipped':skipped,'variation_profile':profile,'nexcision_commit':commit,'versions':versions}
    dump('audit-summary.json',summary)
    paths=[Path(x) for x in ('metadata.json','variation-profile.json','audit-summary.json','commands.jsonl','core.tab','core.ref.fa','core.aln','core.full.aln','inputs/reference.fa','inputs/samples.tsv')]
    paths+=sorted(p for p in Path('cases').rglob('*') if p.is_file())
    Path('validation.sha256').write_text(''.join(f'{sha(p)}  {p}\n' for p in paths))
    print(json.dumps(summary,indent=2)); print('BIOLOGICAL INTEROPERABILITY:',summary['status'],flush=True)

if __name__=='__main__':
    try: main()
    except (RuntimeError, OSError, subprocess.CalledProcessError, ValueError) as e:
        print('FAIL:',e,file=sys.stderr); sys.exit(1)
