#!/usr/bin/env python3
import argparse, json, os, re, signal, subprocess, time, threading, pathlib, hashlib, platform, shutil, struct, zlib
p=argparse.ArgumentParser()
p.add_argument('--stage',type=pathlib.Path,required=True);p.add_argument('--output',type=pathlib.Path,required=True)
p.add_argument('--safety-floor-mib',type=int,default=128);p.add_argument('--timeout-s',type=int,default=1800);p.add_argument('--budget',type=int,required=True);p.add_argument('--size',choices=['512','832'],required=True)
p.add_argument('--ref',type=pathlib.Path);p.add_argument('--cache',type=pathlib.Path);p.add_argument('--direct-capture',type=int,choices=[0,1]);p.add_argument('--cli',type=pathlib.Path);p.add_argument('--band',type=int);p.add_argument('--disable-prefetch',action='store_true')
p.add_argument('--warm-reuse',action='store_true',help='explicitly reuse a disposable cache created by a prior successful trial')
a=p.parse_args()
if platform.system() != 'Linux' or platform.machine() != 'x86_64': p.error('Linux x86_64 required')
if a.budget <= 0 or a.band is None or a.band <= 0 or a.cli is None: p.error('positive budget and band and explicit candidate binary required')
if not (128 <= a.safety_floor_mib <= 8192 and 60 <= a.timeout_s <= 3600):
    p.error('safety floor >=128 MiB and timeout 60–3600 seconds required')
if a.ref is None or a.cache is None or a.direct_capture is None:
    p.error('explicit reference, isolated cache, and ON/OFF flag required')
a.stage=a.stage.resolve();a.output=a.output.resolve()
a.cache=a.cache.resolve(); a.ref=a.ref.resolve(); a.cli=a.cli.resolve()
if a.output.exists():p.error('output directory must be new')
if a.output == a.cache or a.output in a.cache.parents or a.cache in a.output.parents: p.error('output and cache directories must be separate')
if a.cache.exists() and (not a.cache.is_dir() or not a.warm_reuse or not any(a.cache.glob('*.snapref'))): p.error('cold cache directory must be new; warm reuse requires a prior disposable cache')
if a.warm_reuse and (not a.cache.is_dir() or not (a.cache/'.snapref-benchmark-cache-v1').is_file()): p.error('warm reuse requires marker from a prior successful disposable test')
if not a.ref.is_file() or not a.cli.is_file() or not os.access(a.cli, os.X_OK): p.error('reference and executable candidate must exist')
for filename in ('anima-q4.gguf','qwen3-q4.gguf','vae.safetensors','taew.safetensors','snapref_v3.safetensors'):
    if not (a.stage/filename).is_file(): p.error('missing model: '+filename)
for target in (a.cache,a.output):
    parent=target.parent
    while not parent.exists() and parent != parent.parent: parent=parent.parent
    if shutil.disk_usage(parent).free < 1024**3: p.error('need at least 1 GiB free disk space for disposable output/cache')
if a.stage==a.output or a.stage in a.output.parents or a.stage==a.cache.resolve() or a.stage in a.cache.resolve().parents or a.cache in a.stage.parents:
    p.error('output/cache must be outside existing model installation')
a.output.mkdir(parents=True)
cli=a.cli
cmd=[str(cli),'--diffusion-model',str(a.stage/'anima-q4.gguf'),'--llm',str(a.stage/'qwen3-q4.gguf'),'--vae',str(a.stage/'vae.safetensors'),'--taesd',str(a.stage/'taew.safetensors'),'--mmap','--attn-type','flash','-p','anime illustration, a calico cat beside a potted plant in a sunlit room, soft colors, detailed background','--cfg-scale','1','--sampling-method','euler','--scheduler','beta','-t','2','-s','42','-v']
cmd+=['-W','512','-H','512','--steps','4'] if a.size=='512' else ['-W','416','-H','608','--steps','4','--hires','--hires-width','832','--hires-height','1216','--hires-sigmas','0.8,0.0']
if a.disable_prefetch:cmd+=['--disable-prefetch']
if a.ref:
    cmd+=['-r',str(a.ref.resolve()),'--snapref',str(a.stage/'snapref_v3.safetensors')]
