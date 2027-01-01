"""Deterministic whole-record controls for CSV and TSV scalar queries."""
import json
import random
from hashlib import sha256
from pathlib import Path
from itertools import product
import argparse, subprocess, tempfile


def digest(blob):
    return sha256(blob).hexdigest()


def fixtures(fmt):
    sep=b',' if fmt=='csv' else b'\t'
    yield 'empty', b''
    yield 'only-empty-fields', b'\n\r\n'+sep+b'\r'+sep+b'\n'+sep+sep
    yield 'types', sep.join([b'0',b'-042',b'+2',b'1e2',b'3.14159',b'false',b'null',b'true',b'"true"',b'""',b' 1',b'9#3',b'\xff'])+b'\r\n'
    yield 'escaped', sep.join([b'"a""b"', b'a\\tb', b'\\\t', b'\\q', b'\\0', b'\\n', b'\\r', b'a\r\n', b'\\'])
    yield 'utf8','a雪,🤔\t42\n雪'.encode()
    yield 'comments', b'7'+sep+b'#text\n#input'+sep+b'9\n'
    yield 'EOF',b'7'+sep+b'"open\r\n'+sep+b'part'
    alphabet=b'x"\\\r\n'+sep
    yield 'short-words',b'\n'.join(bytes(row) for width in range(1,6) for row in product(alphabet,repeat=width))
    for offset in (-1,0,1):
        a=b'"'+b'x'*(8192+offset-2)
        if fmt=='csv':
            yield f'boundary-{offset}',a+b'""multi\r\nline",17\r\n'+b'y'*(8192-3+offset)+b'\r\nend,"1"'
        else:
            yield f'boundary-{offset}',a+b'\\n\t17\r\n'+b'y'*(8192-3+offset)+b'\r\nend\t\\'
    rng=random.Random(273)
    atoms=[b' A ',b'\x00',b'\r',b'"',b'\n',b'\\',b'\t',b'123',b'00',b'12e2',b'false',b'true',b'null',b'\xff',sep,b'']
    yield 'random', b'\n'.join(sep.join(rng.choice(atoms) for _ in range(1+rng.randrange(11))) for _ in range(2048))


def run(exe,args,data=b'',cwd=None):
    p=subprocess.run([exe,*args],cwd=cwd,input=data,capture_output=True,timeout=15)
    return p.returncode,p.stdout,p.stderr


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--prior",type=Path)
    opts=parser.parse_args()
    exe=opts.exe.resolve(strict=True)
    recorded={}
    def record(key,actual,expected=None,extra=None):
        if expected is not None and expected!=actual:
            raise ValueError((key,[(r[0],len(r[1]),r[1][:55],r[2][:100]) for r in [expected,actual]]))
        c,out,err=actual
        assert key not in recorded
        recorded[key]=dict(status=c,stdout=digest(out),stderr=digest(err),output_bytes=len(out),files=extra)
    for fmt in ('csv','tsv'):
        for name,data in fixtures(fmt):
            for q in ['length',*[f'.[{n}]' for n in (0,1,2,3,4,5,9,12,1024,2**63-1,2**63,2**64)],'.[-1]','.[0+1]','.[0]?','.[0:2]','def length: 19; length']:
                args=['--from',fmt,'-ce','--json-errors']
                before=run(exe,[*args,'def original: .; original | ('+q+')'],data)
                record(f'{fmt}/{name}/{q}',run(exe,[*args,q],data),before)
        data=b'7,5\nfalse,\n' if fmt=='csv' else b'7\t5\nfalse\t\n'
        for q in ['length','.[0]','.[1]']:
            for flag in ['--stream','--seq','--stream-errors','--unbuffered','--raw-output0','--check','--explain','-s','-n','-r','-e']:
                record(f'{fmt}/{flag}/{q}',run(exe,['--from',fmt,flag,'-c',q],data))
        with tempfile.TemporaryDirectory() as wd:
            root=Path(wd)
            for q in ['length','.[0]','.[1]','.[9223372036854775807]']:
                path=root/('test.'+fmt)
                path.write_bytes(data)
                direct=run(exe,['-ce','--json-errors',q,path.name],cwd=wd)
                whole=run(exe,['-ce','--json-errors','def original: .; original | ('+q+')',path.name],cwd=wd)
                record(f'{fmt}/inferred/{q}',direct,whole)
                for target in ['csv','json']:
                    path.write_bytes(data)
                    x=run(exe,['-i','--to',target,'-c',q,path.name],cwd=wd)
                    output=path.read_bytes()
                    assert list(root.iterdir())==[path]
                    assert (x[0]==0 and output==direct[1]) if target=='json' else (x[0]>0 and output==data)
                    record(f'{fmt}/edit-{target}/{q}',x,extra=digest(output))
    if opts.prior:
        old=json.loads(opts.prior.read_bytes())['checks']
        bad=[k for k in old if old[k]!=recorded.get(k)]
        assert not bad and len(recorded)==len(old),bad[:7]
    opts.output.write_text(json.dumps(dict(sha256=digest(exe.read_bytes()),checks=recorded),ensure_ascii=False,separators=(',',':'))+'\n')
    print(len(recorded),'CSV/TSV comparisons and controls,',sum(1 for k in recorded if '/edit-' in k),'in-place checks')


if __name__=='__main__':
    main()
