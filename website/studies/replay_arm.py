"""BAIFAI-only replay of the frozen website benchmark; no model or rival-language runs."""
import argparse
import os,sys,json,hashlib,subprocess,statistics,platform,importlib.util,traceback
from pathlib import Path
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--arm", required=True, choices=["BAIFAI"])
parser.add_argument("--release-root", required=True, type=Path)
parser.add_argument("--revision", required=True)
parser.add_argument("--cli-sha256", required=True)
parser.add_argument("--compiler-sha256", required=True)
parser.add_argument("--fixture-manifest-sha256", required=True)
parser.add_argument("--tokenizer-cache", required=True, type=Path)
parser.add_argument("--output", required=True, type=Path)
args=parser.parse_args()
root=args.release_root.resolve()
out=args.output.resolve()
cli=root/'target/cli/baifai'
guest=root/'target/baifai/rebuilt.bf'
os.environ['TIKTOKEN_CACHE_DIR']=str(args.tokenizer_cache.resolve())
os.environ['BAIFAI_COMPILER']=str(guest)
sys.dont_write_bytecode=True
import tiktoken
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
manifest_file=Path(__file__).resolve().with_name("replay_arm_fixtures.json")
if sha(manifest_file)!=args.fixture_manifest_sha256:
    raise SystemExit("fixture manifest digest disagrees with approved input")
for path,expected in json.loads(manifest_file.read_bytes()).items():
    if sha(root/path)!=expected:
        raise SystemExit("changed archived fixture: "+path)
# Refuse before running any guest tool or writing a report if a pin does not agree.
if sha(cli)!=args.cli_sha256 or sha(guest)!=args.compiler_sha256:
    raise SystemExit("release artifact digest disagrees with approved input")
if subprocess.check_output(["git","-C",root,"rev-parse","HEAD"],text=True).strip()!=args.revision:
    raise SystemExit("release source revision disagrees with approved input")
if platform.system() != "Darwin" or tiktoken.__version__ != "0.12.0":
    raise SystemExit("the pinned timing study requires macOS and tiktoken 0.12.0")
for name, expected in {
    "o200k_base": "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d",
    "cl100k_base": "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7",
}.items():
    key = hashlib.sha1(f"https://openaipublic.blob.core.windows.net/encodings/{name}.tiktoken".encode()).hexdigest()
    cache_file = args.tokenizer_cache / key
    if not cache_file.is_file() or sha(cache_file) != expected:
        raise SystemExit("missing or incompatible pinned tokenizer vocabulary: " + name)
out.mkdir(parents=True,exist_ok=False)
def import_at(name,path,argv=None):
    sys.path.insert(0,str(path.parent))
    old=sys.argv
    if argv: sys.argv=argv
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec)
    try: spec.loader.exec_module(m)
    finally: sys.argv=old; sys.path.pop(0)
    return m
def run(args,cwd=root):
    return subprocess.check_output(args,cwd=cwd,timeout=120)
def write(data): (out/'results.json').write_text(json.dumps(data,indent=2)+'\n')
def pin(path,revision):
    orig=run(['git','show',f'{revision}:{path}'])
    assert (root/path).read_bytes()==orig, f'fixture changed: {path}'
    return hashlib.sha256(orig).hexdigest()
baseline=json.loads((root/'website/studies/2026-12-21.json').read_text())
old=baseline['revision']
result={'arm':'BAIFAI','fixture_manifest_sha256':sha(manifest_file),'release':run([cli,'--version']).decode().strip(),'commit':run(['git','rev-parse','HEAD']).decode().strip(),
 'environment':{'platform':platform.platform(),'cpu':platform.machine(),'tokenizer':tiktoken.__version__,'version':run([cli,'--version']).decode().strip()},
 'sha256':{'cli':sha(cli),'compiler':sha(guest)},'baseline':old,'fixtures':{},'errors':{}}

def section(name,fn):
    print('START',name,flush=True)
    try: result[name]=fn()
    except Exception as e:
        result['errors'][name]=traceback.format_exc()
        print(result['errors'][name],flush=True)
    write(result)
    print('END',name,flush=True)
m=import_at('measurement',root/'website/studies/measure.py',['measure.py',str(root)])
m.CLI=cli
def compile_guest(exe,source,destination):
    data=json.loads(run([exe,'self-build',source,destination,'--compiler',guest,'--cross-check','--json'],destination.parent))
    assert data['success'] and not data['partial'] and data['cross_checked'] and data['compiler_sha256']==sha(guest)
    assert data['sha256']==sha(destination)
    (destination.parent/'build.json').write_text(json.dumps(data,indent=2))
    return {k:data[k] for k in ('compiler_sha256','sha256','program_id','cross_checked')}
m.compile_guest=compile_guest
def reading():
    result['fixtures']['bench/answers/baifai.bfc']=pin('bench/answers/baifai.bfc',old)
    source=(root/'bench/answers/baifai.bfc').read_text().removesuffix('\n')
    assert source==baseline['reading']['BAIFAI']['source']
    assert m.ANSWERS==baseline['expected']
    d=out/'reading'; d.mkdir()
    cmd,size,build=m.prepare('BAIFAI',source,d)
    warm=m.measure(d,cmd,True)
    samples=[m.measure(d,cmd,True) for _ in range(m.ROUNDS)]
    raw=baseline['responses']['BAIFAI']; prompt=m.TASK.format(language='BAIFAI',source=source)
    row={}
    for enc in m.ENC:
        count=tiktoken.get_encoding(enc).encode_ordinary
        row[enc]={'source':len(count(source)),'prompt':len(count(prompt)),'reply':len(count(raw)),'total':len(count(prompt))+len(count(raw))}
        assert row[enc]==baseline['reading']['BAIFAI'][enc]
    return {'correct':sum(x==y for x,y in zip(json.loads(raw),m.ANSWERS)),'reading_recount':row,'warmup':warm,
      'samples_ns':[x[0] for x in samples],'peak_rss_bytes':[x[1] for x in samples],
      'median_ns':statistics.median(x[0] for x in samples),'median_rss_bytes':statistics.median(x[1] for x in samples),
      'artifact_bytes':size,'guest_build':build,'all_execution_runs_correct':True}
