"""Append-only option trials. All original probes and failures remain in their own batch."""
from pathlib import Path
from datetime import datetime,timezone
from statistics import median
import argparse,os,sys,tempfile
import run as R
import read

HERE=Path(__file__).resolve().parent
check=R.check


def build(commands,cases,wd):
    c,s=R.fixture_set(cases,wd)
    original=R.inventory(cases,commands,c,s)
    profiles=commands['profiles']
    aliases={}
    for k in ('default','full','value'):
        argv=profiles['tq'][k]
        aliases['tq-auto',k]=('tq',['-c',argv[-1]])
        aliases['tq-line-token',k]=('tq',['--max-token-bytes','134217728','--max-line-bytes','134217728',*argv])
    aliases['sjq-no-od','value']=('sjq',['--no-od',*profiles['sjq']['value']])
    aliases['jello-empty','default']=('jello',[v.replace("x['messages'][0]","(x['messages'] or [{}])[0]") for v in profiles['jello']['default']])
    aliases['mlr-empty','default']=('mlr',[v.replace('haskey($messages[1],"usage")','length($messages) > 0 && haskey($messages[1],"usage")') for v in profiles['mlr']['default']])
    aliases['jql-range','full']=('jql',['-s','-i','{0:}'])
    aliases['dsq-typed','value']=('dsq',['{input}',"select json_extract(messages,'$[0].content') as t from {} order by rowid"])
    # Do not accept a one-key selector as whole-record output.
    raw=b'{"first":null,"middle":7,"messages":[{"usage":{"total_tokens":314},"content":"x"}]}\n'
    sentinel=dict(source=cases.source(wd,'all-keys',[raw]),expected=cases.fingerprint([raw]),status='ok',wrapped=None)
    result={}
    for (name,k),(tool,argv) in aliases.items():
        for probe in R.selected(k)+(['all-keys'] if k=='full' else [])+[k+str(w) for w in R.WIDTHS]:
            orig=sentinel if probe=='all-keys' else original[f'{tool}/{k}/{probe}']
            item=result[f'{name}/{k}/{probe}']=dict(orig,profile=name,kind=k,name=probe,program=tool,argv=argv)
            if name=='dsq-typed':item['wrapped']=original[f'logq/{k}/{probe}']['wrapped']
    return result,{'/'.join(k):v for k,v in sorted(aliases.items())}


def eligibility(jobs,observed):
    choices=R.qualified(jobs,observed)
    for key,fail in choices.items():
        item=jobs[key]
        if item['kind']=='full':
            sentinel=item['profile']+'/full/all-keys'
            status=R.verdict(jobs[sentinel],observed[sentinel])
            if status!='pass':fail.append(['all-keys',status])
    return choices


def validate(batch,meta,plan):
    wanted=meta.keys()|{'stamp','samples','records_sha256','cpu','host'}
    check(batch.keys()==wanted and R.encode({k:batch[k] for k in meta})==R.encode(meta),'unrecognized option manifest')
    check(batch['records_sha256']==R.sha256(R.encode(batch['samples'])).hexdigest(),'option digest')
    check(type(batch['cpu']) is int and batch['cpu']>=0 and batch['host'],'CPU')
    check(datetime.fromisoformat(batch['stamp']).utcoffset().total_seconds()==0,'UTC')
    for (key,idx,row),(k,i) in zip(batch['samples'],plan,strict=True):
        check(type(idx)==int and idx==i and k==key,'option schedule')
        read.reading(row,i>=0)


