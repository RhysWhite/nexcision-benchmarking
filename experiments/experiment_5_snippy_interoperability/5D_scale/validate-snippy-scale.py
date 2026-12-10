#!/usr/bin/env python3
"""Experiment 5D: deterministic synthetic core.tab scale and repeatability checks.
Linux with Python os.wait4 required; standard library only. No biological inputs.
Every run is independently checked before its temporary output files are removed.
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import time


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()


def read_tsv(path):
    with path.open(newline='') as f:
        return list(csv.reader(f, delimiter='\t'))


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True)+'\n')


def make_inputs(d, n, k):
    # Two contigs deliberately reuse numerical positions. Each site is variable.
    names = [f'sample{i:04d}' for i in range(1,k+1)]
    m = n//2
    check(n % 2 == 0 and m >= 20 and k >= 2, 'Invalid test dimensions')
    contigs = ('chr','plasmid')
    with (d/'core.ref.fa').open('w') as f:
        for c in contigs:
            f.write(f'>{c}\n')
            for i in range(0,m+100,80):
                f.write('A'*min(80,m+100-i)+'\n')
    patterns = [tuple('ACGT'[(i+j)%4] for j in range(k)) for i in range(4)]
    with (d/'core.tab').open('w',newline='') as f:
        f.write('\t'.join(['CHR','POS','REF',*names])+'\n')
        for idx,c in enumerate(contigs):
            for pos in range(1,m+1):
                f.write(f'{c}\t{pos}\tA\t'+'\t'.join(patterns[(pos+idx)%4])+'\n')
    # BED: overlap, distinct masks on different replicons, first/last, zero-hit.
    regions = [('chr',0,m//5,'chr_left'),('chr',m//10,m//3,'chr_overlap'),
               ('chr',m-1,m,'chr_last'),('plasmid',m//2,3*m//4,'plasmid_middle'),
               ('plasmid',0,1,'plasmid_first'),('plasmid',m,m+100,'no_sites')]
    (d/'regions.bed').write_text(''.join('\t'.join(map(str,r))+'\n' for r in regions))
    return names,regions


def oracle(d, names, regions):
    # Independent brute force predicate, not the NEXCISION interval engine.
    counts=[0]*len(regions); read=removed=kept=0
    seqs=[bytearray() for _ in range(len(names)+1)]
    with (d/'core.tab').open('rb') as f, (d/'expected.tab').open('wb') as out, (d/'expected-sites.tsv').open('w') as sm:
        out.write(f.readline()); sm.write('alignment_column\tCHR\tPOS\tREF\n')
        for line in f:
            fields=line.rstrip(b'\n').split(b'\t'); c=fields[0].decode(); p=int(fields[1]); read+=1
            hits=[i for i,(chrom,a,b,_) in enumerate(regions) if c==chrom and a<p<=b]
            for i in hits: counts[i]+=1
            if hits: removed+=1; continue
            kept+=1; out.write(line); sm.write(f'{kept}\t{c}\t{p}\tA\n')
            for s,v in zip(seqs,fields[2:]): s.extend(v)
    expected_counts=[['region_id','region_name','chromosome','start','end','removed_rows']]+[[str(i),name,c,str(a+1),str(b),str(count)] for i,((c,a,b,name),count) in enumerate(zip(regions,counts),1)]
    with (d/'expected.aln').open('wb') as f:
        for name,s in zip(['Reference',*names],seqs):
            f.write(b'>'+name.encode()+b'\n')
            for i in range(0,len(s),80): f.write(s[i:i+80]+b'\n')
    return (read,removed,kept),expected_counts


def measure(cmd, cwd, env, log):
    # Linux wait4 reports per-child peak RSS in KiB, not the cumulative
    # high-water mark of all previous children. Timing includes launch/wait.
    start = time.perf_counter()
    with subprocess.Popen(cmd, cwd=cwd, env=env, stdout=log,
                          stderr=subprocess.STDOUT) as proc:
        _, status, usage = os.wait4(proc.pid, 0)
        proc.returncode = os.waitstatus_to_exitcode(status)
        elapsed = time.perf_counter() - start
        if proc.returncode:
            raise subprocess.CalledProcessError(proc.returncode, cmd)
    return elapsed, usage.ru_maxrss


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo',type=Path,required=True); p.add_argument('--out',type=Path,required=True)
    p.add_argument('--quick',action='store_true',help='Small smoke test only')
    p.add_argument('--repeats',type=int,default=3)
    a=p.parse_args(); check(a.repeats>0,'Repeats must be positive')
    repo=a.repo.resolve(strict=True); root=a.out.resolve(); check(not root.exists(),'Output directory already exists')
    check((repo/'src/nexcision/snippy.py').is_file(),'Missing Snippy adapter')
    check(root != repo and repo not in root.parents,'Output must be outside repository')
    check(sys.platform.startswith('linux') and hasattr(os,'wait4'),
          'Linux with os.wait4 is required for per-process peak RSS in KiB')
    commit=subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True).strip()
    dirty=subprocess.check_output(['git','-C',str(repo),'status','--porcelain'],text=True).strip()
    check(not dirty,'Repository must be clean')
    root.mkdir(parents=True); env=os.environ.copy(); env['PYTHONPATH']=str(repo/'src')
    configs=[(100,5)] if a.quick else [(1000,10),(10000,100),(100000,100),(100000,500)]
    metadata={'commit':commit,'python':sys.version,'platform':sys.platform,'uname':list(os.uname()),'quick':a.quick,'repeats':a.repeats,'configs':configs,'timing_method':'time.perf_counter','peak_rss_method':'os.wait4 ru_maxrss (Linux KiB)'}
    write_json(root/'metadata.json',metadata); results=[]
    for n,k in configs:
        d=root/f'{n}x{k}'; d.mkdir(); names,regions=make_inputs(d,n,k)
        truth,counts=oracle(d,names,regions); check(truth[0]==n,'Generator row count mismatch')
        input_hashes={x:sha(d/x) for x in ('core.tab','core.ref.fa','regions.bed')}
        expected={x:sha(d/x) for x in ('expected.tab','expected.aln','expected-sites.tsv')}
        for fmt,suffix in [('snippy-tab','tab'),('fasta','aln')]:
            repeats=[]; previous=None
            for i in range(1,a.repeats+1):
                print(f'{n} sites x {k} samples | {fmt} | repeat {i}',flush=True)
                cmd=[sys.executable,'-m','nexcision','core.tab','regions.bed','--input-format','snippy-tab','--reference','core.ref.fa','--regions-format','bed','--output-format',fmt,'--output',f'filtered.{suffix}','--counts','counts.tsv','--report','report.json','--site-map','sites.tsv']
                if fmt=='fasta': cmd.append('--include-reference')
                with (d/f'{fmt}-{i}.log').open('w') as log:
                    elapsed,rss=measure(cmd,d,env,log)
                actual=sha(d/f'filtered.{suffix}'); check(actual==expected[f'expected.{suffix}'],'Output does not match oracle')
                check(sha(d/'sites.tsv')==expected['expected-sites.tsv'],'Site map mismatch')
                check(read_tsv(d/'counts.tsv')==counts,'Region count mismatch')
                report=json.loads((d/'report.json').read_text()); r=report['results']
                check((r['matrix_rows_read'],r['rows_removed'],r['rows_kept'])==truth,'Union counts mismatch')
                for group in ('inputs','outputs'):
                    for item in report[group].values(): check(sha(d/item['path'])==item['sha256'],'Report hash mismatch')
                hashes={x:sha(d/x) for x in (f'filtered.{suffix}','counts.tsv','sites.tsv','report.json')}
                check(previous is None or previous==hashes,'Repeated runs produced different outputs'); previous=hashes
                repeats.append({'repeat':i,'elapsed_seconds':float(elapsed),'peak_rss_kib':int(rss),'hashes':hashes})
                shutil.copyfile(d/'report.json',d/f'{fmt}-{i}-report.json')
                for x in (f'filtered.{suffix}','counts.tsv','sites.tsv','report.json'): (d/x).unlink()
            results.append({'rows':n,'samples':k,'format':fmt,'input_bytes':(d/'core.tab').stat().st_size,'removed':truth[1],'retained':truth[2],'median_seconds':statistics.median(x['elapsed_seconds'] for x in repeats),'median_peak_rss_mib':statistics.median(x['peak_rss_kib'] for x in repeats)/1024,'max_peak_rss_mib':max(x['peak_rss_kib'] for x in repeats)/1024,'input_hashes':input_hashes,'oracle_hashes':expected,'repeats':repeats,'status':'PASS'})
            write_json(root/'scale-summary.json',{'status':'IN_PROGRESS','results':results})
        # Large synthetic files can be regenerated exactly; retain hashes and logs.
        for x in (*input_hashes,*expected): (d/x).unlink()
    write_json(root/'scale-summary.json',{'status':'PASS','metadata':metadata,'results':results})
    print('SCALE AND REPEATABILITY: PASS',flush=True)

if __name__=='__main__':
    try: main()
    except (RuntimeError,OSError,ValueError,subprocess.CalledProcessError) as e:
        print(f'FAIL: {e}',file=sys.stderr); sys.exit(1)
