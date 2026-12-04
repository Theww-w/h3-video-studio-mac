import os, sys, json, math, hashlib, shutil, subprocess, threading, webbrowser, html, time
from pathlib import Path
from datetime import datetime
import numpy as np
import cv2
import onnxruntime as ort
from PIL import Image, ImageOps, ImageDraw
from reference_download import download_reference
from platform_support import open_path,save_service_key

HOME = Path(__file__).resolve().parent
ROOT = HOME/'批次'
REF, PRODUCT, CLIP, MIX, PACK = '01_对标视频','02_产品三视图','03_H3生成视频','04_混剪成片','H3参考包'
RULE = {
    '产品匹配偏低': 'Keep the same product visible. Match the reference silhouette, finish and component positions throughout the movement.',
    '对标画面差异大': 'Follow the composition anchor for subject size and placement. Keep the background simple.',
    '疑似黑白空帧': 'Keep the subject lit and visible across the cut without fading to black or white.',
    '缺少音轨': 'Carry continuous room tone across the shots and synchronize contact sounds with visible movement.'
}
def write(p,s):
    p.write_text(s,encoding='utf-8')
def save(p,obj):
    write(p,json.dumps(obj,ensure_ascii=False,indent=2))
def read(p):
    return json.loads(p.read_text(encoding='utf-8'))
def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()
def command(name,*args):
    exe=HOME/'runtime'/(name+'.exe')
    r=subprocess.run([str(exe) if os.name=='nt' and exe.exists() else name,'-v','error',*map(str,args)],capture_output=True)
    if r.returncode: raise RuntimeError(r.stderr.decode('utf-8','replace')[-900:])
    return r.stdout
def ff(*args): return command('ffmpeg','-nostdin','-xerror',*args)
def probe(path):
    data=json.loads(command('ffprobe','-show_streams','-show_format','-of','json',path))
    v=next((s for s in data['streams'] if s['codec_type']=='video'),None)
    if not v: raise ValueError('缺少视频流 '+path.name)
    a=next((s for s in data['streams'] if s['codec_type']=='audio'),None)
    length=float(v.get('duration',data['format']['duration']))
    return length, a
def frame(path,t,target):
    ff('-ss',str(t),'-i',path,'-frames:v','1','-vf',"scale='min(1280,iw)':-2",'-pix_fmt','yuvj420p','-threads','1','-q:v','2',target)
    if not target.exists(): raise ValueError('取帧失败 '+path.name)
def reference_frame(path,t,target):
    from reference_cleaning import reference_frame as clean
    return clean(path,t,target,frame)


def scan(path,duration):
    frames=np.frombuffer(ff('-i',path,'-an','-vf','fps=4,scale=160:160','-pix_fmt','rgb24','-f','rawvideo','-'),np.uint8).reshape(-1,160,160,3)
    if not len(frames): raise ValueError('视频过短')
    cuts=[0.]
    for i in range(1,len(frames)):
        if i/4-cuts[-1]>=0.5 and duration-i/4>=0.35 and cv2.absdiff(frames[i],frames[i-1]).mean()>28:
            cuts.append(i/4)
    return frames,list(zip(cuts,cuts[1:]+[duration]))
class Vision:
    def __init__(self):
        opt=ort.SessionOptions()
        opt.intra_op_num_threads=4
        self.net=ort.InferenceSession(str(HOME/'dino.onnx'),opt,providers=['CPUExecutionProvider'])
    def encode(self,img):
        x=cv2.resize(np.asarray(img),(224,224))/255
        x=((x-[.485,.456,.406])/[.229,.224,.225]).transpose(2,0,1).astype('float32')
        vec=self.net.run(None,{'pixel_values':x[None]})[0][0,0]
        return vec/np.linalg.norm(vec)
def stamp(t):
    return f'{int(t)//60:02}:{t%60:06.3f}'
def prompt(n,shots,seconds,rules,fix):
    views=', '.join(f'<Picture {i+1}>' for i in range(n))
    defs=[f'<Subject 1> is the single product shown from multiple angles in {views}. Preserve its silhouette, colour, material and visible fittings.']
    retain=['<Subject 1> (all shots): fully_preserved - use the product views as the only source of identity.']
    lines=[]
    for i,(a,b,_) in enumerate(shots,1):
        pic=f'<Picture {n+i}>'
        defs.append(f'{pic} is the framing and lighting anchor for [Shot {i}].')
        retain.append(f'{pic} ([Shot {i}]): partially_preserved - transfer framing and lighting only. Exclude source branding, people and captions.')
        motion='Ease toward the product and settle on its outline.' if i==1 else 'Hold the final view steady.' if i==len(shots) else 'Slide the camera slightly to reveal surface detail.'
        advice=' '.join(RULE[k] for k in sorted({k for start,end,k in fix if start<b and end>a}-set(rules)))
        lines.append(f'[Shot {i}] At {stamp(a)}, {"open on" if i==1 else "cut to"} <Subject 1> in the placement and light of {pic}, on an uncluttered surface. {motion} Keep the room tone continuous until {stamp(b)}. {advice}')
    return '\n'.join(['subject_definitions:',*defs,'','summary:',f'Create one {seconds}-second product showcase with a continuous soundtrack.','',
        'retention_analysis:',*retain,'','detailed_description:',*(RULE[k] for k in rules),*lines,'','overall_soundscape:',
        'Quiet indoor ambience. Subtle synchronized sounds only for visible contact. No speech.','','non_diegetic_music:','None.'])