cmd+=['-o',str(a.output/'output.png')]
env=dict(os.environ,SD_ANIMA_RAM_MB=str(a.budget))
for key in ('SD_SNAPREF_CACHE','SD_SNAPREF_DUMP','SD_SNAPREF_FILEBACKED_CAPTURE','SD_SNAPREF_DIRECT_CAPTURE','SD_TAE_DIRECT_BANDS','SD_TAE_BAND_MB'):
    env.pop(key,None)
env['SD_SNAPREF_CACHE']=str(a.cache)
if a.direct_capture is not None:env['SD_SNAPREF_DIRECT_CAPTURE']=str(a.direct_capture)
CGROUP_BASE=pathlib.Path('/sys/fs/cgroup')
def cgroup_path(pid='self'):
    try:
        rel=next(line.split(':',2)[2] for line in pathlib.Path(f'/proc/{pid}/cgroup').read_text().splitlines() if line.startswith('0::'))
        path=CGROUP_BASE / rel.lstrip('/')
        if '..' in path.parts: return None
        # Proc and cgroup mounts can expose different roots in a container.
        # Do not substitute the host root for an unresolved nested cgroup.
        if (path/'memory.current').is_file(): return path
    except (OSError,StopIteration,ValueError): pass
    return None

def hoststats():
    v=dict((k,int(n)) for k,n in re.findall(r'^(MemAvailable|SwapTotal|SwapFree):\s+(\d+)',pathlib.Path('/proc/meminfo').read_text(),re.M))
    try:
        v.update({k:int(n) for k,n in re.findall(r'^(pswpin|pswpout|oom_kill)\s+(\d+)',pathlib.Path('/proc/vmstat').read_text(),re.M)})
    except OSError:pass
    cg=cgroup_path()
    if cg:
        try:
            v['cgroup_current_bytes']=int((cg/'memory.current').read_text())
            v['cgroup_events']={k:int(n) for k,n in (l.split() for l in (cg/'memory.events').read_text().splitlines())}
        except (OSError,ValueError):pass
    return v

def effective_available_kib(pid='self'):
    host=hoststats(); remaining=[host.get('MemAvailable',0)]
    cg=cgroup_path(pid)
    if cg:
        for path in (cg,*cg.parents):
            if path != CGROUP_BASE and CGROUP_BASE not in path.parents: break
            try:
                limit=(path/'memory.max').read_text().strip()
                if limit!='max':
                    remaining.append(max(0,int(limit)-int((path/'memory.current').read_text()))//1024)
            except (OSError,ValueError): pass
    return min(remaining)
before=hoststats()
before['effective_available_kib']=effective_available_kib()
if before['effective_available_kib'] < a.safety_floor_mib*1024:
    (a.output/'summary.json').write_text(json.dumps({'status':'not_started','reason':'below runtime safety floor','host_before':before},indent=2))
    p.error('below runtime safety floor; not started')
a.cache.mkdir(parents=True,exist_ok=a.warm_reuse)
def sha256_file(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1<<20),b''):h.update(chunk)
    return h.hexdigest()