section('reading_runtime',reading)
def writing():
    p=import_at('pilot',root/'bench/pilot.py'); p.BAIFAI=cli
    for f in ('bench/edits.json','bench/answers/no-guide.txt','bench/prompts.json'):
        result['fixtures'][f]=pin(f,old)
    vectors=p.cases(p.SEED)
    d=out/'writing'; d.mkdir()
    reject=p.rejected_attempt(d)
    source=p.inputs('baifai')[2]; replacement=p.EDITS['answers']['baifai']
    prefix,sep,_=source.partition('\n'+replacement.split('(')[0]+'('); assert sep
    for label,edited,code in (('original',False,source),('edited',True,prefix+'\n'+replacement)):
        folder=d/label; folder.mkdir()
        p.check_baifai(code,vectors,folder,edited)
    # Recount the frozen transcript, including failed no-guide attempt and repair.
    costs={}
    for enc in p.ENCODINGS:
        count=tiktoken.get_encoding(enc).encode_ordinary
        fix=p.PROMPTS['repair']+'\n'+p.PROMPTS['guides']['baifai-brief']
        for arm in ('baifai','baifai-brief','baifai-none'):
            base,prompt,ans=p.inputs(arm)
            inp,reply=len(count(prompt)),len(count(ans)); first=inp+reply
            history=first if arm!='baifai-none' else first+len(count(fix))+len(count(source))
            total=first if arm!='baifai-none' else first+history
            edit_input=history+len(count(p.EDITS['prompt'])); edit_output=len(count(replacement))
            val=dict(input=inp,output=reply,edit_input=edit_input,edit_output=edit_output,retained_total=total+edit_input+edit_output,guide_delta=inp-len(count(base)),visible_total=first)
            assert val==baseline['writing']['answers'][arm][enc],(arm,enc,val,baseline['writing']['answers'][arm][enc])
            costs.setdefault(arm,{})[enc]=val
    return {'checks_per_version':sum(map(len,vectors.values())),'original_and_edit_passed':True,'no_guide_rejection':reject,'costs':costs}
section('writing',writing)
def formats():
    rows={}
    d=out/'formats'; d.mkdir()
    for k in ('core','io','holes','raytracer','selfhost'):
        f='examples/'+k+'.bf'
        result['fixtures'][f]=pin(f,old)
        text={'json':m.checked([cli,'inspect',f,'--no-cache']),
              'editable':m.checked([cli,'inspect',f,'--source','--no-cache']),
              'compact':m.checked([cli,'compact',f,'--no-cache'])}
        for name,value in text.items(): (d/(k+'.'+name+'.txt')).write_text(value)
        rows[k]={enc:{name:len(tiktoken.get_encoding(enc).encode_ordinary(value)) for name,value in text.items()} for enc in m.ENC}
    return rows
section('formats',formats)
def systems():
    p=import_at('systems',root/'bench/os/replay.py'); p.CLI=cli; p.GUEST=guest
    d=out/'systems'; d.mkdir()
    old=json.loads((root/'bench/os/results.json').read_text())
    rows={}
    for model in ('astra','sol'):
        source=(p.HERE/model/'answer.bfc').read_text().removesuffix('\n')
        assert p.sha(source)==old['models']['gpt-6.2-'+model]['baifai']['answer_sha256']
        folder=d/model; folder.mkdir()
        cmd=p.build(folder,'baifai',source); (folder/'stdin').write_text('')
        samples=[]
        for i in range(6):
            code,content,elapsed,rss=p.execute(folder,cmd); data=json.loads(content)
            assert code==0 and data['success'] and len(data['tests'])==len(p.VECTORS) and all(t['status']=='passed' for t in data['tests'])
            (folder/f'run-{i}.json').write_text(content)
            samples.append((elapsed,rss))
        rows[model]={'checks':sum(map(len,p.VECTORS.values())),'warmup':samples[0],'samples':samples[1:],'median_ns':statistics.median(x[0] for x in samples[1:]),'median_rss_bytes':statistics.median(x[1] for x in samples[1:])}
    return rows
section('systems',systems)
def proofs():
    p=import_at('proofs',root/'bench/verified/replay.py'); p.HOST=cli; p.GUEST=guest; p.OUT=out/'verified'
    rows={}
    for task,cohort in p.MESSAGES.items():
        attempts=p.grade(task,'baifai',cohort['baifai'])
        rows[task]={'attempts':attempts,'passed':attempts[-1],
            'tokens':{enc:sum(t['input_tokens']+t['output_tokens'] for t in p.meter(cohort['baifai'],tiktoken.get_encoding(enc).encode_ordinary)) for enc in m.ENC}}
    return rows
section('proofs',proofs)

if result["errors"]:
    raise SystemExit("one or more benchmark sections failed; see results.json")