def join(paths,out,size):
    w,h=(int(z//2)*2 for z in size)
    args=[]
    filters=[]
    expected=0
    for i,path in enumerate(paths):
        length,audio=probe(path)
        expected+=length
        args+=['-i',path]
        filters.append(f'[{i}:v:0]setpts=PTS-STARTPTS,fps=30,scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2:reset_sar=1,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,format=yuv420p[v{i}]')
        if audio:
            filters.append(f'[{i}:a:0]atrim=duration={length},asetpts=PTS-STARTPTS,aresample=48000:async=1:first_pts=0,aformat=channel_layouts=stereo,apad=whole_dur={length}[a{i}]')
        else:
            filters.append(f'anullsrc=r=48000:cl=stereo,atrim=duration={length}[a{i}]')
    filters.append(''.join(f'[v{i}][a{i}]' for i in range(len(paths)))+f'concat=n={len(paths)}:v=1:a=1[v][a]')
    tmp=out.with_name('校验中.mp4')
    ff('-y',*args,'-filter_complex',';'.join(filters),'-map','[v]','-map','[a]','-c:v','libx264','-crf','18','-preset','fast','-c:a','aac','-b:a','192k','-movflags','+faststart',tmp)
    d,a=probe(tmp)
    if not a or max(abs(d-expected),abs(float(a['duration'])-expected))>.12*len(paths):
        raise ValueError('拼接时长异常，请检查音画时长差')
    ff('-i',tmp,'-f','null','-')
    tmp.rename(out)
    return d
def scope(product,platform):
    return ROOT/hashlib.sha256(json.dumps([product,platform]).encode()).hexdigest()[:12]


def import_h3_workflow(path):
    graph=read(path)
    if not isinstance(graph,dict) or not isinstance(graph.get('nodes'),list):
        raise ValueError('请选择 ComfyUI 编辑器导出的工作流 JSON。')
    nodes={n['id']:n for n in graph['nodes']}
    links={link[0]:link for link in graph['links']}
    conditioning=[n for n in nodes.values() if n['type']=='MiniMaxH3AudioConditioningT8' and n.get('mode',0)==0]
    if not conditioning:
        raise ValueError('未找到启用的 H3 T8 条件节点。')
    fields=[('ref_images.ref_image_0','LoadImage','image'),
            ('ref_images.ref_image_1','LoadImage','image'),('prompt','CR Prompt Text','prompt')]
    bindings=[]
    for slot,node_type,field in fields:
        origins=set()
        for condition in conditioning:
            inputs={item['name']:item.get('link') for item in condition['inputs']}
            connection=links.get(inputs.get(slot))
            if connection is None:
                raise ValueError(f'H3 条件节点缺少 {slot} 连线。')
            origins.add(connection[1])
        if len(origins)!=1:
            raise ValueError(f'采样阶段未共用同一个 {slot} 输入。')
        node=nodes[origins.pop()]
        if node['type']!=node_type or node.get('mode',0)!=0:
            raise ValueError(f'节点 {node["id"]} 需要启用并使用 {node_type}。')
        bindings.append(f'{node["id"]}:{field}')
    outputs=[str(n['id']) for n in nodes.values()
             if n['type']=='VHS_VideoCombine' and n.get('mode',0)==0
             and isinstance(n.get('widgets_values'),dict)
             and n['widgets_values'].get('save_output')
             and n['widgets_values'].get('format','').endswith('-mp4')]
    if len(outputs)!=1:
        raise ValueError('工作流需有一个启用且保存到磁盘的 MP4 输出节点。')
    return (*bindings,outputs[0])

def approve_for_long_video(batch, clip):
    import file_lock as fcntl
    lock=HOME/"长片合并.lock"
    with lock.open("a") as stream:
        fcntl.flock(stream,fcntl.LOCK_EX)
        return _approve_for_long_video(batch,clip)

def _approve_for_long_video(batch, clip):
    info=read(batch/'记录.json')
    if not info.get('产品') or not info.get('平台'):
        raise ValueError('此批次缺少产品或平台。请从工作站生成正式参考包。')
    clip=clip.resolve()
    if clip.parent!=(batch/CLIP).resolve():
        raise ValueError('请选择该批次「03_H3生成视频」里的原片。')
    duration,audio=probe(clip)
    if not .95<=duration<=30.05:
        raise ValueError('长片收录 1–30 秒的成片，单条原视频始终保留。')
    from delivery import settings
    config=settings(HOME)
    group=(Path(config['保存目录']).expanduser()/'合并长片'/scope(info['产品'],info['平台']).name if config.get('保存目录') else scope(info['产品'],info['平台'])/'长片')
    originals=group/'已通过片段'
    originals.mkdir(parents=True,exist_ok=True)
    ledger=group/'入选记录.json'
    state=read(ledger) if ledger.exists() else {'待拼接':[],'已导出':[]}
    waiting=state['待拼接']
    checksum=digest(clip)
    previous=next((film for film in state['已导出'] if checksum in film['sha256']),None)
    if previous:
        return previous['成片秒数'],Path(previous['成片'])
    def store():
        temp=ledger.with_suffix('.tmp')
        save(temp,state)
        temp.replace(ledger)
    if not any(row['sha256']==checksum for row in waiting):
        copy=originals/(checksum+clip.suffix.lower())
        shutil.copyfile(clip,copy)
        waiting.append({'file':copy.name,'source':str(clip),'sha256':checksum,'seconds':duration})
        store()
    total=0
    for count,row in enumerate(waiting,1):
        total+=row['seconds']
        if total>=120:
            break
    if total<120:
        return total,None
    selected=waiting[:count]
    output=group/MIX/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    output.mkdir(parents=True)
    sample=output/'画幅.jpg'
    frame(originals/selected[0]['file'],.2,sample)
    with Image.open(sample) as first:
        size=first.size
    result=output/'成片.mp4'
    actual=join([originals/item['file'] for item in selected],result,size)
    state['已导出'].append({'成片':str(result),'成片秒数':actual,'sha256':[item['sha256'] for item in selected],'原片顺序':selected})
    state['待拼接']=waiting[count:]
    store()
    return actual,result

def confirm(folder,keys):
    data=read(folder/'记录.json')
    p=folder.parent/'已确认规则.json'
    rules=read(p) if p.exists() else {}
    for k in keys:
        if k in data['建议规则']:
            rules[k]=dict(round=folder.name,text=RULE[k])
    save(p,rules)

def locked_prompt(template, original, replacement):
    if not original or template.count(original) != 1:
        raise ValueError('原口播必须在最佳提示词中完整出现一次。')
    if not replacement.strip():
        raise ValueError('请输入新口播。')
    return template.replace(original, replacement, 1)


def load_fixed_prompt(parent):
    config = parent/'固定模板.json'
    if not config.is_file():
        return None
    data = read(config)
    template = (parent/data['提示词']).read_text(encoding='utf-8')
    if hashlib.sha256(template.encode('utf-8')).hexdigest() != data['SHA256']:
        raise ValueError('固定提示词校验失败，请重新导入最佳模板。')
    return locked_prompt(template, data['原口播'], data['新口播'])


def run(product,platform,source,ref,views,clips,seconds=15,limit=2,threshold=50,old='',task='',log=print,long_video=False,export=True,on_batch=None):
    if not all([product,platform,source,ref]) or len(views) not in (1,3):
        raise ValueError('请填写产品、平台、来源，选 1 条对标和 1 张三视合图或 3 张单图。')
    if not (1<=seconds<=300 and limit>0 and 0<threshold<=100):
        raise ValueError('目标时长1–300秒，条数至少1，门槛1–100。')
    parent=scope(product,platform)
    fixed_prompt=load_fixed_prompt(parent)
    if fixed_prompt is not None:
        old=fixed_prompt
    folder=parent/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    pack=folder/PACK
    for name in [REF,PRODUCT,CLIP,MIX,PACK,'预览']:
        (folder/name).mkdir(parents=True)
    rulefile=parent/'已确认规则.json'
    rules=read(rulefile) if rulefile.exists() else {}
    info={'产品':product,'平台':platform,'来源及许可':source,'补生成额度':0,'手记任务ID':task,'本轮输入提示词':old,
          '已应用规则':rules,'目标秒':seconds,'门槛':threshold,'选片上限':limit,'原片':{},'图片映射':[],'候选':[]}
    def store(path,kind,i):
        path=Path(path)
        copy=folder/kind/(f'{i:02}'+path.suffix.lower())
        shutil.copyfile(path,copy)
        info['原片'][copy.relative_to(folder).as_posix()]={'文件名':path.name,'sha256':digest(copy)}
        return copy
    ref=store(ref,REF,1)
    pics=[store(p,PRODUCT,i) for i,p in enumerate(views,1)]
    movies=[store(p,CLIP,i) for i,p in enumerate(clips,1)]
    save(folder/'记录.json',info)
    if on_batch:
        on_batch(folder)
    log('分析对标切镜，准备参考图…')
    length,_=probe(ref)
    if not 1<=length<=300: raise ValueError('对标长度需为 1–300 秒')
    net=Vision()
    def label(path,origin):
        i=len(info['图片映射'])+1
        p=pack/f'Picture_{i:03}.png'
        with Image.open(path) as im:
            img=ImageOps.exif_transpose(im).convert('RGB')
            img.save(p)
        info['图片映射'].append([f'<Picture {i}>',p.name,origin])
        return net.encode(img)
    products=np.stack([label(p,'产品 '+p.name) for p in pics])
    reference_frames,cuts=scan(ref,length)
    shots=[]
    for i,(a,b) in enumerate(cuts,1):
        p=folder/'预览'/f'ref_{i}.jpg'
        reference_frame(ref,(a+b)/2,p)
        v=label(p,f'对标 {a:.2f}–{b:.2f} 秒，中点帧')
        shots.append((a/length*seconds,b/length*seconds,v))
    save(pack/'图序.json',info['图片映射'])
    log('正在制作对标 12 宫格…')
    from studio_extensions import action_grid
    selection_file=parent/'重点动作区间.json'
    if not selection_file.is_file():
        selection_file=parent/'剪菜区间.json'
    selection=read(selection_file) if selection_file.is_file() else {}
    ranges=selection.get('区间',[]) if selection.get('视频SHA256')==digest(ref) else []
    grid_parts,method=action_grid(reference_frames,cuts,length,ranges)
    info['宫格抽帧方式']=method
    info['重点动作区间']=ranges
    grid=Image.new('RGB',(1920,1080),'#15191e')
    grid_times=[]
    for i,(start,end) in enumerate(grid_parts):
        # Use actual frames even when short segments fall between source frames.
        at=max(0,min((start+end)/2,length-.1))
        still=folder/'预览'/f'grid_{i+1:02}.jpg'
        reference_frame(ref,at,still)
        with Image.open(still) as im:
            tile=ImageOps.contain(im,(480,360))
            grid.paste(tile,((i%4)*480+(480-tile.width)//2,(i//4)*360+(360-tile.height)//2))
        grid_times.append({'格':i+1,'视频秒':round(at,3)})
    grid.save(pack/'对标12宫格.jpg',quality=94)
    save(pack/'12宫格时间.json',grid_times)
    write(pack/'初版.txt',prompt(len(pics),shots,seconds,rules,[]))
    fixes=[]
    seen={digest(ref)}
    for index,path in enumerate(movies,1):
        log(f'计算候选 {index} / {len(movies)} 的分段相似度…')
        row=dict(id=index,name=Path(clips[index-1]).name,score=None,state='待复核',segments=[])
        info['候选'].append(row)
        sha=digest(path)
        if sha in seen:
            row['state']='重复文件'
            continue
        seen.add(sha)
        try:
            d,audio=probe(path)
            row['duration']=d
            if not 14.95<=d<=30.05:
                row['state']='超出 15–30 秒'
                continue
            frames,parts=scan(path,d)
            row['shots']=parts
            local=[]
            score=0
            for start,end in parts:
                edges=np.linspace(start,end,math.ceil((end-start)/2.5)+1)
                for a,b in zip(edges,edges[1:]):
                    mid=(a+b)/2
                    img=frames[min(len(frames)-1,int(mid*4))]
                    name=f'预览/{index}_{len(row["segments"])}.jpg'
                    frame(path,mid,folder/name)
                    with Image.open(folder/name) as still:
                        row['size']=still.size
                        v=net.encode(still.convert('RGB'))
                    j=next(j for j,(_,stop,_) in enumerate(shots) if mid/d*seconds<stop)
                    sim=products@v
                    p=max(0.,float(sim.max()))*100
                    r=max(0.,float(v@shots[j][2]))*100
                    issues=[]
                    if p<threshold: issues.append('产品匹配偏低')
                    if r<45: issues.append('对标画面差异大')
                    if img.mean()<5 or img.mean()>250: issues.append('疑似黑白空帧')
                    if not audio: issues.append('缺少音轨')
                    local.extend((a/d*seconds,b/d*seconds,k) for k in issues)
                    score+=(0.7*p+0.3*r)*(b-a)/d
                    row['segments'].append(dict(start=round(a,3),end=round(b,3),frame=name,view=int(sim.argmax())+1,
                        anchor=len(pics)+j+1,product=round(p,2),reference=round(r,2),issues=issues))
            row['score']=round(score,2)
            fixes.extend(local)
            if not local: row['state']='合格备选'
        except (RuntimeError,ValueError,OSError) as e:
            row['state']='读取失败 '+str(e)
    ranked=sorted((x for x in info['候选'] if x['state']=='合格备选'),key=lambda x:-x['score'])
    chosen=ranked[:limit] if export else []
    if long_video:
        chosen=[]
        total=0
        for row in ranked:
            chosen.append(row)
            total+=row['duration']
            if total>=120: break
        if total<120:
            chosen=[]
            info['长片待补秒数']=round(120-total,2)
            info['合格素材秒数']=round(total,2)
    for i,row in enumerate(chosen,1): row['state']=f'入选 {i}'
    info['顺序']=[r['id'] for r in chosen]
    info['建议规则']={k:RULE[k] for _,_,k in fixes if k not in rules}
    revised=prompt(len(pics),shots,seconds,rules,fixes)
    if old.strip():
        write(pack/'初版.txt',old)
        notes=[RULE[k] for k in rules if RULE[k] not in old]
        for i,(a,b,_) in enumerate(shots,1):
            for k in sorted({k for lo,hi,k in fixes if hi>a and lo<b}-set(rules)):
                note=f'From {stamp(a)} to {stamp(b)}: {RULE[k]}'
                if note not in old: notes.append(note)
        pos=old.find('overall_soundscape')
        if pos<0: pos=len(old)
        revised=old[:pos]+'\n'+'\n'.join(notes)+'\n\n'+old[pos:] if notes else old
    if fixed_prompt is not None:
        revised = fixed_prompt
        info['模板模式']='固定动作场景，仅替换口播'
        info['连续视频审核']='待观看完整视频；画面相似度仅作辅助'
    write(pack/'下一版.txt',revised)
    import difflib
    base=(pack/'初版.txt').read_text(encoding='utf-8')
    write(pack/'改动.txt','\n'.join(difflib.unified_diff(base.splitlines(),(pack/'下一版.txt').read_text(encoding='utf-8').splitlines(),lineterm='')) or '未新增规则')
    save(folder/'记录.json',info)
    if chosen:
        log('整条拼接与解码验证…')
        try:
            info['成片秒数']=round(join([movies[r['id']-1] for r in chosen],folder/MIX/'成片.mp4',chosen[0]['size']),2)
        except (RuntimeError,ValueError,OSError) as e: info['导出失败']=str(e)
    save(folder/'记录.json',info)
    report(folder,info)
    return folder


def review_runninghub_download(batch, log=print):
    task_file = batch/'RunningHub任务.json'
    if not task_file.is_file():
        return None
    task_id = str(read(task_file).get('taskId') or '')
    if not task_id.isdigit():
        return None
    clip = batch/CLIP/f'RunningHub_{task_id}.mp4'
    if not clip.is_file():
        return None

    review_file = batch/'RunningHub复核.json'
    if review_file.is_file():
        review = read(review_file)
        previous = batch.parent/review['复核批次']
        if review['任务ID'] == task_id and (previous/'报告.html').is_file():
            return previous

    info = read(batch/'记录.json')
    reference = [batch/path for path in info['原片'] if Path(path).parts[0] == REF]
    views = sorted(batch/path for path in info['原片'] if Path(path).parts[0] == PRODUCT)
    if len(reference) != 1 or len(views) not in (1, 3):
        raise ValueError('原批次缺少对标或产品图，无法自动复核。')

    # Use the configured prompt so correction notes preserve cloud image numbering.
    local_config = batch/'runninghub.local.json'
    prompt = ''
    if local_config.is_file():
        for binding in read(local_config).get('inputs', []):
            name = binding.get('textFile')
            if not name or 'prompt' not in binding.get('fieldName', '').lower():
                continue
            path = (batch/name).resolve()
            if path.is_relative_to(batch.resolve()) and path.is_file():
                prompt = path.read_text(encoding='utf-8-sig')
                break

    log(f'正在本机复核 RunningHub 任务 {task_id}…')
    result = run(info['产品'], info['平台'], info['来源及许可'], reference[0], views,
                 [clip], seconds=info['目标秒'], threshold=info['门槛'],
                 old=prompt, task=task_id, log=log, export=False)
    temp = review_file.with_suffix('.tmp')
    save(temp, {'任务ID':task_id, '复核批次':result.name})
    temp.replace(review_file)
    return result


def log_runninghub_review(batch, log):
    try:
        from video_comparison import build
        info=read(batch/'记录.json')
        refs=[batch/name for name in info['原片'] if Path(name).parts[0]==REF]
        task=read(batch/'RunningHub任务.json')['taskId']
        generated=batch/CLIP/f'RunningHub_{task}.mp4'
        if refs and generated.is_file():
            build(batch,refs[0],generated)
        log('原片与生成片对比页面已保存。')
    except (ValueError,OSError,KeyError) as error:
        log('对比页面准备失败：'+str(error))
    try:
        result = review_runninghub_download(batch, log)
        if result:
            log(f'本机复核报告：{result/"报告.html"}')
            if refs and generated.is_file():
                build(batch,refs[0],generated)
    except (RuntimeError, ValueError, OSError, KeyError) as error:
        log(f'生成原片已保存，本机复核失败：{error}')


def watch_reference_folder(folder,product,platform,views,seconds,stop,log,cloud=None,downloads=False):
    """Wait for each file to settle, then build one reference package per unique video."""
    group=scope(product,platform)
    group.mkdir(parents=True,exist_ok=True)
    seen=set()
    for path in group.glob('*/记录.json'):
        try:
            seen.add(read(path).get('批量来源SHA256'))
        except (ValueError,OSError):
            continue
    snapshots={}
    attempted=set()
    submissions=0
    next_query=0
    pending={}
    if cloud:
        for record in group.glob('*/RunningHub任务.json'):
            batch=record.parent
            if not any((batch/CLIP).glob('RunningHub_*.mp4')):
                try:
                    if read(record).get('taskId'):
                        pending[batch]=cloud[1]
                except (OSError,ValueError):
                    continue
    def cloud_request(mode,batch,key,config=None):
        args=[sys.executable,'-EsB','-X','utf8',str(HOME/'runninghub.py'),mode,str(batch),'--wait','0']
        if config:
            args+=['--config',str(config)]
        return subprocess.run(args,env={**os.environ,'RUNNINGHUB_API_KEY':key},
                              capture_output=True,encoding='utf-8',errors='replace')
    while not stop.is_set():
        if pending and time.monotonic()>=next_query:
            next_query=time.monotonic()+15
            for batch,key in list(pending.items()):
                if stop.is_set():
                    break
                result=cloud_request('resume',batch,key)
                if any((batch/CLIP).glob('RunningHub_*.mp4')):
                    pending.pop(batch)
                    log('已下载成片 '+batch.name)
                    log_runninghub_review(batch,log)
                elif result.returncode and 'RunningHub 返回错误码' in result.stderr:
                    pending.pop(batch)
                    log('云端任务未完成：'+result.stderr.strip())
        candidates=folder.glob(f'*/{REF}/*') if downloads else folder.iterdir()
        for source in sorted(candidates):
            if stop.is_set():
                break
            if not source.is_file() or source.suffix.lower() not in ('.mp4','.mov','.mkv','.webm'):
                continue
            state=source.stat()
            signature=(state.st_size,state.st_mtime_ns)
            if snapshots.get(source)!=signature:
                snapshots[source]=signature
                continue
            try:
                checksum=digest(source)
                if checksum in seen or checksum in attempted:
                    continue
                attempted.add(checksum)
                log('处理 '+source.name)
                metadata=source.parent/'来源.json'
                if downloads and not metadata.is_file():
                    attempted.discard(checksum)
                    continue
                origin=read(metadata).get('来源',source.name) if downloads else source.name
                batch=run(product,platform,f'自动队列 · {origin}',source,views,[],seconds=seconds,log=log)
                record=batch/'记录.json'
                info=read(record)
                info['批量来源SHA256']=checksum
                save(record,info)
                seen.add(checksum)
                if cloud and submissions<cloud[2]:
                    config,key,limit=cloud
                    local=batch/'runninghub.local.json'
                    pack=batch/PACK
                    original=(pack/'初版.txt').read_text('utf8')
                    # Translate segmented still-image references to the uploaded contact sheet.
                    import re
                    text='\n'.join(line for line in original.splitlines() if not line.startswith('<Picture '))
                    text=re.sub(r'<Picture (?:[2-9]|[1-9][0-9]+)>','<Picture 2>',text)
                    text=text.replace('summary:', '<Picture 2> is a chronological 12-frame storyboard. Read left to right, top to bottom. Use its framing and lighting only. Render full-screen shots without panels, watermarks, text, or competing products.\n\nsummary:',1)
                    if info.get('模板模式'):
                        text = original
                    write(pack/'自动提交提示词.txt',text)
                    save(local,config)
                    submissions+=1
                    result=cloud_request('submit',batch,key,local)
                    if result.returncode:
                        log('云端提交失败，停止本轮云端队列。'+result.stderr.strip())
                        cloud=None
                    else:
                        if not any((batch/CLIP).glob('RunningHub_*.mp4')):
                            pending[batch]=key
                        else:
                            log_runninghub_review(batch,log)
                        log(result.stdout.strip().splitlines()[-1])
                else:
                    log('参考包已保存 '+batch.name)
            except (RuntimeError,ValueError,OSError) as error:
                log(f'{source.name} 处理失败：{error}')
        stop.wait(2)

def report(folder,data):
    shutil.copyfile(HOME/'studio-art.png',folder/'studio-art.png')
    esc=html.escape
    rows=data['候选']
    order=data['顺序']
    parts=['''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>H3 · 镜头复核</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#0a1510;color:#effaf3;font:15px/1.65 "Segoe UI","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
main,nav{max-width:1100px;margin:auto;padding:0 24px}main{padding-bottom:50px}
header{background:linear-gradient(115deg,#10271f,#163d34 62%,#17332b);margin-bottom:24px}nav,.flex,summary,.line{display:flex;align-items:center;gap:12px}
nav{border-bottom:1px solid #345f50;justify-content:space-between;min-height:142px}.art{width:34%;height:auto;flex:none;background:transparent;cursor:auto}
nav b{color:#93f4aa}nav i{color:#86868b}nav time{margin-left:14px;color:#b1c8bc;font-size:13px}
nav h1{margin-top:10px}
h1,h2,p{margin:0}h1{font-size:34px;line-height:1.18;letter-spacing:-.6px}h2{font-size:19px}
.intro{padding:20px 0}.intro p{margin-top:5px}
p,figcaption,.dim{color:#b1c8bc;font-size:14px}
section,details{background:#10271f;border:1px solid #294f40;border-radius:20px;min-width:0;box-shadow:0 4px 18px #effaf307}
.grid{display:grid;grid-template-columns:32% minmax(0,1fr);gap:18px;align-items:start}
.player{background:#10271f;color:#effaf3;overflow:hidden}.player h2,.player p{padding:14px 20px}.player p{color:#b1c8bc}
video{display:block;width:100%;height:314px;background:#030c10}
.review,.files,.notice{padding:20px 24px}.review h2,.files h2{margin-bottom:9px}
.files,.notice{margin:16px 0}.files .flex{flex-wrap:wrap;gap:8px;margin-bottom:12px}
a{color:#a7f4cf;text-decoration:none}.files a,.pill{font-size:14px;background:#1c4237;color:#a7f4cf;border-radius:8px;padding:5px 11px}
.files a:hover{background:#285443}a:focus-visible,summary:focus-visible{outline:3px solid #93f4aa}
.list{padding:12px 0;border-top:1px solid #293953;margin-top:7px}
.line{font-weight:600;flex-wrap:wrap;gap:8px}.file{flex:1;min-width:80px}.num{color:#b1c8bc;font-size:14px}
.score{font-size:20px;letter-spacing:-.6px}.flag{font-size:13px;border-radius:20px;padding:3px 12px;background:#293953;color:#d9e1f4}
.ok{background:#143c38;color:#86edcb}.bad{background:#482d36;color:#ffc09b}
.track{display:flex;gap:3px;margin:7px 0 3px}
.track a{background:#52cdb9;height:12px;border-radius:3px}.track .warn{background:repeating-linear-gradient(135deg,#d25c35 0 6px,#ff9e6c 6px 10px)}
.track a:hover{outline:2px solid #effaf3}.ticks{display:flex;justify-content:space-between;color:#b1c8bc;font-size:12px}
.key{color:#86edcb}.alert{color:#ffc09b}.subtitle{margin:24px 0 12px}
details{margin:10px 0;overflow:hidden}summary{padding:16px 22px;cursor:pointer;list-style:none}
summary::after{content:'＋';color:#93f4aa;font-size:20px}details[open] summary::after{content:'−'}summary:hover{background:#1a382d}
article{margin:0 20px 16px;border:1px solid #30405f;border-radius:12px;overflow:hidden;scroll-margin-top:16px}
article:target{outline:3px solid #93f4aa}
article .line{padding:9px 14px;background:#1a382d}article .bad{background:#482d36}
.frames{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;padding:12px}
figure{margin:0;text-align:center}img{display:block;width:100%;height:220px;object-fit:contain;background:#0a1510;border-radius:8px;cursor:zoom-in}
figcaption{margin-top:5px}figcaption b{color:#effaf3}.note{padding:0 22px 18px}
@media(prefers-reduced-motion:no-preference){
main{animation:arrive .24s ease-out both}
@keyframes arrive{from{opacity:.65;transform:translateY(6px)}to{opacity:1;transform:translateY(0)}}
.files a,summary{transition:background-color .16s ease}
}
@media(max-width:720px){.grid{grid-template-columns:1fr}nav,main{padding-inline:14px}nav time{font-size:11px}nav{font-size:15px;flex-direction:column;align-items:start;gap:0}.intro{padding:18px 0 6px}.art{width:100%;max-height:136px;align-self:center}h1{font-size:24px}.review,.files{padding:16px}video{height:270px}summary{padding:13px}.frames{gap:4px;padding:6px}article{margin:0 9px 12px}img{height:145px}figcaption{font-size:12px}figcaption b{display:block}}
</style>''']
    date=datetime.strptime(folder.name[:15],'%Y%m%d-%H%M%S').strftime('%Y.%m.%d　%H:%M') if folder.name[:8].isdigit() else ''
    parts.append(f'<header><nav><div class="intro"><b>H3　<i>/</i>　镜头复核</b><time>{date}</time><h1>{esc(data["产品"])}</h1><p>{esc(data["平台"])}　/　{esc(data["来源及许可"])}</p></div><img class="art" alt="" src="studio-art.png"></nav></header><main>')
    exported=order and '导出失败' not in data
    if exported:
        duration=data.get('成片秒数')
        duration_label=f' · {duration:g} 秒' if duration is not None else ''
        poster=next(r for r in rows if r['id']==order[0])['segments'][0]['frame']
        parts.append(f'<div class="grid"><section class="player"><h2>成片预览{duration_label}</h2><video controls preload="metadata" poster="{poster}" src="{MIX}/成片.mp4"></video><p>播放顺序　{" → ".join(f"{i:02}" for i in order)}</p></section>')
    elif '长片待补秒数' in data:
        parts.append(f'<section class="notice bad">合格素材共 {data["合格素材秒数"]:g} 秒。再导入至少 {data["长片待补秒数"]:g} 秒合格素材，即可达到长片的 120 秒起点。</section>')
    elif '导出失败' in data:
        parts.append('<section class="notice bad">导出失败　'+esc(data['导出失败'])+'</section>')
    elif rows:
        parts.append('<section class="notice bad">本轮没有入选视频，未导出成片。</section>')
    else:
        parts.append('<section class="notice ok">参考包已就绪，本轮未导入候选视频。</section>')
    def headline(row):
        state=row['state'].split(' ',1)[0] if row['state'].startswith('读取失败') else row['state']
        tone='ok' if state.startswith('入选') else '' if state=='合格备选' else 'bad'
        score='—' if row['score'] is None else f'{row["score"]:.2f}'
        return f'<span class="num">{row["id"]:02}</span><span class="file">{esc(row["name"])}</span><b class="score">{score}</b><span class="flag {tone}">{esc(state)}</span>'
    parts.append('<p>'+esc(data.get('宫格抽帧方式','按镜头抽样'))+'</p>')
    if rows:
        parts.append(f'<section class="review"><h2>候选评分　<span class="pill">{len(order)} / {len(rows)} 条入选</span></h2><p><span class="key">■ 抽样通过</span>　<span class="alert">▨ 待复核</span>　点击色块查看该段对比图</p>')
    for row in rows:
        parts.append('<div class="list"><div class="line">'+headline(row)+'</div><div class="track">')
        for j,seg in enumerate(row['segments']):
            tip=f'{seg["start"]:g}–{seg["end"]:g} 秒　{"、".join(seg["issues"]) or "抽样通过"}'
            parts.append(f'<a href="#s{row["id"]}-{j}" title="{tip}" aria-label="{tip}" class="{"warn" if seg["issues"] else ""}" style="flex:{seg["end"]-seg["start"]}" onclick="document.getElementById(this.hash.slice(1)).parentElement.open=true"></a>')
        parts.append('</div>')
        if row['segments']:
            bad=[s for s in row['segments'] if s['issues']]
            info=f'{len(bad)} 段待复核' if bad else '抽样通过'
            parts.append(f'<div class="ticks"><span>0 秒</span><b class="{"alert" if bad else "key"}">{info}</b><span>{row["segments"][-1]["end"]:g} 秒</span></div>')
        parts.append('</div>')
    if rows:parts.append('</section>')
    if exported:parts.append('</div>')
    grid_links=(f'<a href="{PACK}/对标12宫格.jpg">对标 12 宫格</a><a href="{PACK}/12宫格时间.json">宫格时间</a>'
                if (folder/PACK/'对标12宫格.jpg').is_file() else '')
    parts.append(f'<section class="files"><h2>H3 参考包</h2><div class="flex"><a href="{PACK}/初版.txt">初版提示词</a><a href="{PACK}/下一版.txt">下一版提示词</a><a href="{PACK}/改动.txt">查看改动</a><a href="{PACK}/图序.json">图片顺序</a>{grid_links}<a href="记录.json">完整记录</a></div><p>已沿用　{"、".join(data["已应用规则"]) or "无"}<br>待确认　{"、".join(data["建议规则"]) or "无"}</p></section>')
    parts.append('<p>'+esc(data.get('宫格抽帧方式','按镜头抽样'))+'</p>')
    if rows:
        parts.append(f'<h2 class="subtitle">逐段核对</h2><p>DINOv2 相似度按时长加权，产品占 70%，对标占 30%。任一抽样低于产品 {data["门槛"]} 分或对标 45 分、疑似空帧或缺音轨，整条待复核。各段只看中点，背景、遮挡和角度会影响分数。分数不代表准确率。点击图片可放大。</p>')
    for row in rows:
        parts.append('<details><summary class="line">'+headline(row)+'</summary>')
        if row['score'] is None:parts.append('<p class="note">'+esc(row['state'])+'</p>')
        for j,seg in enumerate(row['segments']):
            issue='、'.join(seg['issues'])
            parts.append(f'<article id="s{row["id"]}-{j}"><div class="line {"bad" if issue else ""}">{seg["start"]:.2f} – {seg["end"]:.2f} 秒　{issue or "抽样通过"}</div><div class="frames">')
            for path,title in [(seg['frame'],'候选中点'),(f'{PACK}/Picture_{seg["view"]:03}.png',f'最相近的产品图 <b>{seg["product"]:.2f}</b>'),(f'{PACK}/Picture_{seg["anchor"]:03}.png',f'对标镜头 <b>{seg["reference"]:.2f}</b>')]:
                parts.append(f'<figure><a href="{path}"><img alt="{title.split()[0]}" loading="lazy" src="{path}"></a><figcaption>{title}</figcaption></figure>')
            parts.append('</div></article>')
        parts.append('</details>')
    write(folder/'报告.html',''.join(parts)+'</main></html>')

def demo():
    d=HOME/'demo'
    return ['双铃闹钟（测试）','离线演示','本项目自制图形与测试音',d/'ref.mp4',sorted(d.glob('*.png')), [d/(k+'.mp4') for k in 'ABC']]

def gui():
    from platform_support import ensure_config
    ensure_config(HOME)
    import tkinter as tk
    from tkinter import ttk, filedialog as fd, messagebox as mb, simpledialog
    win=tk.Tk()
    win.title('小顽意')
    win.tk.call('tk','appname','小顽意')
    from mac_app_icon import apply
    apply(HOME/'app-icon.png')
    ink,muted,cyan,pale,base,line='#143d30','#527466','#237b53','#e4f3ea','#edf7f0','#bdd8c8'
    win.configure(bg=base)
    style=ttk.Style(win)
    style.theme_use('clam')
    style.configure('TScrollbar',arrowsize=0,width=9,borderwidth=0,troughcolor='#10271f',background='#406756',lightcolor='#406756',darkcolor='#406756')
    style.map('TScrollbar',background=[('active','#83f4a0')])

    def font(size,b=False): return ('PingFang SC' if sys.platform=='darwin' else 'Microsoft YaHei UI',-size,'bold' if b else 'normal')
    from PIL import ImageDraw, ImageTk
    button_images=[]
    def button_background(color):
        from PIL import ImageColor
        image=Image.new('RGBA',(64,64));mask=Image.new('L',(64,64));ImageDraw.Draw(mask).rounded_rectangle((0,0,63,63),radius=17,fill=255)
        rgb=ImageColor.getrgb(color);draw=ImageDraw.Draw(image)
        for y in range(64):
            lift=18*(1-y/63)
            draw.line((0,y,63,y),fill=tuple(min(255,int(c+lift)) for c in rgb)+(255,))
        image.putalpha(mask);draw=ImageDraw.Draw(image)
        draw.rounded_rectangle((.5,.5,62,62),radius=17,outline=(202,255,228,65),width=1)
        photo=ImageTk.PhotoImage(image);button_images.append(photo);return photo
    for key,bg,fg,hover in [('Go','#9de87b','#14341e','#b5f493'),('Soft',pale,ink,'#d0ead9'),('Plain',base,muted,'#e0f0e6'),('Dark','#dceee2',ink,'#cce7d5')]:
        s=key+'.TButton'
        border=key+'.surface'
        style.element_create(border,'image',button_background(bg),
                             ('disabled',button_background(line)),
                             ('active',button_background(hover)),border=20,padding=0,sticky='nsew')
        style.layout(s,[(border,{'sticky':'nsew','children':[
            ('Button.focus',{'sticky':'nsew','children':[
                ('Button.padding',{'sticky':'nsew','children':[('Button.label',{'sticky':'nsew'})]})]})]})])
        style.configure(s,background='#e7f3eb' if key=='Dark' else base,foreground=fg,font=font(14,True),padding=(16,7 if key=='Dark' else 10),borderwidth=0,focuscolor=fg)
        style.map(s,foreground=[('disabled',muted)])
    style.configure('TEntry',padding=6,fieldbackground=base,insertcolor=ink,selectbackground='#2e6859',selectforeground='white',foreground=ink,bordercolor=line,lightcolor=base,darkcolor=base)
    style.map('TEntry',bordercolor=[('focus',cyan)])
    style.configure('TCheckbutton',background=base,foreground=ink,indicatorbackground=cyan,indicatorforeground=base,font=font(14))
    style.map('TCheckbutton',background=[('active',base)])
    def panel(parent,bg='#f2faf5',**kw):return tk.Frame(parent,bg=bg,**kw)
    def rounded_panel(parent,radius=22,fill='#f2faf5',**padding):
        shell=panel(parent,parent['bg'])
        surface=tk.Canvas(shell,highlightthickness=0,bg=shell['bg'])
        surface.place(relwidth=1,relheight=1)
        content=panel(shell,fill,**padding)
        content.pack(fill='both',expand=True,padx=12,pady=12)
        def draw(event):
            from PIL import ImageColor,ImageFilter
            w,h=max(1,event.width),max(1,event.height)
            image=Image.new('RGB',(w,h));pixels=np.zeros((h,w,3),dtype=np.uint8)
            top=np.array(ImageColor.getrgb('#f9fffb'));bottom=np.array(ImageColor.getrgb('#e2f1e7'))
            for y in range(h):pixels[y,:,:]=top*(1-y/max(1,h-1))+bottom*y/max(1,h-1)
            image=Image.fromarray(pixels).convert('RGBA')
            glow=Image.new('RGBA',(w,h));gd=ImageDraw.Draw(glow)
            gd.ellipse((-w*.1,-h*.65,w*.65,h*.65),fill=(175,238,197,55));glow=glow.filter(ImageFilter.GaussianBlur(45));image=Image.alpha_composite(image,glow)
            dust=ImageDraw.Draw(image)
            for index in range(36):
                px=(index*137+43)%w;py=(index*71+19)%h
                dust.ellipse((px,py,px+2,py+2),fill=(108,179,139,65))
            mask=Image.new('L',(w,h));ImageDraw.Draw(mask).rounded_rectangle((1,1,w-2,h-2),radius=radius,fill=255);image.putalpha(mask)
            ImageDraw.Draw(image).rounded_rectangle((1,1,w-2,h-2),radius=radius,outline=(255,255,255,240),width=1)
            surface.glass_image=ImageTk.PhotoImage(image)
            surface.delete('shape');surface.create_image(0,0,anchor='nw',image=surface.glass_image,tags='shape')
        surface.bind('<Configure>',draw)
        return shell,content
    def label(parent,text,size=14,color=ink,bold=False):
        return tk.Label(parent,text=text,font=font(size,bold),bg=parent['bg'],fg=color,anchor='w',padx=0,pady=0)
    actions=[]
    def button(parent,text,fn,kind='Soft',width=0):
        # Native flat rounded assets are drawn onto the actual parent color, removing rectangular backplates.
        name=f'Local{len(actions)}.'+kind+'.TButton'
        style.configure(name,background=parent['bg'],borderwidth=0,relief='flat')
        b=ttk.Button(parent,text=text,command=fn,style=name,cursor='hand2',width=width)
        actions.append(b)
        return b
    particles=tk.Canvas(win,bg=base,highlightthickness=0,height=54)
    particles.place(x=0,y=0,relwidth=1,relheight=1)
    win.tk.call('lower',str(particles))
    from particle_motion import Field
    particle_field=Field(210)
    def pointer_motion(event):
        particle_field.move(event.x_root-win.winfo_rootx(),event.y_root-win.winfo_rooty(),time.monotonic())
    win.bind('<Motion>',pointer_motion,add='+')
    particle_layers=[particles]
    def install_particle_layers(parent):
        for child in list(parent.winfo_children()):
            if isinstance(child,tk.Frame):
                # Background-only canvas below all controls; never an input-blocking overlay.
                layer=tk.Canvas(child,bg=child.cget('bg'),highlightthickness=0,borderwidth=0)
                layer.place(x=0,y=0,relwidth=1,relheight=1)
                child.tk.call('lower',str(layer))
                particle_layers.append(layer)
            install_particle_layers(child)
    def draw_particles():
        ww=max(1,win.winfo_width());hh=max(1,win.winfo_height())
        if not (0<=win.winfo_pointerx()-win.winfo_rootx()<ww and 0<=win.winfo_pointery()-win.winfo_rooty()<hh):
            particle_field.pointer=None
        locations=particle_field.step(ww,hh,time.monotonic())
        links=[]
        for i,(px,py,r) in enumerate(locations):
            neighbors=0
            for qx,qy,_ in locations[i+1:]:
                if (px-qx)**2+(py-qy)**2<52**2:
                    links.append((px,py,qx,qy));neighbors+=1
                    if neighbors>=2:break
        for canvas in particle_layers:
            if not canvas.winfo_exists() or not canvas.winfo_ismapped():continue
            canvas.delete('dust')
            dx=canvas.winfo_rootx()-win.winfo_rootx();dy=canvas.winfo_rooty()-win.winfo_rooty()
            w,h=canvas.winfo_width(),canvas.winfo_height()
            for px,py,r in locations:
                x,y=px-dx,py-dy
                if -4<=x<=w+4 and -4<=y<=h+4:
                    canvas.create_oval(x-r,y-r,x+r,y+r,fill='#77b692',outline='',tags='dust')
            for px,py,qx,qy in links:
                if 0<=px-dx<=w and 0<=py-dy<=h:
                    canvas.create_line(px-dx,py-dy,qx-dx,qy-dy,fill='#d1e7d9',tags='dust')
        win.after(45,draw_particles)
    head=panel(win,base,padx=0,pady=0)
    head.pack(fill='x',padx=30,pady=(26,0))
    brand=panel(head,base)
    brand.pack(side='left')
    label(brand,'小顽意',30,ink,True).pack(anchor='w')
    label(brand,'让好产品，自然出镜',12,muted).pack(anchor='w',pady=(5,0))
    utility=panel(head,base)
    utility.pack(side='right',anchor='center')
    style.configure('TNotebook',background=base,borderwidth=0)
    style.configure('TNotebook.Tab',background=pale,foreground=muted,font=font(14,True),padding=(20,10))
    style.map('TNotebook.Tab',background=[('selected','#dceee2')],foreground=[('selected',ink)])
    notebook=ttk.Notebook(win)
    notebook.pack(fill='both',expand=True,padx=24,pady=(20,24))
    viewport=panel(notebook,base)
    notebook.add(viewport,text='自动制作')
    page_canvas=tk.Canvas(viewport,bg=base,highlightthickness=0)
    page_scroll=ttk.Scrollbar(viewport,orient='vertical',command=page_canvas.yview)
    page_scroll.pack(side='right',fill='y');page_canvas.pack(fill='both',expand=True)
    page_canvas.configure(yscrollcommand=page_scroll.set)
    main=panel(page_canvas,base,padx=20,pady=20)
    page_window=page_canvas.create_window((0,0),window=main,anchor='nw')
    def size_page(event=None):
        width=max(1060,page_canvas.winfo_width())
        page_canvas.itemconfigure(page_window,width=width,height=max(main.winfo_reqheight(),page_canvas.winfo_height()))
        page_canvas.configure(scrollregion=page_canvas.bbox('all'))
    page_canvas.bind('<Configure>',size_page)
    main.bind('<Configure>',lambda event:page_canvas.configure(scrollregion=page_canvas.bbox('all')))
    page_xscroll=ttk.Scrollbar(viewport,orient='horizontal',command=page_canvas.xview)
    page_xscroll.pack(side='bottom',fill='x');page_canvas.configure(xscrollcommand=page_xscroll.set)
    def page_wheel(event):
        if event.delta:page_canvas.yview_scroll(-1 if event.delta>0 else 1,'units')
    win.bind('<MouseWheel>',page_wheel,add='+')
    advanced=panel(notebook,base)
    label(main,'创作工作台',24,ink,True).pack(anchor='w')
    label(main,'01  准备素材     →     02  AI创作     →     03  检查与固定',12,muted).pack(anchor='w',pady=(8,0))
    inputs_shell,input_area=rounded_panel(main,padx=20,pady=20)
    inputs_shell.pack(fill='x',pady=(16,20))
    input_buttons=panel(input_area)
    input_buttons.pack(fill='x')
    input_hint=label(input_area,'设置本批生成条数后，点「一键创作」直接生成。使用当前产品图片、提示词和渠道。',13,muted)
    input_hint.pack(anchor='w',pady=(14,0))
    queue_heading=panel(main,base)
    queue_heading.pack(fill='x',pady=(0,12))
    label(queue_heading,'任务进度',20,ink,True).pack(side='left')
    controls=panel(queue_heading,base)
    controls.pack(side='right')
    style.configure('Queue.Treeview',background='#e2f1e7',fieldbackground='#e2f1e7',
                    foreground=ink,rowheight=52,font=font(13),borderwidth=0)
    style.configure('Queue.Treeview.Heading',background=pale,foreground=ink,font=font(12,True),padding=10)
    queue_area=panel(main,base)
    queue_area.pack(fill='both',expand=True)
    queue_area.rowconfigure(0,weight=1)
    queue_area.columnconfigure(0,weight=1)
    queue=ttk.Treeview(queue_area,columns=('video','generation','elapsed','deepseek'),show='headings',style='Queue.Treeview',height=5)
    for column,title,width in [('video','创作版本 / 素材',310),('generation','任务状态',180),('elapsed','任务用时',140),('deepseek','提示词优化',170)]:
        queue.heading(column,text=title)
        queue.column(column,width=width,minwidth=120,anchor='w')
    queue.tag_configure('even',background='#f6fbf7')
    queue.tag_configure('odd',background='#e2f1e7')
    style.map('Queue.Treeview',background=[('selected','#c2e9cf')],foreground=[('selected','#123e2c')])
    queue.grid(row=0,column=0,sticky='nsew')
    vertical_scroll=ttk.Scrollbar(queue_area,orient='vertical',command=queue.yview)
    # Mouse wheel / trackpad scroll replaces the visible vertical rail.
    horizontal_scroll=ttk.Scrollbar(queue_area,orient='horizontal',command=queue.xview)
    # Horizontal rail removed; columns remain resizable.
    queue.configure(yscrollcommand=vertical_scroll.set,xscrollcommand=horizontal_scroll.set)
    def queue_wheel(event):
        delta=event.delta
        if delta:queue.yview_scroll(-max(1,abs(int(delta/120))) if delta>0 else max(1,abs(int(delta/120))),'units')
        return 'break'
    queue.bind('<MouseWheel>',queue_wheel)
    queue.bind('<Button-4>',lambda event:queue.yview_scroll(-1,'units'))
    queue.bind('<Button-5>',lambda event:queue.yview_scroll(1,'units'))
    queue_paths={}
    def open_selected(event=None):
        selection=queue.selection()
        if not selection:
            return
        folder=queue_paths.get(selection[0])
        if folder:
            open_path(str(folder))
    queue.bind('<Double-1>',open_selected)
    footer_shell,footer_surface=rounded_panel(main,padx=14,pady=12)
    footer_shell.pack(fill='x',pady=(16,0))
    queue_footer=panel(footer_surface,footer_surface['bg'])
    queue_footer.pack(anchor='center')
    label(queue_footer,'双击任务查看该批次文件',12,muted).pack(side='left')
    summary=label(queue_footer,'',12,muted)
    summary.pack(side='right')
    cost_status=label(main,'费用记录读取中…',13,muted)
    cost_status.pack(anchor='w',pady=(12,0))
    def refresh_queue():
        wake=HOME/'唤醒窗口.signal'
        if wake.exists():
            wake.unlink(missing_ok=True)
            win.deiconify()
            win.lift()
            win.focus_force()
        try:
            config_file=HOME/'自动工作.local.json'
            config=read(config_file) if config_file.is_file() else {}
            root=Path(config.get('素材目录',str(HOME)))
            record=root/'自动队列.json'
            items=read(record) if record.is_file() else {}
            creative_file=root/'创作队列.json'
            if creative_file.is_file():items.update(read(creative_file))
            progress=[]
            for ident,row in items.items():
                if row.get('状态') not in ('已下载','已取消','处理失败','云端失败','云端已完成，后续已取消','云端任务不存在，后续已取消'):
                    progress.append(str(row.get('源文件',ident)).split(' · ')[0]+' · '+row.get('状态','')+' · '+str(row.get('DeepSeek状态','')))
                if row.get('错误') or row.get('DeepSeek错误'):
                    folder=Path(row.get('批次',''))
                    if folder.is_dir():
                        message='任务：'+ident+'\n状态：'+row.get('状态','')+'\n错误：'+str(row.get('错误') or row.get('DeepSeek错误'))+'\n批次：'+str(folder)+'\n说明：本报告不含API密钥。未确认提交结果时不要重复提交。'
                        (folder/'错误报告.txt').write_text(message,encoding='utf-8')
            live_progress.set('   |   '.join(progress) if progress else '暂无运行中任务 · 成片下载完成即停止计时')
            current=set()
            for identity,item in items.items():
                current.add(identity)
                folder=Path(item['批次'])
                if item.get('批次'):
                    queue_paths[identity]=folder
                metadata=folder/'记录.json'
                data=read(metadata) if metadata.is_file() else {}
                source=item.get('源文件') or data.get('来源及许可',folder.name)
                source=Path(source).name
                from task_timing import elapsed
                review_file=folder/'提示词验收.json'
                prompt_state=read(review_file).get('状态') if review_file.is_file() else item.get('DeepSeek状态','等待视频完成')
                timing=elapsed(item)
                generation='已完成' if timing=='已完成' else item.get('状态','等待处理')
                values=(source,generation,timing,prompt_state)
                if queue.exists(identity):
                    queue.item(identity,values=values)
                else:
                    queue.insert('',0,iid=identity,values=values,tags=('even' if len(current)%2==0 else 'odd',))
            for identity in queue.get_children():
                if identity not in current:
                    queue.delete(identity)
                    queue_paths.pop(identity,None)
            from costs import summary as cost_summary
            rates_file=HOME/'费用设置.local.json'
            rates=read(rates_file) if rates_file.is_file() else {}
            batches={Path(item['批次']) for item in items.values() if item.get('批次')}
            batches.update(path.parent for path in HOME.rglob('费用') if path.is_dir())
            cost=cost_summary(batches,rates)
            note='（估算，含待核对项目）' if cost['待核对'] else '（按配置单价估算）'
            rh_amount='待折算' if cost['RunningHub待核对'] and not cost['RunningHub元'] else f"¥{cost['RunningHub元']:.4f}"
            ds_amount='待核对' if cost['DeepSeek待核对'] and not cost['DeepSeek元'] else f"¥{cost['DeepSeek元']:.4f}"
            cost_status.config(text=f"RunningHub {cost['积分']} 积分 / {rh_amount}   ·   DeepSeek {cost['tokens']} 已记录 tokens / {ds_amount}   ·   豆包 {cost.get('豆包待核对',0)} 笔费用待控制台核对   ·   已知合计 ¥{cost['合计元']:.4f} {note}")
            used=sum(item.get('计费尝试',0) for item in items.values())
            summary.config(text=f"已提交 {used} 条   ·   同时 {config.get('同时任务数',1)} 条")
        except (OSError,ValueError,KeyError):
            summary.config(text='任务记录读取中…')
        win.after(1000,refresh_queue)
    win.after(0,refresh_queue)
    toolbar=panel(advanced,base)
    toolbar.pack(fill='x',padx=30,pady=(20,0))
    toolbar.columnconfigure(0,weight=1)
    toolbar.columnconfigure(1,weight=1)
    _,tools_left=rounded_panel(toolbar,padx=12,pady=10)
    left_shell=tools_left.master
    left_shell.grid(row=0,column=0,sticky='nsew',padx=(0,8))
    label(tools_left,'参考与文案',12,muted).pack(anchor='w',pady=(0,8))
    tools=panel(tools_left)
    tools.pack(fill='x')
    _,tools_right=rounded_panel(toolbar,padx=12,pady=10)
    right_shell=tools_right.master
    right_shell.grid(row=0,column=1,sticky='nsew',padx=(8,0))
    label(tools_right,'生成与成片',12,muted).pack(anchor='w',pady=(0,8))
    production=panel(tools_right)
    production.pack(fill='x')
    box=panel(advanced,base,padx=22,pady=14)
    box.pack(fill='both',expand=True,padx=22,pady=(12,22))
    for i,w in enumerate([4,6]):box.columnconfigure(i,weight=w,uniform='columns')
    box.rowconfigure(0,weight=1)
    def card(i,title):
        shell,c=rounded_panel(box,padx=17,pady=12)
        shell.grid(row=0,column=i,sticky='nsew',padx=(0,7) if i==0 else (7,0))
        c.columnconfigure(0,weight=1)
        titlebar=panel(c)
        titlebar.grid(row=0,sticky='ew',pady=(0,5))
        label(titlebar,title,19,'#216744',True).pack(side='left')
        for j in range(1,5):c.rowconfigure(j,weight=1,uniform='rows')
        return c
    left=card(0,'批次信息')
    right=card(1,'导入素材')
    fields=[]
    for i,t in enumerate(['产品名称或型号','目标平台','对标来源链接 · 选填','任务 ID   ·   选填，仅存档'],1):
        row=panel(left)
        row.grid(row=i,sticky='ew',pady=3)
        label(row,t,13,muted).pack(fill='x',pady=(0,4))
        v=tk.StringVar()
        fields.append(v)
        ttk.Entry(row,textvariable=v,width=24,font=font(14)).pack(fill='x')
    paths=[[] for _ in range(4)]
    names=[]
    def setfiles(i,files):
        paths[i]=list(map(Path,files))
        s=paths[i][0].name
        if len(s)>14:s=s[:9]+'…'+s[-4:]
        names[i].config(text=(f'{len(files)} 个 · ' if len(files)>1 else '')+s,fg=cyan)

    def upload_local_videos():
        if read(HOME/'自动工作.local.json').get('制作模式')=='视频图片AI创作':return creative_setup(False)
        form=tk.Toplevel(win)
        form.title('上传本地视频')
        form.configure(bg=base,padx=24,pady=24)
        label(form,'选择视频来源',20,ink,True).pack(anchor='w',pady=(0,16))
        def choose(folder):
            form.destroy()
            if folder:
                directory=fd.askdirectory(title='选择视频文件夹，将包含子文件夹里的视频',parent=win)
                if not directory:
                    return
                from studio_extensions import collect_video_files
                files=collect_video_files(directory)
            else:
                files=list(map(Path,fd.askopenfilenames(title='选择一个或多个视频',filetypes=[('视频','*.mp4 *.mov *.mkv *.webm *.m4v *.avi')],parent=win)))
            if not files:
                return mb.showinfo('上传视频','未找到视频文件。',parent=win)
            config_path=HOME/'自动工作.local.json'
            config=read(config_path) if config_path.is_file() else {}
            if not config.get('素材目录'):
                return mb.showerror('上传视频','请先设置自动工作目录。',parent=win)
            upload_button.configure(state='disabled')
            status.config(text=f'正在导入 {len(files)} 条视频…')
            def done(count,failed,first):
                upload_button.configure(state='normal')
                if first:
                    setfiles(0,[first])
                status.config(text=f'已入队 {count} 条，失败 {failed} 条。相同视频自动去重。')
                if count and (monitor_stop is None or monitor_stop.is_set()):
                    automatic_work()
            def work():
                from studio_extensions import enqueue_download
                count=failed=0
                first=None
                for index,source in enumerate(files,1):
                    win.after(0,lambda i=index:status.config(text=f'正在导入视频 {i}/{len(files)}…'))
                    try:
                        probe(source)
                        # Normalize uncommon containers to a supported input suffix.
                        if source.suffix.lower() in ('.avi','.m4v'):
                            temporary=HOME/'自动素材'/('导入_'+hashlib.sha256(str(source).encode()).hexdigest()[:16]+'.mp4')
                            temporary.parent.mkdir(exist_ok=True)
                            ff('-i',source,'-c:v','libx264','-c:a','aac','-y',temporary)
                            target=enqueue_download(temporary,Path(config['素材目录']),source.as_uri())
                            temporary.unlink(missing_ok=True)
                        else:
                            target=enqueue_download(source,Path(config['素材目录']),source.as_uri())
                        count+=1
                        first=first or target
                    except (OSError,ValueError,RuntimeError):
                        failed+=1
                win.after(0,done,count,failed,first)
            threading.Thread(target=work,daemon=True).start()
        ttk.Button(form,text='选择视频文件夹',command=lambda:choose(True),style='Go.TButton').pack(fill='x',pady=6)
        ttk.Button(form,text='选择一个或多个视频',command=lambda:choose(False),style='Soft.TButton').pack(fill='x',pady=6)

    def pick(i):
        types=['*.mp4 *.mov *.mkv *.webm','*.png *.jpg *.jpeg *.webp','*.mp4 *.mov *.mkv *.webm','*.txt']
        files=fd.askopenfilenames(filetypes=[('素材',types[i])])
        if files:
            if i in (0,3) and len(files)!=1: return mb.showerror('文件数量','此项只选一个文件。')
            setfiles(i,files)
            if i==0:
                config_path=HOME/'自动工作.local.json'
                if config_path.is_file() and read(config_path).get('素材目录'):
                    def ingest():
                        try:
                            from studio_extensions import enqueue_download
                            config=read(config_path)
                            probe(Path(files[0]))
                            target=enqueue_download(Path(files[0]),Path(config['素材目录']),Path(files[0]).as_uri())
                            def ready():
                                setfiles(0,[target])
                                status.config(text='本地视频已加入自动队列')
                                if monitor_stop is None or monitor_stop.is_set():
                                    automatic_work()
                            win.after(0,ready)
                        except Exception as error:
                            win.after(0,mb.showerror,'自动导入',str(error))
                    threading.Thread(target=ingest,daemon=True).start()
    def download():
        if read(HOME/'自动工作.local.json').get('制作模式')=='视频图片AI创作':return creative_import_link()
        url=simpledialog.askstring('从链接下载对标','粘贴视频网页链接或媒体文件链接',parent=win)
        if not url or not url.strip():
            return
        for control in actions:
            control.configure(state='disabled')
        status.config(text='正在下载对标视频…')
        def completed(path,error):
            for control in actions:
                control.configure(state='normal')
            if error:
                status.config(text='对标下载失败。')
                mb.showerror('下载失败',error)
                return
            setfiles(0,[path])
            fields[2].set(url.strip())
            status.config(text='对标已下载并进入自动目录。')
            if monitor_stop is None or monitor_stop.is_set():
                automatic_work()
        def work():
            folder=ROOT/'链接下载'/datetime.now().strftime('%Y%m%d-%H%M%S-%f')/REF
            try:
                path=download_reference(url,folder,HOME/'runtime')
                probe(path)
                config_path=HOME/'自动工作.local.json'
                if config_path.is_file():
                    config=read(config_path)
                    if config.get('素材目录'):
                        from studio_extensions import enqueue_download
                        path=enqueue_download(path,Path(config['素材目录']),url.strip())
                win.after(0,completed,path,None)
            except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired) as error:
                win.after(0,completed,None,str(error))
        threading.Thread(target=work,daemon=True).start()
    for i,(title,hint) in enumerate([('对标视频','1 条视频  ·  1–300 秒'),('产品三视图','1 张合图或 3 张单图'),('H3 候选视频','可多选  ·  每条 15–30 秒'),('原始提示词','选填  ·  UTF-8 文本文件')]):
        shell,row=rounded_panel(right,11,'#e9f5ed',padx=9)
        shell.grid(row=i+1,sticky='nsew',pady=3)
        button(row,'选择文件',lambda i=i:pick(i)).pack(side='right',padx=(10,0))
        if i==0:
            button(row,'链接下载',download).pack(side='right',padx=(8,0))
        desc=panel(row,row['bg'])
        desc.pack(side='left',fill='x',expand=True)
        label(desc,title,15,ink,True).pack(fill='x')
        name=label(desc,hint,13,muted)
        name.configure(width=1)
        name.pack(fill='x',pady=(3,0))
        names.append(name)
    shell,strip=rounded_panel(box,padx=15,pady=7)
    shell.grid(row=1,columnspan=2,sticky='ew',pady=(14,12))
    label(strip,'输出设置',17,ink,True).pack(side='left')
    params=[]
    for t,val,unit in [('单条目标',15,'秒'),('最多拼接',2,'条'),('产品门槛',50,'分')]:
        group=panel(strip)
        group.pack(side='left',expand=True)
        label(group,t,14,muted).pack(side='left')
        v=tk.StringVar(value=str(val))
        params.append(v)
        ttk.Entry(group,textvariable=v,width=4,justify='center',font=font(15,True)).pack(side='left',padx=7)
        label(group,unit,13,muted).pack(side='left')
    long_video=tk.BooleanVar()
    ttk.Checkbutton(box,text='拼接 2–3 分钟长片',variable=long_video).grid(row=2,column=1,sticky='e')
    bar=panel(box,base)
    bar.grid(row=3,columnspan=2,sticky='ew',pady=(10,0))
    status_row=panel(win,base)
    status_row.pack(side='bottom',fill='x',padx=30,pady=(8,8))
    meter=tk.Canvas(status_row,width=32,height=18,bg=base,highlightthickness=0)
    meter.pack(side='left',padx=(0,8))
    dots=[meter.create_oval(x,6,x+5,11,fill=line,outline='') for x in (3,13,23)]
    def animate_status(step=0):
        listening=monitor_stop is not None and not monitor_stop.is_set()
        busy=listening or any(control.instate(['disabled']) for control in actions)
        for index,dot in enumerate(dots):
            color=cyan if busy and index==step%3 else '#87ddc6' if busy else line
            meter.itemconfigure(dot,fill=color)
        win.after(210,animate_status,step+1)
    live_progress=tk.StringVar(value='正在读取任务步骤…')
    tk.Label(status_row,textvariable=live_progress,bg=base,fg=ink,font=font(13),anchor='w',wraplength=1080).pack(side='bottom',fill='x',pady=(5,0))
    status=label(status_row,'准备就绪 · 选择参考图，开始你的下一条作品。',13,muted)
    status.pack(side='left',fill='x',expand=True)

    last=None
    def finish(folder,error):
        nonlocal last
        for b in actions: b.configure(state='normal')
        if error:
            status.config(text='本轮未完成。已复制的素材保留在批次目录。')
            mb.showerror('未完成',error)
            return
        last=folder
        status.config(text='已生成报告　'+folder.name)
        webbrowser.open((folder/'报告.html').as_uri())
    def start(mode):
        make_long=mode=='mix' and long_video.get()
        try:
            if mode=='demo': args=demo()
            else:
                if not paths[0] or (mode=='mix' and not paths[2]): raise ValueError('请选择对标和所需候选。')
                p,t,s,task=[v.get().strip() for v in fields]
                old=paths[3][0].read_text('utf-8-sig') if paths[3] else ''
                args=[p,t,s,paths[0][0],paths[1],paths[2] if mode=='mix' else [],*(int(v.get()) for v in params),old,task]
        except Exception as e: return mb.showerror('检查输入',str(e))
        for b in actions: b.configure(state='disabled')
        status.config(text='正在保留输入文件…')
        def work():
            try:
                result=run(*args,log=lambda s:win.after(0,lambda:status.config(text=s)),long_video=make_long)
                win.after(0,finish,result,None)
            except Exception as e: win.after(0,finish,None,str(e))
        threading.Thread(target=work).start()


    monitor_stop=None
    def batch_watch():
        nonlocal monitor_stop
        if monitor_stop and not monitor_stop.is_set():
            monitor_stop.set()
            status.config(text='正在停止监听，已发起的任务可续查。')
            return
        product,platform=(v.get().strip() for v in fields[:2])
        if not product or not platform or len(paths[1]) not in (1,3):
            mb.showerror('批量监听','请填写产品、平台，选择三视图。',parent=win)
            return
        use_downloads=mb.askyesnocancel('视频来源','监听工作站的「链接下载」目录？\n选「否」可监听你自己的文件夹。',parent=win)
        if use_downloads is None:
            return
        if use_downloads:
            folder=ROOT/'链接下载'
            folder.mkdir(parents=True,exist_ok=True)
        else:
            folder=fd.askdirectory(title='选择视频投放目录',parent=win)
            if not folder:
                return
        try:
            seconds=int(params[0].get())
            if not 15<=seconds<=30:
                raise ValueError()
        except ValueError:
            mb.showerror('批量监听','目标时长请输入 15–30 秒。',parent=win)
            return
        generate=mb.askyesnocancel('处理方式','是否自动提交 RunningHub 生成？选择否，仅制作参考包。',parent=win)
        if generate is None:
            return
        limit=float('inf') if generate else 0
        cloud=None
        if limit:
            filename=fd.askopenfilename(title='选择已有云端工作流映射 runninghub.local.json',
                                        initialdir=ROOT,filetypes=[('节点映射 JSON','*.json')],parent=win)
            if not filename:
                return
            try:
                original=read(Path(filename))
                if not str(original.get('workflowId','')).isdigit() or not str(original.get('outputNode','')).isdigit():
                    raise ValueError('配置缺少云端工作流 ID 或输出节点。')
                images=[item for item in original['inputs'] if 'file' in item]
                texts=[item for item in original['inputs'] if 'textFile' in item]
                if len(images)!=2 or len(texts)!=1 or len(original['inputs'])!=3 or len(paths[1])!=1:
                    raise ValueError('自动队列需要一张产品三视合图、一个宫格节点和一个提示词节点。')
                config=dict(original)
                config['inputs']=[dict(images[0],file=f'{PACK}/Picture_001.png'),
                                  dict(images[1],file=f'{PACK}/对标12宫格.jpg'),
                                  dict(texts[0],textFile=f'{PACK}/自动提交提示词.txt')]
            except (ValueError,KeyError,TypeError,OSError) as error:
                mb.showerror('批量监听',str(error),parent=win)
                return
            key=os.environ.get('RUNNINGHUB_API_KEY') or simpledialog.askstring('RunningHub','输入 API 密钥，仅用于本轮',show='*',parent=win)
            if not key:
                return
            if not mb.askyesno('开启自动上传','目录内的新视频将自动排队提交，按平台实际计费。开始批量生成？',parent=win):
                return
            cloud=(config,key,limit)
        monitor_stop=threading.Event()
        event=monitor_stop
        views=paths[1][:]
        status.config(text='正在监听视频目录…')
        watch_button.config(text='停止监听')
        def log(message):
            win.after(0,lambda:status.config(text=message[:68]))
        def finish():
            nonlocal monitor_stop
            if monitor_stop is event:
                monitor_stop=None
                watch_button.config(text='批量监听')
                status.config(text='批量监听已停止。')
        def work():
            try:
                watch_reference_folder(Path(folder),product,platform,views,seconds,event,log,cloud,downloads=use_downloads)
            except OSError as error:
                win.after(0,mb.showerror,'批量监听',str(error))
            finally:
                win.after(0,finish)
        threading.Thread(target=work,daemon=True).start()

    def import_link_document():
        if read(HOME/'自动工作.local.json').get('制作模式')=='视频图片AI创作':return creative_import_document()
        config_path=HOME/'自动工作.local.json'
        config=read(config_path) if config_path.is_file() else {}
        directory=config.get('素材目录')
        if not directory:
            return mb.showerror('链接文档','请先用「自动工作」选择一次素材目录。',parent=win)
        filename=fd.askopenfilename(title='导入对标链接文档',filetypes=[('链接文档','*.txt *.rtf *.md *.csv *.docx')],parent=win)
        if not filename:
            return
        try:
            from link_documents import extract_links
            links=extract_links(filename)
        except Exception as error:
            return mb.showerror('链接文档',str(error),parent=win)
        document_button.configure(state='disabled')
        status.config(text=f'发现 {len(links)} 条不同链接，准备下载…')
        if monitor_stop is None or monitor_stop.is_set():
            automatic_work()
        def log(message):
            win.after(0,lambda:status.config(text=message))
        def completed(result,error):
            document_button.configure(state='normal')
            if error:
                return mb.showerror('链接文档',error,parent=win)
            success,failed,skipped=result
            message=f'新增下载 {success} 条，已完成跳过 {skipped} 条，失败 {failed} 条。视频已进入自动目录。'
            status.config(text=message)
            mb.showinfo('链接文档',message,parent=win)
        def work():
            try:
                from link_documents import download_document
                result=download_document(filename,Path(directory),HOME/'runtime',probe,log)
                win.after(0,completed,result,None)
            except Exception as error:
                win.after(0,completed,None,str(error))
        threading.Thread(target=work,daemon=True).start()

    def product_logo_settings():
        values=fd.askopenfilenames(title='参考图上传：1–9张，第一张为产品，其余可为食材、场景或Logo',filetypes=[('参考图','*.png *.jpg *.jpeg *.webp')],parent=win)
        if not values:return
        if not 1<=len(values)<=9:return mb.showerror('参考图上传','请选择1–9张参考图。',parent=win)
        try:
            import uuid
            assets=HOME/'产品档案'/uuid.uuid4().hex;assets.mkdir(parents=True)
            copies=[]
            for index,name in enumerate(values,1):
                with Image.open(name) as image:image.verify()
                target=assets/(f'参考图_{index:02}'+Path(name).suffix.lower());shutil.copy2(name,target);copies.append(str(target))
            config=read(HOME/'自动工作.local.json')
            config.update({'产品图片':[copies[0]],'产品合图':copies[0],'Logo细节图':'','创作参考图片':copies,'固定参考图':copies,'九图模式':False})
            save(HOME/'自动工作.local.json',config)
            input_hint.config(text=f'已保存 {len(copies)} 张参考图，按上传顺序编号。')
            status.config(text='参考图已更新；独立Logo选填。请同步检查固定提示词中的图片编号。')
        except (OSError,ValueError) as error:mb.showerror('参考图上传',str(error),parent=win)

    def template_variables_dialog():
        config=read(HOME/'自动工作.local.json')
        path=Path(config['固定模板配置'])
        data=read(path)
        template=(path.parent/data['文件']).read_text('utf-8')
        pinned_file=Path(config.get('素材目录',str(HOME)))/'创作优胜版.json'
        if pinned_file.is_file():
            frozen=Path(read(pinned_file)['提示词'])
            if frozen.is_file():template=frozen.read_text('utf-8')
        form=tk.Toplevel(win)
        form.title('DeepSeek 提示词规范')
        form.geometry('780x650')
        form.configure(bg=base)
        label(form,'产品动作规范／已固定优胜版提示词',18,ink,True).pack(anchor='w',padx=20,pady=16)
        text=tk.Text(form,wrap='word',bg=base,fg=ink,font=font(13),padx=16,pady=16)
        scroll=ttk.Scrollbar(form,orient='vertical',command=text.yview)
        scroll.pack(side='right',fill='y')
        text.configure(yscrollcommand=scroll.set)
        text.pack(fill='both',expand=True,padx=20,pady=(0,20))
        text.insert('1.0',template)
        text.configure(state='disabled')

    def regenerate_selected():
        selection=queue.selection()
        if len(selection)==1 and selection[0] in queue_paths and (queue_paths[selection[0]]/'创作任务.json').exists():
            return optimize_creative(queue_paths[selection[0]])
        if len(selection)!=1:
            return mb.showinfo('重新生成','请选择一条任务。',parent=win)
        config=read(HOME/'自动工作.local.json')
        root=Path(config['素材目录'])
        state=read(root/'自动队列.json')
        identity=selection[0]
        item=state[identity]
        source=Path(item['源文件']) if item.get('源文件') else None
        if (source is None or not source.is_file()) and item.get('批次'):
            batch=Path(item['批次'])
            info=read(batch/'记录.json')
            refs=[batch/name for name in info.get('原片',{}) if Path(name).parts[0]==REF]
            source=refs[0] if refs else None
        if source is None or not source.is_file():
            return mb.showerror('重新生成','找不到这一轮的原视频，请重新上传。',parent=win)
        if not mb.askyesno('重新生成一版','将为同一视频新建批次，使用当前产品图、固定提示词和工作流，并更换随机种子。旧成片保留，会产生新的生成费用。继续？',parent=win):
            return
        try:
            from regeneration import enqueue
            job,created=enqueue(root,identity,source,state)
            status.config(text='新一轮已加入队列，等待抽帧和提交。' if created else '这条视频已有一轮重新生成正在排队或运行。')
            if monitor_stop is None or monitor_stop.is_set():
                automatic_work()
        except (ValueError,OSError) as error:
            mb.showerror('重新生成',str(error),parent=win)

    def delete_selected_task():
        selected=queue.selection()
        if not selected:
            return mb.showinfo('删除任务','先选择要删除的任务。',parent=win)
        config=read(HOME/'自动工作.local.json')
        root=Path(config['素材目录'])
        state=read(root/'自动队列.json') if (root/'自动队列.json').exists() else {}
        creative_state=read(root/'创作队列.json') if (root/'创作队列.json').exists() else {}
        state.update(creative_state)
        from task_cleanup import ACTIVE,request as request_delete
        if any(state[key]['状态'] in ACTIVE|{'等待创作','DeepSeek策划','上传并提交中','比较上一版','AI检查成片'} or state[key].get('DeepSeek状态')=='请求已发起' for key in selected):
            return mb.showinfo('删除任务','请先取消运行中的任务，等待取消确认后再删除。',parent=win)
        if not mb.askyesno('删除任务及文件','将清理选中任务的原片副本、参考图、提示词、生成片和对比报告，并移除任务记录。外部原始文件和费用记录保留。确认删除？',parent=win):
            return
        for identity in selected:
            if identity in creative_state:
                try:
                    from creative_versions import delete_version
                    delete_version(HOME,Path(creative_state[identity]['批次']))
                except (ValueError,OSError) as error:return mb.showerror('清理创作版本',str(error),parent=win)
            else:request_delete(root,identity)
        status.config(text='已请求清理任务文件。')
        if set(selected)-set(creative_state) and (monitor_stop is None or monitor_stop.is_set()):
            automatic_work()

    def cancel_jobs(all_jobs=False):
        from cancellation import request as request_cancel
        path=HOME/'自动工作.local.json'
        config=read(path) if path.is_file() else {}
        if not config.get('素材目录'):
            return
        root=Path(config['素材目录'])
        record=root/'自动队列.json'
        state=read(record) if record.is_file() else {}
        creative_state=read(root/'创作队列.json') if (root/'创作队列.json').exists() else {}
        state.update(creative_state)
        identities=set(state) if all_jobs else set(queue.selection())
        if not identities and not all_jobs:
            return mb.showinfo('取消任务','先选择要取消的任务。',parent=win)
        if all_jobs:
            for source in (root/'对标视频').glob('*'):
                if source.is_file() and source.suffix.lower() in ('.mp4','.mov','.mkv','.webm'):
                    identities.add(digest(source))
        if all_jobs:
            identities.update(path.stem for path in (root/'重新生成请求').glob('*.json'))
        for identity in identities:
            item=state.get(identity,{})
            if item.get('状态') in ('已下载','已取消','云端失败','云端已完成，后续已取消','云端任务不存在，后续已取消'):
                continue
            request_cancel(root,identity)
            if identity in creative_state:
                from creative_versions import update_queue
                update_queue(root,identity,状态='取消中',DeepSeek状态='本地后续步骤已取消')
                batch=Path(item['批次'])
                if (batch/'RunningHub任务.json').exists():
                    from cancellation import dispatch
                    threading.Thread(target=dispatch,args=(batch,),daemon=True).start()
        status.config(text='已立即停止本地后续步骤并发送云端取消；云端是否停止以核对结果为准。')
        for identity in identities & set(creative_state):
            if creative_state[identity].get('状态') not in ('已下载','已取消','云端失败','云端已完成，后续已取消','云端任务不存在，后续已取消'):
                from creative_versions import launch
                launch(HOME,Path(creative_state[identity]['批次']))
        if identities-set(creative_state) and (monitor_stop is None or monitor_stop.is_set()):
            automatic_work()

    def cost_settings():
        from decimal import Decimal, InvalidOperation
        path=HOME/'费用设置.local.json'
        config=read(path) if path.is_file() else {}
        form=tk.Toplevel(win)
        form.title('费用统计设置')
        form.configure(bg=base,padx=24,pady=20)
        label(form,'按你的账单单价折算人民币',18,ink,True).pack(anchor='w',pady=(0,12))
        values={}
        for name in ['RunningHub每积分元','DeepSeek缓存输入每百万元','DeepSeek输入每百万元','DeepSeek输出每百万元']:
            label(form,name,13,muted).pack(anchor='w',pady=(8,4))
            variable=tk.StringVar(value=str(config.get(name,'')))
            ttk.Entry(form,textvariable=variable,font=font(14)).pack(fill='x')
            values[name]=variable
        label(form,'留空表示待核对。历史未记录的 DeepSeek 用量无法补算。',12,muted).pack(anchor='w',pady=(14,0))
        def apply():
            try:
                data={}
                for name,variable in values.items():
                    value=variable.get().strip()
                    if value:
                        number=Decimal(value)
                        if not number.is_finite() or number<0:
                            raise ValueError('单价须为非负数字。')
                    data[name]=value
                save(path,data)
                form.destroy()
            except (InvalidOperation,ValueError,OSError):
                mb.showerror('费用设置','请填非负数字或留空。',parent=form)
        ttk.Button(form,text='保存单价',command=apply,style='Go.TButton').pack(anchor='e',pady=(18,0))

    def automatic_settings():
        path=HOME/'自动工作.local.json'
        config=read(path) if path.is_file() else {}
        form=tk.Toplevel(win)
        form.title('批量生成设置')
        form.configure(bg=base,padx=24,pady=20)
        label(form,'批量生成',22,ink,True).pack(anchor='w',pady=(0,16))
        variables=[]
        for title,value in [('同时运行任务数（1–3）',config.get('同时任务数',1))]:
            label(form,title,14,muted).pack(anchor='w',pady=(8,4))
            variable=tk.StringVar(value=str(value))
            ttk.Entry(form,textvariable=variable,font=font(16)).pack(fill='x')
            variables.append(variable)
        from delivery import settings as delivery_settings
        output_config=delivery_settings(HOME)
        label(form,'成片保存文件夹（短视频与长片分别保存）',14,muted).pack(anchor='w',pady=(16,4))
        output_var=tk.StringVar(value=output_config.get('保存目录',''))
        ttk.Entry(form,textvariable=output_var,font=font(14),width=48).pack(fill='x')
        def choose_output():
            folder=fd.askdirectory(title='选择成片保存文件夹',parent=form)
            if folder:output_var.set(folder)
        ttk.Button(form,text='选择文件夹',command=choose_output).pack(anchor='w',pady=(6,0))
        auto_merge=tk.BooleanVar(value=output_config.get('自动合并',True))
        ttk.Checkbutton(form,text='满意视频自动合并为 2–3 分钟长片（保留全部短视频）',variable=auto_merge).pack(anchor='w',pady=(12,0))
        label(form,'仅在预览中点“满意”后收录；同产品同平台按确认顺序拼接，满 120 秒导出。',12,muted).pack(anchor='w',pady=(6,0))
        def configure_runninghub():
            secret=simpledialog.askstring('导入 RunningHub API','粘贴 RunningHub API Key，Mac存入钥匙串；Windows仅本次运行使用。',show='*',parent=form)
            if not secret:return
            secret=secret.strip()
            if any(c.isspace() for c in secret) or not 16<=len(secret)<=256:
                return mb.showerror('RunningHub','请粘贴完整的 API Key，不要粘贴链接或工作流 ID。',parent=form)
            result=save_service_key('RunningHub',secret)
            if result.returncode:
                return mb.showerror('RunningHub','钥匙串保存失败。',parent=form)
            os.environ['RUNNINGHUB_API_KEY']=secret
            mb.showinfo('RunningHub','API 密钥已导入本机。新启动的自动队列将使用此密钥；有效性在提交时核对。',parent=form)
        ttk.Button(form,text='导入 / 更换 RunningHub API',command=configure_runninghub,style='Soft.TButton').pack(anchor='w',pady=(16,0))
        def apply():
            try:
                folder=output_var.get().strip()
                if folder:
                    directory=Path(folder).expanduser()
                    directory.mkdir(parents=True,exist_ok=True)
                    import tempfile
                    with tempfile.TemporaryFile(dir=directory):pass
                    folder=str(directory.resolve())
                parallel=int(variables[0].get())
                if not 1<=parallel<=3:
                    raise ValueError('同时任务数为 1–3。')
                current=read(path) if path.is_file() else {}
                current.pop('自动提交上限',None)
                current['同时任务数']=parallel
                save(HOME/'成片保存.local.json',{'保存目录':folder,'自动合并':auto_merge.get()})
                save(path,current)
                form.destroy()
                status.config(text=f'批量设置已保存：同时 {parallel} 条，新视频自动排队处理。')
            except (ValueError,OSError) as error:
                mb.showerror('批量设置',str(error),parent=form)
        def configure_deepseek():
            secret=simpledialog.askstring('DeepSeek 自动优化','输入 DeepSeek API 密钥，保存到本机钥匙串。生成片下载后自动优化口播稿。',show='*',parent=form)
            if not secret:
                return
            try:
                from studio_extensions import validate_deepseek_key
                secret=validate_deepseek_key(secret)
            except ValueError as error:
                return mb.showerror('DeepSeek',str(error),parent=form)
            result=save_service_key('DeepSeek',secret)
            if result.returncode:
                mb.showerror('DeepSeek','钥匙串保存失败。',parent=form)
            else:
                current=read(path) if path.is_file() else {}
                queue_path=Path(current.get('素材目录',str(HOME)))/'自动队列.json'
                if queue_path.is_file():
                    queue=read(queue_path)
                    for item in queue.values():
                        if item.get('DeepSeek状态')=='失败':
                            item.pop('DeepSeek状态',None)
                            item.pop('DeepSeek错误',None)
                    save(queue_path,queue)
                mb.showinfo('DeepSeek','密钥验证通过并已保存。失败的优化将自动重试。',parent=form)
        ttk.Button(form,text='配置 DeepSeek 密钥',command=configure_deepseek,style='Soft.TButton').pack(anchor='w',pady=(16,0))
        ttk.Button(form,text='保存设置',command=apply,style='Go.TButton').pack(anchor='e',pady=(20,0))

    def automatic_work():
        nonlocal monitor_stop
        if monitor_stop and not monitor_stop.is_set():
            monitor_stop.set()
            status.config(text='正在停止自动工作…')
            return
        config_file=HOME/'自动工作.local.json'
        config=read(config_file) if config_file.is_file() else {}
        directory=config.get('素材目录')
        if not directory or not Path(directory).is_dir():
            directory=fd.askdirectory(title='选择素材目录：产品图和对标视频放在此目录',parent=win)
            if not directory:
                return
        root=Path(directory)
        image_types={'.png','.jpg','.jpeg','.webp'}
        # Prefer explicitly named product folders. Root images are a fallback.
        images=sorted(p for p in root.rglob('*') if p.is_file() and p.suffix.lower() in image_types
                      and any(word in str(p.relative_to(root)).lower() for word in ('产品','三视','product')))
        if config.get('产品图片'):
            images=[Path(path) for path in config['产品图片']]
        if not images:
            images=sorted(p for p in root.iterdir() if p.is_file() and p.suffix.lower() in image_types)
        if not images:
            mb.showerror('自动工作','素材目录中尚未找到产品图。把产品图放入「产品图」子目录后重试。',parent=win)
            return
        product=fields[0].get().strip() or config.get('产品') or root.name
        platform=fields[1].get().strip() or config.get('平台') or '通用'
        fields[0].set(product)
        fields[1].set(platform)
        seconds=int(config.get('目标秒',15))
        if not 15<=seconds<=30:
            return mb.showerror('自动工作','自动配置的目标秒须在 15–30 秒之间。',parent=win)
        assets=HOME/'自动素材'
        assets.mkdir(exist_ok=True)
        tiles=[]
        for path in images:
            with Image.open(path) as image:
                tiles.append(ImageOps.contain(ImageOps.exif_transpose(image).convert('RGB'),(512,512)))
        columns=min(3,len(tiles))
        sheet=Image.new('RGB',(columns*512,math.ceil(len(tiles)/columns)*512),'white')
        for index,tile in enumerate(tiles):
            sheet.paste(tile,((index%columns)*512+(512-tile.width)//2,(index//columns)*512+(512-tile.height)//2))
        target=assets/'产品参考合图.png'
        sheet.save(target)
        config.update({'素材目录':str(root),'产品':product,'平台':platform,'目标秒':seconds,'产品合图':str(target)})
        save(config_file,config)
        setfiles(1,[target])
        video_folder=root/'对标视频'
        if not video_folder.is_dir():
            video_folder=root
        monitor_stop=threading.Event()
        event=monitor_stop
        auto_button.configure(text='停止自动工作')
        status.config(text='自动工作中：等待视频。产品图已自动整理。')
        def log(message):
            win.after(0,lambda:status.config(text=message[:90]))
        def completed(error):
            nonlocal monitor_stop
            if monitor_stop is event:
                monitor_stop=None
                auto_button.configure(text='自动工作')
                status.config(text=error or '自动工作已停止')
        def work():
            try:
                if config.get('云端配置'):
                    from automatic_queue import watch
                    watch(HOME,config,event,log)
                else:
                    watch_reference_folder(video_folder,product,platform,[target],seconds,event,log)
                win.after(0,completed,None)
            except Exception as error:
                win.after(0,completed,str(error))
        threading.Thread(target=work,daemon=True).start()

    def runninghub_dialog():
        batch_name=fd.askdirectory(title='选择要提交或续查的工作站批次',initialdir=last or ROOT,parent=win)
        if not batch_name:
            return
        batch=Path(batch_name)
        if not (batch/'记录.json').is_file():
            mb.showerror('RunningHub','请选择包含「记录.json」的批次目录。',parent=win)
            return
        record=batch/'RunningHub任务.json'
        mode='resume' if record.exists() else 'submit'
        form=tk.Toplevel(win)
        form.title('RunningHub · '+('续查任务' if mode=='resume' else '提交一条'))
        form.transient(win)
        form.grab_set()
        panel=ttk.Frame(form,padding=18)
        panel.pack(fill='both',expand=True)
        panel.columnconfigure(1,weight=1)
        fields={}
        def field(title,value='',secret=False):
            row=len(fields)
            ttk.Label(panel,text=title).grid(row=row,column=0,sticky='w',padx=(0,12),pady=4)
            var=tk.StringVar(value=value)
            ttk.Entry(panel,textvariable=var,width=42,show='*' if secret else '').grid(row=row,column=1,sticky='ew')
            fields[title]=var
        local=batch/'runninghub.local.json'
        config=read(local) if local.is_file() else {}
        labels=('产品图节点 ID:字段','12 宫格节点 ID:字段','提示词节点 ID:字段')
        if mode=='submit':
            saved_inputs=config.get('inputs',[])
            saved_bindings=[f'{item["nodeId"]}:{item["fieldName"]}' for item in saved_inputs]
            if len(saved_bindings)!=3:
                saved_bindings=['输入节点ID:image','输入节点ID:image','输入节点ID:prompt']
            field('工作流链接或数字 ID',config.get('workflowId',''))
            for label,value in zip(labels,saved_bindings):
                field(label,value)
            field('MP4 输出节点 ID',config.get('outputNode',''))
            field('实例规格',config.get('instanceType','default'))
        existing_key=os.environ.get('RUNNINGHUB_API_KEY','')
        field('API 密钥（仅本次）',secret=True)
        hint='已找到本轮提交记录，将查询原任务。' if mode=='resume' else '第 1 个节点上传产品图，第 2 个上传对标 12 宫格。'
        ttk.Label(panel,text=hint,wraplength=420).grid(row=len(fields),columnspan=2,sticky='w',pady=(10,3))
        def go():
            key=fields['API 密钥（仅本次）'].get().strip() or existing_key
            if not key:
                mb.showerror('RunningHub','请输入密钥，或设置 RUNNINGHUB_API_KEY。',parent=form)
                return
            args=[sys.executable,'-EsB','-X','utf8',str(HOME/'runninghub.py'),mode,str(batch),'--wait','60']
            if mode=='submit':
                from urllib.parse import urlsplit
                values={k:v.get().strip() for k,v in fields.items()}
                workflow=values['工作流链接或数字 ID']
                host=config.get('host','www.runninghub.cn')
                if workflow.startswith('https://'):
                    parsed=urlsplit(workflow)
                    if parsed.hostname in ('www.runninghub.cn','www.runninghub.ai','runninghub.cn','runninghub.ai'):
                        workflow=parsed.path.strip('/').split('/')[-1]
                        host='www.runninghub.ai' if parsed.hostname.endswith('.ai') else 'www.runninghub.cn'
                output=values['MP4 输出节点 ID']
                tier=values['实例规格']
                pack=batch/PACK
                preferred=sorted(pack.glob('*Ref2VA*.txt'))
                prompt_file=preferred[0].name if preferred else '下一版.txt'
                bindings=[]
                for label,name,kind in [('产品图节点 ID:字段','Picture_001.png','file'),
                                        ('12 宫格节点 ID:字段','对标12宫格.jpg','file'),
                                        ('提示词节点 ID:字段',prompt_file,'textFile')]:
                    node,_,field_name=values[label].partition(':')
                    if not node.isdigit() or not field_name.strip() or not (pack/name).is_file():
                        mb.showerror('RunningHub',f'核对 {label} 和参考包中的 {name}。',parent=form)
                        return
                    bindings.append({'nodeId':node,'fieldName':field_name.strip(),kind:f'{PACK}/{name}'})
                if not workflow.isdigit() or not output.isdigit() or tier not in ('default','plus','ultra'):
                    mb.showerror('RunningHub','请核对工作流 ID、MP4 输出节点和实例规格。',parent=form)
                    return
                if not mb.askyesno('提交一条生成',
                    f'将上传产品图和对标 12 宫格，并使用「{prompt_file}」提交一条，可能消耗额度。继续提交？',parent=form):
                    return
                save(local,{'host':host,'workflowId':workflow,'outputNode':output,'instanceType':tier,'inputs':bindings})
                args+=['--config',str(local)]
            form.destroy()
            for control in actions:
                control.configure(state='disabled')
            status.config(text='RunningHub 正在处理…')
            def completed(message,failed):
                for control in actions:
                    control.configure(state='normal')
                status.config(text='RunningHub 请求失败。' if failed else 'RunningHub 状态已更新。')
                (mb.showerror if failed else mb.showinfo)('RunningHub',message)
            def work():
                try:
                    result=subprocess.run(args,env={**os.environ,'RUNNINGHUB_API_KEY':key},
                                          capture_output=True,encoding='utf-8',errors='replace')
                    message='\n'.join(part.strip() for part in (result.stdout,result.stderr) if part.strip())
                    if result.returncode == 0:
                        review_messages = []
                        log_runninghub_review(batch, review_messages.append)
                        if review_messages:
                            message += '\n'+review_messages[-1]
                    win.after(0,completed,message or '未返回任务结果。',result.returncode!=0)
                except OSError as error:
                    win.after(0,completed,str(error),True)
            threading.Thread(target=work,daemon=True).start()

        def import_workflow():
            filename=fd.askopenfilename(title='导入 ComfyUI 工作流 JSON',initialdir=batch,
                                        filetypes=[('工作流 JSON','*.json')],parent=form)
            if not filename:
                return
            try:
                path=Path(filename)
                first,second,prompt,output=import_h3_workflow(path)
                archive=batch/PACK/('导入工作流_'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.json')
                shutil.copyfile(path,archive)
            except (ValueError,KeyError,TypeError,OSError) as error:
                mb.showerror('工作流导入失败',str(error),parent=form)
                return
            for label,value in zip((*labels,'MP4 输出节点 ID'),(first,second,prompt,output)):
                fields[label].set(value)
            mb.showinfo('工作流已导入','已识别两个参考图、提示词和 MP4 输出。请填云端保存后的工作流 ID。',parent=form)
        if mode=='submit':
            ttk.Button(panel,text='导入工作流 JSON',command=import_workflow).grid(row=len(fields)+1,column=0,sticky='w',pady=(10,0))
        ttk.Button(panel,text='续查并下载' if mode=='resume' else '上传并提交 1 条',command=go).grid(row=len(fields)+1,column=1,sticky='e',pady=(10,0))


    def approve_clip():
        filename=fd.askopenfilename(title='选择你已看完并确认通过的 1–30 秒成片',
                                    initialdir=(last/CLIP) if last else ROOT,
                                    filetypes=[('视频','*.mp4 *.mov *.mkv *.webm')],parent=win)
        if not filename:
            return
        clip=Path(filename)
        batch=clip.parent.parent
        if clip.parent.name!=CLIP or not (batch/'记录.json').is_file():
            mb.showerror('加入长片','请选择某一个批次的「03_H3生成视频」中的视频。',parent=win)
            return
        if not mb.askyesno('确认通过',f'将「{clip.name}」按确认顺序加入长片。累计满 120 秒时自动拼接。继续？',parent=win):
            return
        for control in actions:
            control.configure(state='disabled')
        status.config(text='正在收录通过片段…')
        def complete(message,error):
            for control in actions:
                control.configure(state='normal')
            status.config(text='长片队列已更新。' if not error else '长片队列处理未完成。')
            (mb.showerror if error else mb.showinfo)('长片',message,parent=win)
        def work():
            try:
                seconds,output=approve_for_long_video(batch,clip)
                msg=f'已导出 {seconds:.2f} 秒长片。\n{output}' if output else f'已累计 {seconds:.2f} 秒，还需 {120-seconds:.2f} 秒。'
                win.after(0,complete,msg,False)
            except (ValueError,RuntimeError,OSError,KeyError) as error:
                win.after(0,complete,str(error),True)
        threading.Thread(target=work,daemon=True).start()



    def action_dialog():
        from tkinter import simpledialog
        from studio_extensions import parse_ranges
        p,t=[v.get().strip() for v in fields[:2]]
        if not p or not t or not paths[0]:
            return mb.showerror('宫格抽帧','先填产品、平台并选择对标视频。')
        source=Path(paths[0][0])
        value=simpledialog.askstring('宫格抽帧','填写产品重点动作的起止秒，例如 3.2-6.8, 9-12。留空恢复自动动作候选。',parent=win)
        if value is None:
            return
        try:
            duration,_=probe(source)
            ranges=parse_ranges(value,duration)
            parent=scope(p,t)
            parent.mkdir(parents=True,exist_ok=True)
            save(parent/'重点动作区间.json',{'视频SHA256':digest(source),'区间':ranges})
            mb.showinfo('宫格抽帧','已保存。12 宫格优先覆盖指定动作的开始、进行及结束，保留场景帧。',parent=win)
        except (ValueError,RuntimeError,OSError) as error:
            mb.showerror('宫格抽帧',str(error),parent=win)

    def deepseek_dialog():
        from studio_extensions import generate_dialogue
        p,t=[v.get().strip() for v in fields[:2]]
        parent=scope(p,t)
        config_file=parent/'固定模板.json'
        if not config_file.is_file():
            return mb.showerror('DeepSeek','先用「固定模板」导入最佳提示词。')
        from tkinter import simpledialog
        key=os.environ.get('DEEPSEEK_API_KEY','')
        if not key:
            key=simpledialog.askstring('DeepSeek','API 密钥，仅本次保存在内存中',show='*',parent=win)
        if not key:
            return
        brief=simpledialog.askstring('DeepSeek','输入新口播要求，例如卖点、语气和时长。此次将调用 API。',parent=win)
        if not brief:
            return
        data=read(config_file)
        baseline=load_fixed_prompt(parent)
        if baseline is None:
            return
        status.config(text='DeepSeek 正在生成口播…')
        def done(result,error):
            if error:
                status.config(text='DeepSeek 请求失败')
                mb.showerror('DeepSeek',error,parent=win)
                return
            edited=simpledialog.askstring('确认新口播','审核或编辑后保存，取消则放弃。本次只有口播会替换。',initialvalue=result,parent=win)
            if edited is None:
                status.config(text='已放弃本次口播')
                return
            try:
                current=read(config_file)
                if current!=data:
                    raise ValueError('模板在请求期间已修改，请重新生成。')
                template=(parent/data['提示词']).read_text('utf-8')
                locked_prompt(template,data['原口播'],edited)
                data['新口播']=edited
                save(config_file,data)
                status.config(text='新口播已保存，下一轮参考包使用固定动作场景')
            except (OSError,ValueError) as err:
                mb.showerror('DeepSeek',str(err),parent=win)
        def work():
            try:
                result=generate_dialogue(key,data['原口播'],brief,usage_dir=parent/'费用')
                win.after(0,done,result,None)
            except Exception as error:
                win.after(0,done,None,str(error))
        threading.Thread(target=work,daemon=True).start()

    def fixed_template_dialog():
        p,t=[v.get().strip() for v in fields[:2]]
        if not p or not t:
            return mb.showerror('固定模板','请先填写产品和平台。')
        filename=fd.askopenfilename(title='导入之前最好的一版完整提示词',filetypes=[('提示词','*.txt')],parent=win)
        if not filename:
            return
        template=Path(filename).read_text(encoding='utf-8-sig')
        from tkinter import simpledialog
        original=simpledialog.askstring('锁定模板','粘贴模板中的完整原口播，须精确匹配一次。',parent=win)
        if original is None:
            return
        replacement=simpledialog.askstring('新口播','输入本轮新口播。动作、场景和其他文字保持锁定。',initialvalue=original,parent=win)
        if replacement is None:
            return
        try:
            locked_prompt(template,original,replacement)
            parent=scope(p,t)
            parent.mkdir(parents=True,exist_ok=True)
            name='最佳提示词_'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.txt'
            write(parent/name,template)
            save(parent/'固定模板.json',{'提示词':name,'原口播':original,'新口播':replacement,
                 'SHA256':hashlib.sha256(template.encode('utf-8')).hexdigest()})
            mb.showinfo('固定模板','已保存最佳提示词。本产品和平台后续参考包只替换口播。纠错建议保留在报告中，修改模板需重新导入。',parent=win)
        except (ValueError,OSError) as error:
            mb.showerror('固定模板',str(error),parent=win)

    def reuse():
        f=fd.askopenfilename(title='选择已验证的建议所在轮次',initialdir=last or ROOT,filetypes=[('记录','记录.json')])
        if not f:return
        folder=Path(f).parent
        data=read(Path(f))
        if not data.get('建议规则'): return mb.showinfo('规则','这轮没有新增建议。')
        for k,s in data['建议规则'].items():
            if mb.askyesno('仅保留复测有效的建议',f'{data["产品"]} / {data["平台"]}\n{k}\n{s}\n\n复测已确认有效，后续同产品同平台沿用？',default='no'):
                confirm(folder,[k])
    ROOT.mkdir(exist_ok=True)
    def open_history():
        if sys.platform=='darwin':
            subprocess.run(['/usr/bin/open',str(ROOT)],check=True)
        else:
            os.startfile(ROOT)
    button(tools,'宫格抽帧',action_dialog,'Dark').pack(side='left',padx=4)
    button(tools,'DeepSeek',deepseek_dialog,'Dark').pack(side='left',padx=4)
    button(tools,'固定模板',template_variables_dialog,'Dark').pack(side='left',padx=4)
    button(utility,'参考图上传',product_logo_settings,'Dark').pack(side='left',padx=(0,8))
    button(utility,'打开结果',open_history,'Dark').pack(side='left')
    button(production,'确认规则',reuse,'Dark').pack(side='left',padx=8)
    button(production,'RunningHub',runninghub_dialog,'Dark').pack(side='left')
    button(production,'通过并入长片',approve_clip,'Dark').pack(side='left',padx=(8,0))
    button(bar,'评分并拼接',lambda:start('mix'),'Soft',12).pack(side='right')
    button(bar,'只做参考包',lambda:start('pack'),'Soft',11).pack(side='right',padx=10)
    button(bar,'运行样片',lambda:start('demo'),'Plain').pack(side='left')
    button(utility,'费用统计',cost_settings,'Dark').pack(side='left',padx=(8,0))
    button(utility,'创作与生成设置',lambda:unified_settings(),'Dark').pack(side='left',padx=(8,0))
    def open_fixed_assets():
        config=read(HOME/'自动工作.local.json')
        folder=config.get('固定图文批次')
        if folder and Path(folder).is_dir():open_path(folder)
        else:mb.showinfo('固定图文素材','尚未设置固定图文素材。',parent=win)
    button(production,'固定图文素材',open_fixed_assets,'Dark').pack(side='left',padx=(8,0))
    upload_button=button(input_buttons,'设置参考图片',upload_local_videos,'Soft',16)
    upload_button.pack(side='left',padx=(0,12))
    button(input_buttons,'粘贴视频链接',download,'Soft',16).pack(side='left',padx=(0,12))
    document_button=button(input_buttons,'导入链接文档',import_link_document,'Soft',16)
    document_button.pack(side='left')
    button(input_area,'提示词规范',template_variables_dialog,'Plain').pack(anchor='w',pady=(12,0))
    def launch_creative(reference,images,brief,parent=None,feedback='',unlock=False):
        try:
            from creative_versions import create,launch
            batch=create(HOME,reference,images,brief,parent=parent,feedback=feedback,unlock=unlock)
            launch(HOME,batch)
            status.config(text='新版本已入队：DeepSeek策划 → 所选渠道生成 → AI检查当前成片。')
            return True
        except Exception as error:mb.showerror('一键创作',str(error),parent=win)
        return False

    def unified_settings():
        from unified_settings import open_settings
        open_settings(win,HOME,creative_setup,automatic_settings)

    def creative_setup(run_after=False):
        config=read(HOME/'自动工作.local.json')
        dialog=tk.Toplevel(win);dialog.title('创作设置 · 生成渠道与参考图');dialog.configure(bg=base);dialog.geometry('760x780');dialog.minsize(620,500)
        canvas=tk.Canvas(dialog,bg=base,highlightthickness=0);scroll=ttk.Scrollbar(dialog,orient='vertical',command=canvas.yview);scroll.pack(side='right',fill='y');canvas.pack(side='left',fill='both',expand=True);canvas.configure(yscrollcommand=scroll.set)
        form=tk.Frame(canvas,bg=base,padx=24,pady=20);window=canvas.create_window(0,0,window=form,anchor='nw')
        form.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all')));canvas.bind('<Configure>',lambda e:canvas.itemconfigure(window,width=e.width))
        dialog.bind('<MouseWheel>',lambda e:canvas.yview_scroll(-int(e.delta) if abs(e.delta)<10 else -int(e.delta/120),'units'))
        label(form,'图片固定产品身份；有对标视频时再添加',20,ink,True).pack(anchor='w',pady=(0,12))
        provider=tk.StringVar(value=config.get('视频生成渠道','RunningHub'))
        label(form,'视频生成渠道',14,ink,True).pack(anchor='w')
        ttk.Combobox(form,textvariable=provider,values=['RunningHub','豆包API','豆包网页登录'],state='readonly').pack(fill='x',pady=6)
        account_model=tk.StringVar(value=config.get('豆包账号模型','Seedance 2.0 Mini'))
        ttk.Combobox(form,textvariable=account_model,values=['Seedance 2.5','Seedance 2.5 Flash','Seedance 2.0','Seedance 2.0 Fast','Seedance 2.0 Mini'],state='readonly').pack(fill='x',pady=4)
        label(form,'账号模式生成Skill＋提示词＋参考图发送包；自动发送尚未接通。',11,muted).pack(anchor='w')
        label(form,'内置Skill：豆包图生视频｜每镜1–2秒 · 自然口播 · 无字幕',11,muted).pack(anchor='w')
        def show_skill():
            import subprocess
            open_path(str(HOME/'skills/doubao-seedance-mp4/SKILL.md'))
        ttk.Button(form,text='查看内置豆包 Skill',command=show_skill).pack(anchor='w',pady=4)
        model=tk.StringVar(value=config.get('豆包模型','doubao-seedance-2-0-260128'))
        ttk.Entry(form,textvariable=model).pack(fill='x')
        label(form,'豆包API：Seedance 2.0，4–15整数秒；需火山方舟开通模型权限。',11,muted).pack(anchor='w')
        def set_doubao_key():
            secret=simpledialog.askstring('豆包 API 密钥','输入火山方舟API Key（Mac钥匙串／Windows当前运行）',show='*',parent=form)
            if not secret:return
            import subprocess,os
            result=save_service_key('Doubao',secret.strip())
            status.config(text='豆包API密钥已保存。' if result.returncode==0 else '密钥保存失败，请检查钥匙串。')
        ttk.Button(form,text='配置豆包 API 密钥',command=set_doubao_key).pack(anchor='w',pady=4)
        def open_doubao():
            import webbrowser
            webbrowser.open('https://www.doubao.com/chat/')
            mb.showinfo('豆包账号网页','使用浏览器已登录账号；额度和模型以页面为准。当前工作站尚不支持网页自动上传、提交和下载。若要全自动，请选择豆包API。账号方式不会调用API扣费。',parent=form)
        ttk.Button(form,text='打开豆包账号网页',command=open_doubao).pack(anchor='w',pady=4)
        def open_client():
            import subprocess
            from desktop_doubao import launch
            launch()
            status.config(text='已打开本机豆包客户端，登录与生成状态以客户端显示为准。')
        ttk.Button(form,text='打开已登录豆包客户端',command=open_client).pack(anchor='w',pady=4)
        label(form,'对标视频（选填，可留空）',13,muted).pack(anchor='w',pady=(0,4))
        reference=tk.StringVar(value=config.get('创作参考视频',''))
        ttk.Entry(form,textvariable=reference,width=65).pack(fill='x')
        def pick_video():
            value=fd.askopenfilename(title='选择创作参考视频',filetypes=[('视频','*.mp4 *.mov *.mkv *.webm *.m4v')],parent=form)
            if value:reference.set(value)
        ttk.Button(form,text='添加对标视频（选填）',command=pick_video).pack(anchor='w',pady=8)
        ttk.Button(form,text='清空视频 · 仅用图片',command=lambda:reference.set('')).pack(anchor='w',pady=(0,8))
        images_changed=[False]
        images=list(config.get('创作参考图片') or config.get('固定参考图') or config.get('产品图片',[]))
        image_note=label(form,f'已选 {len(images)} 张图片；第一张为产品三视图',13,muted);image_note.pack(anchor='w')
        def pick_images():
            values=fd.askopenfilenames(title='选择1–9张图片，先选产品图，再选食材/场景图',filetypes=[('图片','*.png *.jpg *.jpeg *.webp')],parent=form)
            if values:
                images_changed[0]=True;images[:]=values;image_note.config(text=f'已选 {len(images)} 张；第一张：{Path(images[0]).name}')
        ttk.Button(form,text='更换参考图片',command=pick_images).pack(anchor='w',pady=8)
        label(form,'本版创意方向（产品结构和动作规范不会重写）',14,ink).pack(anchor='w',pady=(12,4))
        brief=tk.StringVar(value=config.get('创作要求','大冬瓜削皮，正常接触、滑动和薄皮分离。设计有吸引力但不夸大的口播。'))
        ttk.Entry(form,textvariable=brief,width=65).pack(fill='x')
        label(form,'视频时长',14,ink).pack(anchor='w',pady=(12,4))
        seconds_mode=tk.StringVar(value='随机20–30秒' if config.get('随机20到30秒') else '指定秒数' if config.get('创作指定秒数') else 'AI自动安排')
        ttk.Combobox(form,textvariable=seconds_mode,values=['随机20–30秒','AI自动安排','指定秒数'],state='readonly').pack(anchor='w')
        seconds_var=tk.StringVar(value=str(config.get('创作指定秒数') or 10))
        ttk.Spinbox(form,from_=1,to=30,increment=1,textvariable=seconds_var,width=12).pack(anchor='w',pady=6)
        label(form,'指定1–30秒；改变固定版时长会重新优化镜头与口播，旧版保留。',12,muted).pack(anchor='w')
        unlock=tk.BooleanVar(value=config.get('创作允许重新设计',False))
        ttk.Checkbutton(form,text='已有满意优胜版时，仍重新设计时长、场景和口播',variable=unlock).pack(anchor='w',pady=12)
        label(form,'API创作使用 DeepSeek 和所选视频渠道；每版单独计费。\nAI选择1–30秒，不保证流量。生成后AI检查当前成片并给出提示词建议，满意后由你固定。',12,muted).pack(anchor='w')
        def apply():
            if reference.get().strip() and not Path(reference.get().strip()).is_file():return mb.showerror('创作设置','选填的视频不存在，请更换或清空；图片创作不需要视频。',parent=form)
            if not images:return mb.showerror('创作设置','请选择产品参考图片。',parent=form)
            try:
                from creative_versions import duration_setting
                seconds=duration_setting({'创作指定秒数':seconds_var.get() if seconds_mode.get()=='指定秒数' else None})
            except ValueError as error:return mb.showerror('创作时长',str(error),parent=form)
            if provider.get()!='RunningHub' and seconds_mode.get()=='随机20–30秒':return mb.showerror('时长','20–30秒随机目前用于RunningHub H3；豆包2.0请选择4–15秒。',parent=form)
            if provider.get() in ('豆包API','豆包网页登录') and seconds is not None and (not 4<=seconds<=15 or seconds!=int(seconds)):return mb.showerror('豆包时长','Seedance 2.0请选择4–15整数秒；AI自动默认10秒。',parent=form)
            current=read(HOME/'自动工作.local.json');current.update({'随机20到30秒':seconds_mode.get()=='随机20–30秒','视频生成渠道':provider.get(),'豆包账号模型':account_model.get(),'豆包模型':model.get().strip(),'创作参考视频':reference.get(),'创作参考图片':images,'创作要求':brief.get(),'创作允许重新设计':unlock.get(),'创作指定秒数':seconds});
            if images_changed[0]:current['九图模式']=False
            save(HOME/'自动工作.local.json',current)
            dialog.destroy()
            if run_after:launch_creative(reference.get(),images,brief.get(),unlock=unlock.get())
            else:status.config(text='创作参考已保存，下次点击“一键创作1版”直接运行。')
        ttk.Button(form,text='保存并创作1版' if run_after else '保存创作设置',command=apply,style='Go.TButton').pack(anchor='e',pady=(16,0))

    def creative_download_references(urls):
        status.config(text=f'准备下载 {len(urls)} 个创作参考视频；下载后不会自动扣费生成。')
        def done(files,errors):
            if files:
                config=read(HOME/'自动工作.local.json');config['创作参考视频']=str(files[0]);config['创作参考视频列表']=[str(p) for p in files];save(HOME/'自动工作.local.json',config)
            message=f'已下载 {len(files)} 条参考，失败 {len(errors)} 条。'
            if files:message+=' 第一条已设为创作参考，可在“创作设置”更换，再点“一键创作1版”。'
            if errors:message+=' '+errors[0]
            status.config(text=message)
            (mb.showerror if not files else mb.showinfo)('创作参考下载',message,parent=win)
        def work():
            files=[];errors=[]
            for url in urls:
                folder=HOME/'创作参考下载'/hashlib.sha256(url.encode()).hexdigest()[:16]
                try:
                    existing=next((p for p in folder.glob('*') if p.suffix.lower() in ('.mp4','.mov','.mkv','.webm')),None)
                    path=existing or download_reference(url,folder,HOME/'runtime');probe(path);files.append(path)
                except Exception as error:
                    value=str(error)
                    errors.append('抖音下载需要有效的浏览器Cookie，目前未接入。' if 'cookies' in value.lower() else value[:220])
            win.after(0,done,files,errors)
        threading.Thread(target=work,daemon=True).start()

    def creative_import_link():
        url=simpledialog.askstring('下载创作参考','粘贴视频链接。只下载作为参考，不自动提交生成。',parent=win)
        if url:creative_download_references([url.strip()])

    def creative_import_document():
        filename=fd.askopenfilename(title='导入创作参考链接',filetypes=[('链接文档','*.txt *.rtf *.md *.csv *.docx')],parent=win)
        if not filename:return
        try:
            from link_documents import extract_links
            urls=extract_links(filename)
        except Exception as error:return mb.showerror('链接文档',str(error),parent=win)
        creative_download_references(urls)

    def one_click_creative():
        config_path=HOME/'自动工作.local.json'
        config=read(config_path)
        form=tk.Toplevel(win)
        form.title('快速创作')
        form.transient(win)
        form.grab_set()
        body=ttk.Frame(form,padding=20)
        body.pack(fill='both',expand=True)
        images=list(config.get('创作参考图片') or config.get('固定参考图') or config.get('产品图片',[]))
        images=[p for p in images if Path(p).is_file()]
        reference=tk.StringVar(value=config.get('创作参考视频',''))
        provider=tk.StringVar(value=config.get('视频生成渠道','RunningHub'))
        brief=tk.StringVar(value=config.get('创作要求',''))
        selected=ttk.Label(body,wraplength=500)
        def refresh():
            selected.config(text=f'已选 {len(images)} 张 · 产品图：{Path(images[0]).name}' if images else '还未选择产品图')
        def pick():
            product=fd.askopenfilename(title='先选产品图',parent=form,filetypes=[('图片','*.png *.jpg *.jpeg *.webp')])
            if not product:
                return
            other=fd.askopenfilenames(title='再选其他参考图，可取消跳过',parent=form,filetypes=[('图片','*.png *.jpg *.jpeg *.webp')])
            images[:]=list(dict.fromkeys((product,*other)))
            refresh()
        def pick_video():
            path=fd.askopenfilename(title='选择对标视频',parent=form,filetypes=[('视频','*.mp4 *.mov *.mkv *.webm')])
            if path:reference.set(path)
        ttk.Label(body,text='1. 选产品和参考图').pack(anchor='w')
        ttk.Button(body,text='选择图片',command=pick).pack(anchor='w',pady=5)
        selected.pack(anchor='w')
        refresh()
        video=ttk.Frame(body)
        video.pack(fill='x',pady=8)
        ttk.Button(video,text='添加对标视频（选填）',command=pick_video).pack(side='left')
        ttk.Button(video,text='清空',command=lambda:reference.set('')).pack(side='left',padx=6)
        ttk.Label(body,textvariable=reference,wraplength=500).pack(anchor='w')
        ttk.Label(body,text='2. 选生成平台，写一句想拍什么').pack(anchor='w',pady=(14,4))
        ttk.Combobox(body,state='readonly',values=['RunningHub','豆包API','豆包网页登录'],textvariable=provider).pack(fill='x')
        ttk.Entry(body,textvariable=brief,width=62).pack(fill='x',pady=7)
        def submit():
            channel=provider.get()
            if not 1<=len(images)<=9:
                return mb.showerror('快速创作','请选择 1–9 张参考图，第一张必须是产品图。',parent=form)
            ref=reference.get().strip()
            if ref and not Path(ref).is_file():
                return mb.showerror('快速创作','对标视频找不到，请重新选择或清空。',parent=form)
            if channel=='RunningHub' and not Path(config.get('云端配置') or '').is_file():
                path=fd.askopenfilename(title='首次绑定：选择已配置的 RunningHub 云端 JSON',parent=form,filetypes=[('JSON','*.json')])
                if not path:return
                config['云端配置']=path
            if channel!='豆包网页登录':
                for name in ('DEEPSEEK_API_KEY','RUNNINGHUB_API_KEY' if channel=='RunningHub' else 'DOUBAO_API_KEY'):
                    if not os.getenv(name):
                        key=simpledialog.askstring('本次 API 密钥',name+'（只在当前运行期间使用）',show='*',parent=form)
                        if not key or not key.strip():return
                        os.environ[name]=key.strip()
                if not mb.askyesno('确认生成 1 条',f'通过 {channel} 生成 1 条视频，可能消耗额度。继续？',parent=form):
                    return
            config.update({'视频生成渠道':channel,'创作参考图片':images,'创作参考视频':ref,'创作要求':brief.get(),
                           '九图模式':False,'随机20到30秒':channel=='RunningHub',
                           '创作指定秒数':None if channel=='RunningHub' else 15})
            save(config_path,config)
            form.destroy()
            launch_creative(ref or None,images,brief.get(),unlock=config.get('创作允许重新设计',False))
        ttk.Button(body,text='3. 确认并创作 1 条',command=submit,style='Go.TButton').pack(anchor='e',pady=(14,0))

    def optimize_creative(batch):
        job_file=batch/'创作任务.json'
        config=read(HOME/'自动工作.local.json')
        job=read(job_file) if job_file.exists() else {}
        reference=job.get('参考视频') if job else config.get('创作参考视频') or None
        latest=batch/'AI单片检查最新.json'
        if not latest.exists():
            status.config(text='先由AI检查这条成片，完成后进入提示词优化…')
            def checked(error):
                if error:mb.showerror('AI检查成片',error,parent=win)
                else:optimize_creative(batch)
            def inspect_work():
                try:
                    from creative_versions import inspect_current
                    inspect_current(batch);win.after(0,checked,None)
                except Exception as error:win.after(0,checked,str(error))
            threading.Thread(target=inspect_work,daemon=True).start()
            return
        initial=''

        if latest.exists():
            report=read(Path(read(latest)['数据']))
            initial='；'.join(f"{x.get('start')}–{x.get('end')}秒：{x.get('problem')}；{x.get('suggestion')}" for x in report.get('issues',[]))
        feedback=simpledialog.askstring('优化生成下一版','填写本版问题与希望保留的优点。将根据AI对当前成片的检查意见优化提示词并生成下一版；不做版本对比，产品身份和动作规范保持固定。',initialvalue=initial,parent=win)
        if feedback:launch_creative(reference,job.get('图片') or config.get('创作参考图片') or config.get('固定参考图',[]),job.get('创意要求') or config.get('创作要求',''),parent=batch,feedback=feedback,unlock=True)

    def compare_creative_selected():
        selected=queue.selection()
        if len(selected)!=1 or selected[0] not in queue_paths:return mb.showinfo('版本对比','先选择一条已完成任务。',parent=win)
        batch=queue_paths[selected[0]]
        latest=batch/'AI单片检查最新.json'
        if latest.exists():return webbrowser.open(Path(read(latest)['报告']).as_uri())
        status.config(text='AI正在检查当前成片并提出提示词优化建议…')
        def done(path,error):
            if error:mb.showerror('AI检查成片',error,parent=win)
            else:
                status.config(text='AI检查完成，查看意见后可优化提示词生成下一版。');webbrowser.open(path.as_uri())
        def work():
            try:
                from creative_versions import inspect_current
                report=inspect_current(batch);win.after(0,done,report,None)
            except Exception as error:win.after(0,done,None,str(error))
        threading.Thread(target=work,daemon=True).start()

    creative_row=panel(input_area)
    creative_row.pack(fill='x',before=input_buttons,pady=(0,10))
    def generate_current():
        from creative_versions import key
        config=read(HOME/'自动工作.local.json')
        images=config.get('创作参考图片') or config.get('固定参考图') or config.get('产品图片',[])
        if not images:
            return status.config(text='当前方案缺少产品图，请先在「AI一键换产品」保存产品。')
        if len(images)>9 or any(not Path(p).is_file() for p in images):
            return status.config(text='当前方案的图片缺失或超过9张，请在「更换图片与提示词」更新。')
        channel=config.get('视频生成渠道','RunningHub')
        if channel not in ('RunningHub','豆包API'):
            return mb.showinfo('选择生成渠道','一键生成支持 RunningHub 和豆包 API。请先在渠道栏选择其中一个。',parent=win)
        if channel=='RunningHub' and not Path(config.get('云端配置') or '').is_file():
            return status.config(text='当前产品还没有绑定 RunningHub 工作流，请先在设置中绑定一次。')
        try:
            key('DeepSeek')
            key('Doubao' if channel=='豆包API' else 'RunningHub')
        except ValueError as error:
            return status.config(text=str(error)+' 请在 API 连接中心配置。')
        ref=config.get('创作参考视频') or None
        if ref and not Path(ref).is_file():
            return status.config(text='已保存的参考视频找不到，请在创作设置中清空或更换。')
        try:
            count=int(batch_count.get())
            if not 1<=count<=1000:raise ValueError()
        except ValueError:
            return status.config(text='本批生成条数请填写1–1000。')
        config['单击生成条数']=count
        save(HOME/'自动工作.local.json',config)
        queued=0
        for _ in range(count):
            if not launch_creative(ref,list(images),config.get('创作要求',''),unlock=config.get('创作允许重新设计',False)):
                break
            queued+=1
        status.config(text=f'{channel} 已启动 {queued}/{count} 条任务，请在任务进度查看结果。')
    batch_count=tk.StringVar(value=str(read(HOME/'自动工作.local.json').get('单击生成条数',1)))
    batch_controls=panel(input_area)
    batch_controls.pack(fill='x',before=creative_row,pady=(0,8))
    label(batch_controls,'本批生成条数',13,ink).pack(side='left')
    ttk.Spinbox(batch_controls,from_=1,to=1000,textvariable=batch_count,width=6).pack(side='left',padx=8)
    generate_button=button(creative_row,'一键创作',generate_current,'Go',16)
    generate_button.pack(side='left')
    button(creative_row,'快速创作',generate_current,'Soft').pack(side='left',padx=6)
    def open_lazy_mode():
        current=read(HOME/'自动工作.local.json')
        if not current.get('创作参考图片'):
            mb.showinfo('先创建产品','请先上传产品图，生成两套提示词，再开启懒人模式。',parent=win)
            return replace_product_with_ai()
        from lazy_mode import open_dialog
        open_dialog(win,HOME)
    button(creative_row,'小白懒人模式',open_lazy_mode,'Soft').pack(side='left',padx=8)
    def replace_product_with_ai():
        from product_replacement import open_dialog
        def saved(identity,result):
            profile_name.set(identity)
            category_var.set(result['category']);model_var.set(result['model']);type_var.set(result['video_type']);refresh_profiles()
            status.config(text='已切换新产品：'+result['model']+'，参考图、H3和豆包模板已同步保存。')
            input_hint.config(text='H3随机20–30秒；豆包API与客户端固定15秒。')
        open_dialog(win,HOME,saved)
    button(creative_row,'AI一键换产品',replace_product_with_ai,'Soft').pack(side='left',padx=8)
    def edit_current_assets():
        config=read(HOME/'自动工作.local.json')
        if not config.get('固定模板配置'):
            return replace_product_with_ai()
        form=tk.Toplevel(win);form.title('更换图片与提示词');form.geometry('720x660')
        body=ttk.Frame(form,padding=18);body.pack(fill='both',expand=True)
        images=list(config.get('创作参考图片') or config.get('固定参考图') or config.get('产品图片',[]))
        selected=tk.Listbox(body,height=6,selectmode='extended')
        def refresh():
            selected.delete(0,'end')
            for i,path in enumerate(images,1):selected.insert('end',f'{i:02}  {Path(path).name}')
        ttk.Label(body,text='参考图按顺序上传，第一张锁定产品身份').pack(anchor='w')
        selected.pack(fill='x',pady=8);refresh()
        tools=ttk.Frame(body);tools.pack(fill='x')
        def replace():
            form.destroy()
            replace_product_with_ai()
        def remove():
            for i in reversed(selected.curselection()):images.pop(i)
            refresh()
        ttk.Button(tools,text='更换整套图片',command=replace).pack(side='left')
        ttk.Button(tools,text='移除选中图片',command=remove).pack(side='left',padx=8)
        ttk.Label(body,text='本轮提示词与画面要求（按图片编号填写）').pack(anchor='w',pady=(16,6))
        text=tk.Text(body,wrap='word',height=13,undo=True)
        text.pack(fill='both',expand=True)
        field='豆包固定模板配置' if config.get('视频生成渠道') in ('豆包API','豆包网页登录') else '固定模板配置'
        meta=Path(config.get(field) or config['固定模板配置'])
        text.insert('1.0',(meta.parent/read(meta)['文件']).read_text('utf-8'))
        def load():
            filename=fd.askopenfilename(title='导入提示词',parent=form,filetypes=[('文本','*.txt *.md')])
            if filename:
                text.delete('1.0','end');text.insert('1.0',Path(filename).read_text('utf-8-sig'))
        ttk.Button(body,text='导入提示词文件',command=load).pack(anchor='w',pady=6)
        optimized_seconds=[None]
        optimization_note=tk.StringVar(value='随机20–30秒，优化后回填文本。')
        def optimize_prompt():
            reference=text.get('1.0','end-1c')
            if not reference.strip():return mb.showerror('提示词','请先填写参考提示词。',parent=form)
            if not os.getenv('DEEPSEEK_API_KEY'):
                key=simpledialog.askstring('DeepSeek API','输入本次密钥',show='*',parent=form)
                if not key:return
                os.environ['DEEPSEEK_API_KEY']=key.strip()
            if not mb.askyesno('优化提示词','将把当前提示词与参考图发送至 DeepSeek，可能消耗额度。继续？',parent=form):return
            images_snapshot=list(images)
            optimize_button.configure(state='disabled');optimization_note.set('DeepSeek 正在优化…')
            def done(result,error):
                if not form.winfo_exists():return
                optimize_button.configure(state='normal')
                if error:return mb.showerror('优化失败',error,parent=form)
                prompt,seconds=result
                text.delete('1.0','end');text.insert('1.0',prompt)
                optimized_seconds[0]=seconds;optimization_note.set(f'已优化为 {seconds} 秒，保存后用于本版创作。')
            def worker():
                try:
                    from deepseek_prompt_edit import optimize
                    result=optimize(reference,images_snapshot,HOME)
                    win.after(0,done,result,None)
                except Exception as error:win.after(0,done,None,str(error))
            threading.Thread(target=worker,daemon=True).start()
        optimize_button=ttk.Button(body,text='DeepSeek 优化 · 随机20–30秒',command=optimize_prompt)
        optimize_button.pack(anchor='w',pady=4)
        ttk.Label(body,textvariable=optimization_note).pack(anchor='w')

        redesign=tk.BooleanVar(value=True)
        ttk.Checkbutton(body,text='本次按新素材重新策划，不复用旧的固定优胜版',variable=redesign).pack(anchor='w')
        def apply():
            if not images or any(not Path(path).is_file() for path in images):
                return mb.showerror('素材','请选择有效的产品图和参考图。',parent=form)
            current=read(HOME/'自动工作.local.json')
            current.update({'创作参考图片':images,'产品图片':images,'固定参考图':images,
                            '产品合图':images[0],'九图模式':False,'创作要求':text.get('1.0','end-1c'),
                            '创作允许重新设计':redesign.get()})
            if optimized_seconds[0] is not None:
                current.update({'随机20到30秒':True,'创作指定秒数':None})
            from product_profiles import save_profile
            provider=current.get('视频生成渠道','RunningHub')
            field='豆包固定模板配置' if provider in ('豆包API','豆包网页登录') else '固定模板配置'
            meta=Path(current.get(field) or current['固定模板配置'])
            data=read(meta);prompt=text.get('1.0','end-1c')
            (meta.parent/data['文件']).write_text(prompt,encoding='utf-8')
            data['SHA256']=hashlib.sha256(prompt.encode()).hexdigest();save(meta,data)
            current.update(save_profile(HOME,current['当前产品方案'],current))
            save(HOME/'自动工作.local.json',current)
            status.config(text='当前产品素材和提示词已更新，点快速创作可生成新版。')
            form.destroy()
        ttk.Button(body,text='保存当前素材和提示词',command=apply,style='Go.TButton').pack(anchor='e',pady=8)
    button(creative_row,'更换图片与提示词',edit_current_assets,'Soft').pack(side='left',padx=8)



    channel_row=panel(input_area)
    channel_row.pack(fill='x',pady=(8,0))
    current_channel=tk.StringVar(value=read(HOME/'自动工作.local.json').get('视频生成渠道','RunningHub'))
    channel_note=label(channel_row,'',12,muted)
    channel_buttons={}
    def switch_api(name):
        config=read(HOME/'自动工作.local.json')
        config['视频生成渠道']=name
        config['随机20到30秒']=name=='RunningHub'
        if name=='豆包API':
            config['创作指定秒数']=15
        elif config.get('创作指定秒数',0)==10:
            config['创作指定秒数']=None
        save(HOME/'自动工作.local.json',config)
        current_channel.set(name)
        for key,control in channel_buttons.items():
            control.configure(style=('Go' if key==name else 'Soft')+'.TButton')
        channel_note.config(text='当前：'+name+(' · 随机20–30秒' if name=='RunningHub' else ' · 固定15秒'))
    for name,title in [('RunningHub','RunningHub H3'),('豆包API','豆包 API')]:
        control=button(channel_row,title,lambda n=name:switch_api(n),'Soft')
        channel_buttons[name]=control
        control.pack(side='left',padx=(0,8))
    def configure_api():
        form=tk.Toplevel(win);form.title('API 连接中心');form.configure(bg=base,padx=20,pady=18)
        tabs=ttk.Notebook(form);tabs.pack(fill='both',expand=True)
        entries={}
        for title,variable,description in [
            ('RunningHub','RUNNINGHUB_API_KEY','H3 云端工作流 · 产品图与宫格自动上传'),
            ('豆包 API','DOUBAO_API_KEY','火山方舟视频生成 · 按模型权限调用'),
            ('DeepSeek','DEEPSEEK_API_KEY','素材理解与提示词策划')]:
            page=panel(tabs,base,padx=18,pady=18);tabs.add(page,text=title)
            label(page,title,20,cyan,True).pack(anchor='w')
            label(page,description,12,muted).pack(anchor='w',pady=(4,14))
            label(page,'API Key',13,ink,True).pack(anchor='w')
            value=tk.StringVar(value=os.getenv(variable,''))
            entry=ttk.Entry(page,textvariable=value,show='*',width=55)
            entry.pack(fill='x',pady=8)
            visible=tk.BooleanVar()
            ttk.Checkbutton(page,text='显示密钥',variable=visible,
                            command=lambda e=entry,v=visible:e.configure(show='' if v.get() else '*')).pack(anchor='w')
            note=label(page,'已在本次运行配置' if value.get() else '待配置',12,muted)
            note.pack(anchor='w',pady=12)
            def save_key(v=value,n=variable,l=note):
                text=v.get().strip()
                if not text:return mb.showerror('API 配置','请填写密钥。',parent=form)
                os.environ[n]=text;l.configure(text='已保存到本次运行环境 · 尚未做联网校验')
            button(page,'保存本次连接',save_key,'Go').pack(anchor='e')
            entries[title]=page
        selected='豆包 API' if current_channel.get()=='豆包API' else 'RunningHub'
        tabs.select(entries[selected])
        label(form,'密钥仅在当前工作站运行期间使用，关闭后需重新配置。',12,muted).pack(anchor='w',pady=(12,0))
    button(channel_row,'API 连接中心',configure_api,'Soft').pack(side='left')
    def use_doubao_desktop():
        from desktop_doubao import launch
        try:
            launch()
        except OSError as error:
            return mb.showerror('豆包桌面端',str(error),parent=win)
        config=read(HOME/'自动工作.local.json')
        config['视频生成渠道']='豆包网页登录'
        save(HOME/'自动工作.local.json',config)
        current_channel.set('豆包网页登录')
        for control in channel_buttons.values():control.configure(style='Soft.TButton')
        channel_note.config(text='当前：豆包桌面端')
        status.config(text='豆包已打开，快速创作会准备本次参考图与提示词发送包。')
    button(channel_row,'豆包桌面端',use_doubao_desktop,'Soft').pack(side='left',padx=6)
    def upload_and_generate():
        config=read(HOME/'自动工作.local.json')
        if config.get('视频生成渠道') not in ('RunningHub','豆包API'):
            return mb.showinfo('自动上传','请先选择一个 API 平台。',parent=win)
        values=fd.askopenfilenames(title='选择参考图（第一张为产品图，最多9张）',parent=win,
                                  filetypes=[('图片','*.png *.jpg *.jpeg *.webp')])
        if not values:return
        if len(values)>9:return mb.showerror('参考图','最多选择9张。',parent=win)
        if not mb.askyesno('上传并生成一条',f'将把这 {len(values)} 张图片上传到 {config["视频生成渠道"]}，并调用策划和生成 API，可能消耗额度。继续？',parent=win):
            return
        config['创作参考图片']=list(values)
        config['九图模式']=False
        save(HOME/'自动工作.local.json',config)
        missing=[name for name in ('DEEPSEEK_API_KEY','RUNNINGHUB_API_KEY' if config['视频生成渠道']=='RunningHub' else 'DOUBAO_API_KEY') if not os.getenv(name)]
        if missing:
            configure_api()
            if any(not os.getenv(name) for name in missing):
                return mb.showinfo('自动上传','密钥尚未配置完成，素材已保留。',parent=win)
        if config['视频生成渠道']=='RunningHub' and not Path(config.get('云端配置') or '').is_file():
            return mb.showinfo('自动上传','请先在创作与生成设置绑定 RunningHub 工作流。素材已保存。',parent=win)
        launch_creative(config.get('创作参考视频') or None,list(values),config.get('创作要求',''),
                        unlock=config.get('创作允许重新设计',False))
    button(channel_row,'上传素材并生成',upload_and_generate,'Go').pack(side='left',padx=8)
    channel_note.pack(side='left',padx=8)
    selected=current_channel.get()
    for key,control in channel_buttons.items():
        control.configure(style=('Go' if key==selected else 'Soft')+'.TButton')
    channel_note.config(text='当前：'+selected)

    from product_profiles import catalog,VIDEO_TYPES
    profile_name=tk.StringVar(value=read(HOME/'自动工作.local.json').get('当前产品方案','削皮器'))
    from scroll_toolbar import create as scroll_toolbar
    product_card=panel(input_area,'#14382d',padx=16,pady=12)
    product_card.pack(fill='x',pady=(12,6))
    label(product_card,'产品方案',18,'#b1ffd0',True).pack(anchor='w',pady=(0,8))
    product_row=scroll_toolbar(product_card,'#14382d')
    category_var=tk.StringVar();model_var=tk.StringVar();type_var=tk.StringVar()
    selectors=[]
    class CardSelector:
        def __init__(self,parent,title,variable):
            self.variable=variable
            self.values=[]
            self.frame=panel(parent,'#14382d')
            self.frame.pack(side='left',padx=(0,6),pady=2)
            label(self.frame,title,11,muted).pack(anchor='w',pady=(0,2))
            self.button=button(self.frame,variable.get() or '选择'+title,self.open,'Soft',10)
            self.button.pack(fill='x')
            self.title=title
            variable.trace_add('write',lambda *_:self.button.configure(text=variable.get() or '选择'+title))
        def configure(self,values):
            self.values=list(values)
        def bind(self,*args):
            pass
        def open(self):
            dialog=tk.Toplevel(win);dialog.title('选择'+self.title);dialog.configure(bg=base,padx=18,pady=16)
            dialog.transient(win)
            label(dialog,self.title,20,ink,True).pack(anchor='w',pady=(0,12))
            query=tk.StringVar()
            ttk.Entry(dialog,textvariable=query,width=42).pack(fill='x',pady=(0,10))
            grid=panel(dialog,base);grid.pack(fill='both',expand=True)
            def render(*_):
                for child in grid.winfo_children():child.destroy()
                for i,value in enumerate(v for v in self.values if query.get().casefold() in v.casefold()):
                    def choose(v=value):
                        self.variable.set(v);refresh_profiles();dialog.destroy()
                    button(grid,value,choose,'Go' if value==self.variable.get() else 'Soft',18).grid(row=i//2,column=i%2,padx=4,pady=4,sticky='ew')
            query.trace_add('write',render);render()
    for title,variable in [('产品分类',category_var),('产品型号',model_var),('视频类型',type_var)]:
        selectors.append(CardSelector(product_row,title,variable))
    def refresh_profiles(event=None):
        rows=catalog(HOME);categories=sorted({r['分类'] for r in rows});selectors[0].configure(values=categories)
        if category_var.get() not in categories:category_var.set(categories[0] if categories else '')
        models=sorted({r['型号'] for r in rows if r['分类']==category_var.get()});selectors[1].configure(values=models)
        if model_var.get() not in models:model_var.set(models[0] if models else '')
        kinds=sorted({r['类型'] for r in rows if r['分类']==category_var.get() and r['型号']==model_var.get()});selectors[2].configure(values=kinds)
        if type_var.get() not in kinds:type_var.set(kinds[0] if kinds else '')
        match=next((r for r in rows if (r['分类'],r['型号'],r['类型'])==(category_var.get(),model_var.get(),type_var.get())),None)
        if match:profile_name.set(match['方案'])
    for box in selectors:box.bind('<<ComboboxSelected>>',refresh_profiles)
    current=next((r for r in catalog(HOME) if r['方案']==profile_name.get()),None)
    if current:category_var.set(current['分类']);model_var.set(current['型号']);type_var.set(current['类型'])
    refresh_profiles()
    def switch_profile():
        try:
            from product_profiles import switch
            config=switch(HOME,profile_name.get())
            status.config(text='已切换：'+category_var.get()+' / '+model_var.get()+' / '+type_var.get())
            input_hint.config(text='参考图、固定提示词和任务目录已切换；运行中任务保留原快照。')
        except Exception as error:mb.showerror('切换产品方案',str(error),parent=win)
    button(product_row,'切换方案',switch_profile,'Soft').pack(side='left',padx=10)
    def waiting_game():
        from waiting_game import open_game
        open_game(win)
    button(product_row,'等候小游戏',waiting_game,'Soft').pack(side='left',padx=6)
    def join_finished():
        selected=[queue_paths[k] for k in queue.selection() if k in queue_paths]
        clips=[]
        if selected:
            from creative_versions import video
            clips=[video(Path(p)) for p in selected];clips=[p for p in clips if p]
        if not clips:
            values=fd.askopenfilenames(title='选择要衔接的已生成视频（按选择顺序，保留全部原片）',filetypes=[('视频','*.mp4 *.mov *.mkv *.webm')],parent=win)
            clips=[Path(p) for p in values]
        if len(clips)<2:return mb.showinfo('一键衔接','请选择至少两条已完成视频，可在任务列表多选后点击。',parent=win)
        output=fd.asksaveasfilename(title='保存衔接成片',defaultextension='.mp4',initialfile='衔接成片.mp4',filetypes=[('MP4','*.mp4')],parent=win)
        if not output:return
        if Path(output).resolve() in [p.resolve() for p in clips]:return mb.showerror('衔接成片','输出不能覆盖原片。',parent=win)
        status.config(text=f'正在衔接{len(clips)}条视频，保留原声和全部原片…')
        def work():
            try:
                from finished_join import merge
                result=merge(clips,Path(output))
                win.after(0,lambda:status.config(text=f'已衔接完成：{result}'))
            except Exception as error:
                message=str(error);win.after(0,lambda:mb.showerror('衔接失败',message,parent=win))
        threading.Thread(target=work,daemon=True).start()
    join_button=button(product_row,'一键衔接成片',join_finished,'Soft')
    join_button.pack(side='left',padx=(0,12),before=product_row.winfo_children()[0])

    def save_typed_profile():
        category=simpledialog.askstring('保存三级方案','产品分类，例如削皮器、剪刀、美妆工具',initialvalue=category_var.get(),parent=win)
        if not category:return
        model=simpledialog.askstring('保存三级方案','具体产品或型号，例如蓝柄宽头削皮刀',initialvalue=model_var.get(),parent=win)
        if not model:return
        kind=simpledialog.askstring('保存三级方案','视频类型：功能演示、口播带货、剧情种草、使用教程、细节展示，也可自定义',initialvalue=type_var.get(),parent=win)
        if not kind:return
        try:
            from product_profiles import save_variant,switch
            identity=save_variant(HOME,category.strip(),model.strip(),kind.strip(),read(HOME/'自动工作.local.json'))
            switch(HOME,identity);category_var.set(category.strip());model_var.set(model.strip());type_var.set(kind.strip());refresh_profiles()
            status.config(text='当前参考图与提示词已另存为三级方案；新型号可在创作设置更换素材。')
        except Exception as error:mb.showerror('保存方案',str(error),parent=win)
    button(queue_footer,'保存分类／型号／视频类型',save_typed_profile,'Soft').pack(side='left',padx=8)
    def add_product_profile():
        form=tk.Toplevel(win);form.title('新增产品 · 自定义分类和型号');form.configure(bg=base,padx=24,pady=20);form.minsize(560,420)
        fields={}
        for title,default in [('产品分类',''),('产品型号',''),('视频类型','功能演示')]:
            label(form,title,13,ink).pack(anchor='w',pady=(10,4));value=tk.StringVar(value=default);fields[title]=value
            ttk.Entry(form,textvariable=value,width=52).pack(fill='x')
        images=[];template=[None];info=tk.StringVar(value='尚未上传参考图')
        ttk.Label(form,textvariable=info).pack(anchor='w',pady=12)
        def pick():
            values=fd.askopenfilenames(title='上传1–9张参考图，第一张为产品身份图',filetypes=[('参考图','*.png *.jpg *.jpeg *.webp')],parent=form)
            if values:
                if len(values)>9:return mb.showerror('参考图','最多9张。',parent=form)
                images[:]=values;info.set(f'已选 {len(images)} 张参考图')
        ttk.Button(form,text='上传产品参考图',command=pick).pack(anchor='w',pady=4)
        def pick_template():
            value=fd.askopenfilename(title='导入固定提示词（选填）',filetypes=[('提示词','*.txt')],parent=form)
            if value:template[0]=value;info.set('提示词：'+Path(value).name)
        ttk.Button(form,text='导入固定提示词（选填）',command=pick_template).pack(anchor='w',pady=4)
        label(form,'不导入时使用通用产品规范，仅按参考图展示已确认功能。',11,muted).pack(anchor='w',pady=6)
        def submit():
            try:
                import uuid
                category,model,kind=[fields[k].get().strip() for k in ['产品分类','产品型号','视频类型']]
                if not images:raise ValueError('请先上传产品参考图。')
                if any(not v or len(v)>60 for v in [category,model,kind]):raise ValueError('分类、型号和视频类型请填写1–60字。')
                text=Path(template[0]).read_text('utf-8-sig') if template[0] else ('subject_definitions: <Subject 1> is the single product shown in <Picture 1>. Preserve its exact shape, dimensions, colors and visible structure. Other uploaded images are static context references, never animate their sheet layout.\nsummary: Realistic product demonstration.\nPhysical action rules: Use only visible and user-confirmed product functions. Maintain plausible contact, force, hand anatomy, object continuity and safe stable support. Do not invent mechanisms or capabilities.\noverall_soundscape: Natural Mandarin voiceover, synchronized realistic action sounds, no subtitles.')
                if any(v not in text for v in ['subject_definitions:','summary:','Physical action rules:']):raise ValueError('导入提示词须含subject_definitions、summary和Physical action rules。')
                folder=HOME/'产品档案'/uuid.uuid4().hex;folder.mkdir(parents=True)
                (folder/'固定提示词.txt').write_text(text,encoding='utf-8');save(folder/'模板配置.json',{'文件':'固定提示词.txt','SHA256':hashlib.sha256(text.encode()).hexdigest(),'变量':{}})
                config=read(HOME/'自动工作.local.json')
                for key in ['豆包固定模板配置','产品专属双模板','固定分镜指定文件','固定分镜说明','九图产品图','九图酒瓶图','九图Logo图','水果参考图库','固定图文批次','Logo细节图']:config.pop(key,None)
                config.update({'九图模式':False,'产品':model,'产品图片':list(images),'固定参考图':list(images),'创作参考图片':list(images),'固定模板配置':str(folder/'模板配置.json'),'创作要求':'按参考图与已确认功能设计自然演示和口播。','创作功能规则':model,'创作参考视频':''})
                from product_profiles import save_variant,switch
                identity=save_variant(HOME,category,model,kind,config);switch(HOME,identity)
                profile_name.set(identity);category_var.set(category);model_var.set(model);type_var.set(kind);refresh_profiles();form.destroy();status.config(text='新产品已保存并切换，可继续调整创作设置。')
            except (OSError,ValueError) as error:mb.showerror('新增产品',str(error),parent=form)
        ttk.Button(form,text='保存并切换产品',command=submit,style='Go.TButton').pack(anchor='e',pady=16)
    button(product_row,'＋ 上传新产品',replace_product_with_ai,'Go').pack(side='left',padx=8)
    button(queue_footer,'新增产品方案',replace_product_with_ai,'Soft').pack(side='left',padx=8)

    def open_error_report():
        selected=queue.selection()
        if len(selected)!=1 or selected[0] not in queue_paths:return
        path=queue_paths[selected[0]]/'错误报告.txt'
        if path.exists():open_path(str(path))
        else:mb.showinfo('错误报告','这条任务暂无错误报告。',parent=win)
    button(queue_footer,'查看错误报告',open_error_report,'Plain').pack(side='left',padx=8)


    def review_prompt(good,batch_override=None):
        selected=queue.selection()
        if batch_override is None and (len(selected)!=1 or selected[0] not in queue_paths):
            return mb.showinfo('提示词验收','先选择一条已完成的任务。',parent=win)
        batch=batch_override or queue_paths[selected[0]]
        task=batch/'RunningHub任务.json'
        if not task.is_file() or not (batch/CLIP/f"RunningHub_{read(task).get('taskId','')}.mp4").is_file():
            return mb.showinfo('提示词验收','先等成片下载完成，再观看并验收。',parent=win)
        if not good:
            return optimize_creative(batch)
        if good:
            try:
                from creative_versions import fix_winner
                folder=fix_winner(HOME,batch)
                status.config(text='已固定提示词，正在保存短视频并检查自动合并…')
                def deliver():
                    try:
                        from delivery import deliver_accepted
                        message=deliver_accepted(HOME,batch)
                    except Exception as error:
                        message='满意状态已保存，导出/合并未完成：'+str(error)
                    win.after(0,lambda:status.config(text=message))
                threading.Thread(target=deliver,daemon=True).start()
            except (OSError,ValueError,KeyError,StopIteration) as error:
                mb.showerror('固定提示词',str(error),parent=win)
            return
        audit_feedback=''
        latest_audit=batch/'AI检查最新.json'
        if latest_audit.is_file():
            try:
                audit=read(Path(read(latest_audit)['数据']))
                audit_feedback='；'.join(f"{issue['start']}–{issue['end']}秒：{issue['problem']}。建议：{issue['suggestion']}" for issue in audit.get('issues',[]) if issue.get('confidence') in ('high','medium'))
            except (OSError,ValueError,KeyError):
                pass
        feedback=simpledialog.askstring('继续优化','填写具体问题和时间点，例如 6 秒食材先掉落、刀刃后闭合。会调用 DeepSeek 修改提示词并自动提交 RunningHub 复测，产生新的生成费用。',initialvalue=audit_feedback,parent=win)
        if not feedback:
            return
        key=os.environ.get('DEEPSEEK_API_KEY','')
        if not key and sys.platform=='darwin':
            result=subprocess.run(['/usr/bin/security','find-generic-password','-s','H3Studio.DeepSeek','-a',os.environ.get('USER','user'),'-w'],capture_output=True,text=True)
            key=result.stdout.strip() if result.returncode==0 else ''
        if not key:
            return mb.showerror('继续优化','请先在生成设置配置 DeepSeek 密钥。',parent=win)

        status.config(text='DeepSeek 正在根据你的问题修改下一版提示词…')
        def done(path,error):

            if error:
                mb.showerror('继续优化',error,parent=win)
            else:
                try:
                    from regeneration import enqueue
                    config=read(HOME/'自动工作.local.json')
                    root=Path(config['素材目录'])
                    state=read(root/'自动队列.json')
                    parent_id=next(identity for identity,item in state.items() if item.get('批次') and Path(item['批次']).resolve()==batch.resolve())
                    info=read(batch/'记录.json')
                    source=next(batch/name for name in info['原片'] if Path(name).parts[0]==REF)
                    job,created=enqueue(root,parent_id,source,state,prompt_file=path)
                    status.config(text='优化稿已加入 RunningHub 复测队列。' if created else '已有复测任务，等待完成。')
                    if monitor_stop is None or monitor_stop.is_set():
                        automatic_work()
                except (OSError,ValueError,StopIteration,KeyError) as error:
                    mb.showerror('复测入队失败',str(error),parent=win)
        def work():
            try:
                from prompt_review import revise
                path=revise(batch,feedback,key)
                win.after(0,done,path,None)
            except Exception as error:
                win.after(0,done,None,str(error))
        threading.Thread(target=work,daemon=True).start()

    def show_audit_opinions(batch):
        latest=read(batch/'AI检查最新.json')
        report=read(Path(latest['数据']))
        form=tk.Toplevel(win)
        form.title('AI优化意见 · 确认后再生成')
        form.geometry('780x650')
        form.configure(bg=base)
        label(form,'先查看问题与修改建议',22,ink,True).pack(anchor='w',padx=20,pady=16)
        shell=panel(form,base)
        shell.pack(fill='both',expand=True,padx=20)
        text=tk.Text(shell,wrap='word',bg=base,fg=ink,font=font(14),padx=14,pady=14)
        scroll=ttk.Scrollbar(shell,orient='vertical',command=text.yview)
        scroll.pack(side='right',fill='y')
        text.pack(fill='both',expand=True)
        text.configure(yscrollcommand=scroll.set)
        lines=[str(report.get('summary','')),'']
        for issue in report.get('issues',[]):
            lines.append(f"{issue['start']}–{issue['end']}秒 [{issue.get('confidence','')}]\n问题：{issue['problem']}\n证据：{issue['evidence']}\n建议：{issue['suggestion']}\n")
        lines.append('检查依据是采样画面，声音未检查，完整动作需复核。')
        text.insert('1.0','\n'.join(lines))
        text.configure(state='disabled')
        bar=panel(form,base)
        bar.pack(fill='x',padx=20,pady=16)
        def proceed():
            form.destroy()
            review_prompt(False,batch)
        ttk.Button(bar,text='采用意见 · 编辑后优化生成',command=proceed,style='Go.TButton').pack(side='right')
        ttk.Button(bar,text='暂不生成',command=form.destroy,style='Soft.TButton').pack(side='right',padx=12)

    def audit_selected(regenerate=False):
        compare_creative_selected()

    def audio_selected():
        selected=queue.selection()
        if len(selected)!=1 or selected[0] not in queue_paths:
            return mb.showinfo('识别成片音频','先选择一条已下载的成片任务。',parent=win)
        batch=queue_paths[selected[0]]
        audio_button.configure(state='disabled')
        status.config(text='正在本机识别生成片口播并对比上一版音频…')
        def done(folder,error):
            audio_button.configure(state='normal')
            if error:
                status.config(text='音频识别未完成，原视频保留。')
                return mb.showerror('识别成片音频',error,parent=win)
            status.config(text='成片口播已识别，请试听核对疑似文字差异。')
            form=tk.Toplevel(win);form.title('成片音频 · 口播对比');form.geometry('780x640')
            body=tk.Text(form,wrap='word',font=font(14),padx=16,pady=16)
            scroll=ttk.Scrollbar(form,command=body.yview);scroll.pack(side='right',fill='y')
            body.configure(yscrollcommand=scroll.set);body.pack(fill='both',expand=True)
            body.insert('1.0',(folder/'口播对比.txt').read_text('utf-8'));body.configure(state='disabled')
            bar=ttk.Frame(form);bar.pack(fill='x',padx=16,pady=12)
            ttk.Button(bar,text='播放成片音频',command=lambda:open_path(str(folder/'成片音频.wav'))).pack(side='left')
            ttk.Button(bar,text='打开检查文件夹',command=lambda:open_path(str(folder))).pack(side='left',padx=12)
        def work():
            try:
                from audio_review import review
                folder,report=review(batch)
                win.after(0,done,folder,None)
            except Exception as error:win.after(0,done,None,str(error))
        threading.Thread(target=work,daemon=True).start()

    def preview_selected():
        selected=queue.selection()
        if len(selected)!=1 or selected[0] not in queue_paths:
            return mb.showinfo('预览成片','请选择一条已生成的任务。',parent=win)
        try:
            from video_preview import open_review
            batch=queue_paths[selected[0]]
            server,info=open_review(batch,command,
                lambda:win.after(0,review_prompt,True,batch),
                lambda:win.after(0,review_prompt,False,batch))
            preview_servers.append(server)
            status.config(text='成片预览已打开 · '+info)
        except (OSError,ValueError,RuntimeError,KeyError,StopIteration) as error:
            message=str(error) if isinstance(error,(ValueError,RuntimeError)) else '无法读取成片，请检查任务是否下载完成。'
            mb.showinfo('预览成片',message,parent=win)

    def open_comparison():
        compare_creative_selected()

    preview_servers=[]
    button(queue_footer,'预览成片',preview_selected,'Soft').pack(side='left',padx=(12,0))
    audio_button=button(queue_footer,'识别成片音频',audio_selected,'Soft')
    audio_button.pack(side='left',padx=(10,0))
    audit_retry_button=button(queue_footer,'AI看成片·优化建议',audit_selected,'Soft')
    audit_retry_button.pack(side='left',padx=(10,0))
    button(queue_footer,'查看AI检查意见',open_comparison,'Plain').pack(side='left',padx=(12,0))
    button(controls,'优化提示词·生成下一版',regenerate_selected,'Soft').pack(side='left',padx=(0,8))
    def resume_creative_selected():
        selected=queue.selection()
        if len(selected)!=1 or selected[0] not in queue_paths or not (queue_paths[selected[0]]/'创作任务.json').exists():return mb.showinfo('续查创作','请选择一条创作任务。',parent=win)
        from creative_versions import launch
        launch(HOME,queue_paths[selected[0]])
        status.config(text='正在续查原任务，不会重复提交已有任务。')
    button(queue_footer,'续查创作任务',resume_creative_selected,'Plain').pack(side='left',padx=(8,0))
    button(queue_footer,'删除任务及文件',delete_selected_task,'Plain').pack(side='left',padx=(8,0))
    def retain_and_clear_completed():
        config=read(HOME/'自动工作.local.json')
        status.config(text='正在保留单条与批量两份成片，校验后清理已完成任务…')
        def done(result,error):
            if error:mb.showerror('归档清理',error,parent=win)
            else:status.config(text=f'已归档并清理 {len(result)} 条完成任务；两份成片、固定参考图和提示词均已保留。')
        def work():
            try:
                from completed_cleanup import clean
                result=clean(HOME,Path(config['素材目录']));win.after(0,done,result,None)
            except Exception as error:win.after(0,done,None,str(error))
        threading.Thread(target=work,daemon=True).start()
    button(queue_footer,'归档并清理完成任务',retain_and_clear_completed,'Plain').pack(side='left',padx=(8,0))
    button(controls,'取消选中',lambda:cancel_jobs(False),'Soft').pack(side='left',padx=(0,8))
    button(controls,'取消全部',lambda:cancel_jobs(True),'Soft').pack(side='left',padx=(0,8))
    auto_button=button(controls,'自动工作',automatic_work,'Go')
    if read(HOME/'自动工作.local.json').get('制作模式')!='视频图片AI创作':auto_button.pack(side='left',padx=(8,0))
    watch_button=button(bar,'批量监听',batch_watch,'Go')
    watch_button.pack(side='left',padx=(8,0))
    # Wrap the complete action group into centered rows instead of a long scrolling strip.
    footer_children=list(queue_footer.winfo_children())
    for widget in footer_children:widget.pack_forget()
    for index,widget in enumerate(footer_children):
        widget.grid(row=index//4,column=index%4,padx=7,pady=6,sticky='ew')
    for column in range(4):queue_footer.columnconfigure(column,weight=1,uniform='footer_actions')
    install_particle_layers(win)
    win.after(0,draw_particles)
    win.update_idletasks()
    win.minsize(800,560)
    win.resizable(True,True)
    win.after(0,animate_status)
    win.geometry(f'{min(1180,win.winfo_screenwidth()-80)}x{min(860,win.winfo_screenheight()-100)}')

    if '--layout-test' in sys.argv:
        def check_layout():
            win.update_idletasks()
            for widget in (input_buttons,queue,footer_shell,status_row):
                assert widget.winfo_width()>100
                assert widget.winfo_rootx()>=win.winfo_rootx()
                assert widget.winfo_rootx()+widget.winfo_width()<=max(win.winfo_rootx()+win.winfo_width(),main.winfo_rootx()+main.winfo_width())
            assert notebook.index('end')==1
            print('PASS main import actions, task table, footer bounds and automatic-only navigation',flush=True)
            win.destroy()
        win.after(500,check_layout)
    elif '--ui-test' in sys.argv: win.after(350,win.destroy)
    elif (HOME/'自动工作.local.json').is_file() and read(HOME/'自动工作.local.json').get('自动启动'):
        win.after(500,automatic_work)
    win.mainloop()
if __name__=='__main__':
    if '--demo' in sys.argv: print(run(*demo()))
    else: gui()