if a.band is not None: env['SD_TAE_BAND_MB']=str(a.band)
binary_sha256=sha256_file(cli)
run_env={k:v for k,v in env.items() if k.startswith(('SD_ANIMA_','SD_FA_','SD_TAE_')) and re.fullmatch(r'[-+0-9.]+',v)}
start=time.monotonic(); events=[]; samples=[]; stopped_reason=None; usage=None
with (a.output/'cli.log').open('w') as log:
    child=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,env=env,cwd=a.output,start_new_session=True,text=True,encoding='utf-8',errors='replace',bufsize=1)
    log_lock=threading.Lock(); log_closed=threading.Event()
    def read():
        for line in child.stdout:
            with log_lock:
                if log_closed.is_set(): break
                line=line.rstrip(); log.write(f'{time.monotonic()-start:.3f} {line}\n');log.flush();events.append((round(time.monotonic()-start,3),line))
    reader=threading.Thread(target=read,daemon=True);reader.start()
    try:
        while True:
            status_file=pathlib.Path(f'/proc/{child.pid}/status')
            try:
                s={k:int(v) for k,v in re.findall(r'^(VmRSS|RssAnon|RssFile|VmHWM|VmSwap|RssShmem):\s+(\d+)\s+kB',status_file.read_text(),re.M)}
                av=int(re.search(r'^MemAvailable:\s+(\d+)',pathlib.Path('/proc/meminfo').read_text(),re.M).group(1));s['available']=av; s['effective_available']=effective_available_kib(child.pid)
                try:
                    io=pathlib.Path(f'/proc/{child.pid}/io').read_text()
                    s.update({k:int(v) for k,v in re.findall(r'^(read_bytes|write_bytes|rchar|wchar):\s+(\d+)',io,re.M)})
                except OSError:pass
                try:
                    cg=cgroup_path(child.pid)
                    if cg:
                        s['cgroup_current_bytes']=int((cg/'memory.current').read_text())
                        s.update({'cg_'+k:int(v) for k,v in re.findall(r'^(anon|file|file_dirty|file_writeback|shmem)\s+(\d+)',(cg/'memory.stat').read_text(),re.M)})
                except OSError:pass
                samples.append({'t':round(time.monotonic()-start,3),**s})
                if s['effective_available']<a.safety_floor_mib*1024:raise RuntimeError('safety stop: available memory below floor')
            except (FileNotFoundError,ProcessLookupError):pass
            if time.monotonic()-start>a.timeout_s:raise RuntimeError('safety stop: elapsed timeout')
            pid,status,wait_usage=os.wait4(child.pid,os.WNOHANG)
            if pid:
                usage=wait_usage; child.returncode=os.waitstatus_to_exitcode(status);break
            time.sleep(.2)
    except BaseException as e:
        stopped_reason=str(e) or type(e).__name__
        if child.returncode is None:
            try:os.killpg(child.pid,signal.SIGTERM)
            except ProcessLookupError:pass
            # Keep the group leader unreaped until escalation so its PID/PGID
            # cannot be reused, and terminate descendants even if leader exits.
            try: time.sleep(0.5)
            finally:
                try: os.killpg(child.pid,signal.SIGKILL)
                except ProcessLookupError: pass
                child.wait()
    finally:
        elapsed=time.monotonic()-start
        reader.join(timeout=10)
        with log_lock:
            log_closed.set()
            if reader.is_alive() and not stopped_reason: stopped_reason='CLI log did not drain'
summary={'binary_sha256':binary_sha256,'numeric_engine_env':run_env,'status':'stopped' if stopped_reason else ('complete' if child.returncode==0 else 'failed'),'stop_reason':stopped_reason,'safety_floor_mib':a.safety_floor_mib,'snapref':bool(a.ref),'direct_capture':a.direct_capture,'cache_files':[],'host_before':before,'host_after':hoststats(),'size':a.size,'weight_budget_mib':a.budget,'tae_band_mib':a.band,'disable_prefetch':a.disable_prefetch,'direct_markers':sum('SnapRef: directly recorded 56 tensors' in line for _,line in events),'warm_markers':sum('SnapRef: reference ' in line and ' loaded from ' in line for _,line in events),'seconds':round(elapsed,2),'returncode':child.returncode,'max_rss_mib':round(usage.ru_maxrss/1024,2) if usage is not None else None,'major_faults':usage.ru_majflt if usage is not None else None,'minor_faults':usage.ru_minflt if usage is not None else None,'fs_in_blocks':usage.ru_inblock if usage is not None else None,'fs_out_blocks':usage.ru_oublock if usage is not None else None,'io_peak':{k:max((s.get(k,0) for s in samples),default=0) for k in ['read_bytes','write_bytes','rchar','wchar']},'cgroup_sampling_available':any('cgroup_current_bytes' in s for s in samples),'peak_sample_mib':{k:round(max(s.get(k,0) for s in samples)/1024,2) if samples else None for k in ['RssAnon','RssFile','VmRSS','VmSwap','RssShmem']},'min_available_mib':round(min((s.get('available',0) for s in samples),default=before.get('MemAvailable',0))/1024,2),'min_effective_available_mib':round(min((s.get('effective_available',0) for s in samples),default=before['effective_available_kib'])/1024,2),'events':[{'t':t,'line':line} for t,line in events if re.search('SnapRef|buffer size|sampling started|sampling completed|decode|encode|low memory|hires|Upscal|generation completed|generating image',line,re.I)]}
try:
    summary['cache_files']=[(x.stat().st_size,sha256_file(x)) for x in sorted(a.cache.glob('*.snapref')) if x.is_file() and not x.is_symlink()]