def run(args):
    root=args.repo.resolve(strict=True)
    cases,trials,evidence,bounds=R.modules(root)
    raw=evidence.read_json
    commands=raw((HERE/'commands.json').read_bytes())
    original=raw((HERE/'screen/manifest.json').read_bytes())
    source=root/'docs/benchmarks/stable-tools.json'
    check(R.file_sha(source)==commands['stable'],'tool digest')
    check(R.file_sha(HERE/'run.py')==original['runner'],'base runner digest')
    for f,d in original['helpers'].items():check(R.file_sha(root/f)==d,'changed helper '+f)
    meta=dict(commands=R.COMMANDS,source=commands['stable'],cases=R.CASES,runner=R.file_sha(Path(__file__)),
              harness=R.file_sha(HERE/'run.py'),seed=R.SEED,measured=5)
    with tempfile.TemporaryDirectory() as tmp:
        wd=Path(tmp)
        jobs,meta['options']=build(commands,cases,wd if args.mode!='read' else None)
        meta['jobs']=R.sha256(R.encode(jobs)).hexdigest()
        schedule=[(k,-1) for k in sorted(jobs)]
        if args.mode!='screen':
            screen=raw(args.screen.read_bytes())
            validate(screen,meta,schedule)
            probes={k:r for k,i,r in screen['samples']}
            cells=eligibility(jobs,probes)
            schedule=list(R.order([k for k,v in cells.items() if not v],6))
            meta['screen']=R.file_sha(args.screen)
        if args.mode=='read':
            final=raw(args.timing.read_bytes())
            validate(final,meta,schedule)
            check(screen['cpu']==final['cpu'] and screen['host']==final['host'] and screen['stamp']<=final['stamp'],'changed host')
            summary={}
            for k,errors in sorted(cells.items()):
                job=jobs[k]
                status=R.verdict(job,probes[k])
                mode='record' if status=='wrapped' else 'same-cli' if job['profile']=='tq-auto' else 'native'
                out=summary[k]=dict(protocol=mode,screened=status,reason=['/'.join(x) for x in errors])
                if errors:continue
                rr=[r for name,i,r in final['samples'] if name==k]
                for i,r in enumerate(rr):
                    result=R.verdict(job,r)
                    if result!=status:out['reason'].append(f'round-{i}/{result}')
                if not out['reason']:
                    out['wall_ns']=median(r['wall_ns'] for r in rr[1:])
                    out['peak_kib']=median(r['usage'][0] for r in rr[1:])
            sys.stdout.buffer.write(R.encode(summary)+b'\n')
            return
        cpu,=os.sched_getaffinity(0)
        check(args.mode=='screen' or cpu==screen['cpu'],'single CPU')
        _,prefix,polars,verify=R.runtime(root,args.paths,wd,meta['harness'])
        host=next(s.split(':',1)[1].strip() for s in Path('/proc/cpuinfo').read_text().splitlines() if 'model name' in s)
        batch=dict(meta,stamp=datetime.now(timezone.utc).isoformat(),cpu=cpu,host=host,samples=[])
        print(args.mode,len(schedule),flush=True)
        for key,idx in schedule:
            job=jobs[key]
            command=prefix[job['program']]+[s.replace('{input}','input.jsonl') for s in job['argv']]
            src=wd/job['source']['key']
            with tempfile.TemporaryDirectory(dir=wd) as folder:
                work=Path(folder)
                result=R.execute(job,trials.environment(work),cpu,src,command,work,idx,bounds,cases)
            check(R.file_sha(src)==job['source']['sha256'],'changed input')
            batch['samples'].append([key,idx,result])
        verify()
        batch['records_sha256']=R.sha256(R.encode(batch['samples'])).hexdigest()
        validate(batch,meta,schedule)
        with (args.screen if args.mode=='screen' else args.timing).open('xb') as f:
            f.write(R.encode(batch)+b'\n')
        if args.mode=='screen':print(eligibility(jobs,{k:r for k,i,r in batch['samples']}),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=('screen','timing','read'))
    p.add_argument('--repo',type=Path,required=True)
    p.add_argument('--paths',type=Path)
    p.add_argument('--screen',type=Path,default=HERE/'options-screen.json')
    p.add_argument('--timing',type=Path,default=HERE/'options-timing.json')
    run(p.parse_args())
