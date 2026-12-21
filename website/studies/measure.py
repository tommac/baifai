"""Recount the saved reading responses and time the five reviewed programs on macOS.
Usage: python measure.py /path/to/pinned/source > candidate.json
Requires a release CLI in that checkout. Never use this harness for untrusted submissions.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import statistics
import subprocess
import sys
import tempfile
import time

import tiktoken
from guest import compile_guest

HERE = Path(__file__).resolve().parent
ROOT = Path(sys.argv[1]).resolve()
CLI = ROOT/"target/release/baifai"
TRIAL = json.loads((HERE/"responses.json").read_text())
TASK = (HERE/"reading.txt").read_text().rstrip("\n")
PILOT = json.loads((ROOT/"bench/pilot-results.json").read_text())
EDITS = json.loads((ROOT/"bench/edits.json").read_text())["answers"]
FILES = {"BAIFAI":"baifai.bfc","Python":"python.py","Rust":"rust.rs","C":"c.c","Go":"go.go"}
ENC = ("o200k_base","cl100k_base")
ROUNDS = 15
MIN = -(1 << 63)
CALLS = [(name, [int(i) if i!="MIN" else MIN for i in args.split(",")])
         for name,args in re.findall(r"(median|divide|series)\(([^)]+)\)", TASK)]
assert len(CALLS) == 12 and platform.system()=="Darwin"
assert tiktoken.__version__==PILOT["tokenizer_version"]


def expected(name,a,b,c):
    if name=="median":
        return sorted([a,b,c])[1]
    if name=="divide":
        if not b or (a==MIN and b==-1):
            return c
        return abs(a)//abs(b)*(-1 if a*b<0 else 1)
    return sum(max(-100,min(a+i*b,100)) for i in range(c))


ANSWERS = [expected(f,*args) for f,args in CALLS]
def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def checked(args,cwd=ROOT):
    return subprocess.check_output(args,cwd=cwd,text=True,timeout=120).rstrip("\n")


def replay_writing():
    """Keep the frozen grading cases and replace only the compact build step."""
    path = ROOT/"bench/pilot.py"
    if hashlib.sha256(path.read_bytes()).hexdigest() != "10fdcdfc744b1dad7549e53ba233b70e7d92d7355221d41d0a31140598c09f32":
        raise ValueError("Expected the reviewed pilot from 363516f")
    spec = importlib.util.spec_from_file_location("pilot",path)
    pilot = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pilot)
    run = pilot.run
    evidence = []

    def guest_run(cmd,folder,*args):
        if cmd[1:4] == ["assemble","pilot.bfc","pilot.bf"]:
            evidence.append(compile_guest(CLI,folder/"pilot.bfc",folder/"pilot.bf"))
            return ""
        return run(cmd,folder,*args)

    pilot.run = guest_run
    pilot.main()
    if len(evidence)!=2 or json.loads((ROOT/"target/bench/pilot.json").read_text())!=PILOT:
        raise ValueError("Pilot replay disagrees with the frozen study")
    return dict(original=evidence[0], edited=evidence[1])


def prepare(language,source,folder):
    calls = [f"{name}({','.join(map(str,args))})" for name,args in CALLS]
    src = FILES[language]
    if language=="BAIFAI":
        emit = " ".join(f"(emit (@{f} {' '.join(map(str,a))}))" for f,a in CALLS)
        wrapped = "!bf2 trial\n"+source+"\ntest check eff (io.out):(do "+emit+")"
        compile_cmd = None
        run = [CLI,"run","trial.bf","--allow-io","--no-cache","--json"]
        artifact = "trial.bf"
    elif language=="Python":
        wrapped = source+"\n"+"\n".join("print("+c+")" for c in calls)
        compile_cmd = None
        run = [sys.executable,"-I",src]
        artifact = None
    else:
        if language=="C":
            wrapped = "#include <stdint.h>\n#include <stdio.h>\n"+source+"\nint main(void){\n"
            wrapped += "\n".join('printf("%lld\\n",(long long)'+c.replace(str(MIN),"INT64_MIN")+");" for c in calls)
            compile_cmd = ["cc","-std=c17","-O2"]
        elif language=="Rust":
            wrapped = source+"\nfn main(){\n"+"\n".join('println!("{}",'+c+');' for c in calls)
            compile_cmd = ["rustc","--edition=2021","-O"]
        elif language=="Go":
            wrapped = 'package main\nimport "fmt"\n'+source+"\nfunc main(){\n"
            wrapped += "\n".join("fmt.Println("+c+")" for c in calls)
            compile_cmd = ["go","build"]
        wrapped += "\n}\n"
        artifact = "runner"
        compile_cmd += ["-o",artifact,src]
        run = ["./runner"]
    (folder/src).write_text(wrapped+"\n")
    guest = compile_guest(CLI,folder/src,folder/artifact) if language=="BAIFAI" else None
    if compile_cmd:
        checked(compile_cmd,folder)
    return run, (folder/artifact).stat().st_size if artifact else None, guest


def measure(folder,cmd,is_baifai):
    # wait4 reports child peak RSS in bytes on macOS. Capture only a few short lines.
    with tempfile.TemporaryFile() as output:
        start = time.perf_counter_ns()
        with subprocess.Popen(cmd,cwd=folder,stdout=output) as process:
            pid,status,usage = os.wait4(process.pid,0)
            elapsed = time.perf_counter_ns()-start
            process.returncode = os.waitstatus_to_exitcode(status)
            assert pid == process.pid and process.returncode == 0
        output.seek(0)
        result = output.read().decode()
    if is_baifai:
        content = json.loads(result)
        assert content["success"] and len(content["tests"])==1
        result = content["tests"][0]["output"]
    assert list(map(int,result.splitlines())) == ANSWERS
    return elapsed, usage.ru_maxrss


def main():
    import contextlib
    import io
    os.environ.update(GOPROXY="off",GOWORK="off",GOENV="off",GOTOOLCHAIN="local",GOCACHE=str(ROOT/"target/bench/gocache"))
    with contextlib.redirect_stdout(io.StringIO()):
        sys.argv = [str(ROOT/"bench/pilot.py")]
        builds = replay_writing()
    counters = {name:tiktoken.get_encoding(name).encode_ordinary for name in ENC}
    info = dict(platform=platform.system()+" "+platform.mac_ver()[0],cpu=platform.machine(),
                python=platform.python_version(),rust=checked(["rustc","--version"]),
                go=checked(["go","version"]),cc=checked(["cc","--version"]).splitlines()[0],
                baifai=checked([CLI,"--version"]),tokenizer=tiktoken.__version__)
    output = dict(TRIAL,environment=info,reading_task=TASK,expected=ANSWERS,rounds=ROUNDS,
                  reading={},runtime={},formats={},writing=PILOT,guest_builds=builds)
    with tempfile.TemporaryDirectory() as work:
        commands={}
        for language,file in FILES.items():
            folder=Path(work)/language
            folder.mkdir()
            lang=language.lower()
            source=(ROOT/"bench/answers"/file).read_text().removesuffix("\n")
            arm = PILOT["answers"]["baifai-brief" if lang=="baifai" else lang]
            assert sha(source)==arm["answer_sha256"] and sha(EDITS[lang])==arm["edit_sha256"]
            task=TASK.format(language=language,source=source)
            raw=TRIAL["responses"][language]
            reply=json.loads(raw)
            assert len(reply)==len(ANSWERS) and all(type(i)==int for i in reply)
            row=dict(source=source,correct=sum(a==b for a,b in zip(reply,ANSWERS)),
                     source_bytes=len(source.encode()),lines=len(source.splitlines()),prompt_sha256=sha(task))
            for enc,count in counters.items():
                assert len(count(source))==arm[enc]["output"]
                row[enc]=dict(source=len(count(source)),prompt=len(count(task)),reply=len(count(raw)),
                              total=len(count(task))+len(count(raw)))
            output["reading"][language]=row
            command,size,guest=prepare(language,source,folder)
            if guest:
                builds["reading"]=guest
            commands[language]=(folder,command,language=="BAIFAI")
            output["runtime"][language]=dict(artifact_bytes=size,samples_ns=[],peak_rss_bytes=[])
            measure(*commands[language])
        langs=list(FILES)
        for i in range(ROUNDS):
            for lang in langs:
                ns,rss=measure(*commands[lang])
                row=output["runtime"][lang]
                row["samples_ns"].append(ns)
                row["peak_rss_bytes"].append(rss)
            langs=langs[1:]+langs[:1]
        for row in output["runtime"].values():
            row["median_ns"]=statistics.median(row["samples_ns"])
            row["median_rss_bytes"]=statistics.median(row["peak_rss_bytes"])
    for key in ("core","io","holes","raytracer","selfhost"):
        path="examples/"+key+".bf"
        formats={"json":checked([CLI,"inspect",path,"--no-cache"]),
                 "editable":checked([CLI,"inspect",path,"--source","--no-cache"]),
                 "compact":checked([CLI,"compact",path,"--no-cache"])}
        output["formats"][key]={e:{name:len(count(text)) for name,text in formats.items()} for e,count in counters.items()}
    print(json.dumps(output,indent=2))


if __name__=="__main__":
    main()