except OSError as ex:
    if summary['status']=='complete': summary['status']='failed'; summary['stop_reason']='cache read failed: '+str(ex)

def png_payload_sha256(image, size):
    expected = (512, 512) if size == '512' else (832, 1216)
    h=hashlib.sha256(); seen_ihdr=False; seen_idat=False; seen_iend=False
    with image.open('rb') as f:
        if f.read(8)!=b'\x89PNG\r\n\x1a\n': raise ValueError('invalid PNG signature')
        file_size=image.stat().st_size
        while not seen_iend:
            header=f.read(8)
            if len(header)!=8: raise ValueError('truncated PNG header or missing IEND')
            n,kind=struct.unpack('>I4s',header)
            if n>file_size-f.tell()-4 or n>64*1024*1024: raise ValueError('invalid PNG chunk length')
            data=f.read(n); crc=f.read(4)
            if len(data)!=n or len(crc)!=4 or zlib.crc32(data,zlib.crc32(kind))!=struct.unpack('>I',crc)[0]:
                raise ValueError('truncated PNG chunk or CRC mismatch')
            if not seen_ihdr and kind!=b'IHDR': raise ValueError('IHDR must be first')
            if kind==b'IHDR':
                if seen_ihdr or n!=13 or struct.unpack('>II',data[:8])!=expected: raise ValueError('unexpected PNG dimensions/header')
                seen_ihdr=True; h.update(data)
            elif kind==b'IDAT': seen_idat=True; h.update(data)
            elif kind==b'IEND':
                if n!=0 or not seen_idat or f.read(1): raise ValueError('invalid IEND, missing IDAT or trailing bytes')
                seen_iend=True
    return h.hexdigest()

if child.returncode==0 and not stopped_reason and (a.output/'output.png').is_file():
    image=a.output/'output.png'
    try:
        summary['png_sha256']=sha256_file(image)
        summary['pixel_payload_sha256']=png_payload_sha256(image,a.size)
    except (OSError,ValueError,struct.error) as ex:
        summary['status']='failed'; summary['stop_reason']='invalid PNG: '+str(ex)
if summary['status']=='complete':
    expected_direct=0 if a.warm_reuse or not a.direct_capture else 1
    if 'pixel_payload_sha256' not in summary or len(summary['cache_files'])!=1:
        summary['status']='failed'; summary['stop_reason']='missing output or unexpected cache count'
    elif summary['direct_markers']!=expected_direct or summary['warm_markers']!=(1 if a.warm_reuse else 0):
        summary['status']='failed'; summary['stop_reason']='requested SnapRef cache path was not observed (possible fallback)'
if summary['status']=='complete' and not a.warm_reuse:
    try: (a.cache/'.snapref-benchmark-cache-v1').touch(exist_ok=False)
    except OSError as ex: summary['status']='failed'; summary['stop_reason']='cache marker write failed: '+str(ex)
(a.output/'timeline.json').write_text(json.dumps(samples,indent=2)+'\n');(a.output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary,indent=2));raise SystemExit(1 if summary['status']!='complete' else 0)
