"""Visible macOS Doubao draft uploader. Never submits generation or reads credentials."""
import hashlib,json,shutil,subprocess,time,fcntl,os,sys
from pathlib import Path

def save(path,data):
    path=Path(path);tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2));tmp.replace(path)

def prepare_fixed(home):
    home=Path(home);config=json.loads((home/'自动工作.local.json').read_text())
    if config.get('AI自由策划'):raise ValueError('当前为AI创作模式，请使用“想法创作·自动上传”；不会发送旧固定台词。')
    if config.get('豆包固定方案'):
        spec=json.loads(Path(config['豆包固定方案']).read_text())
        return prepare(home,Path(spec['提示词']).read_text(),spec['参考图'],spec['策划']['duration'],config.get('豆包账号模型','Seedance 2.0 Mini'))
    if not config.get('固定提示词直出'):raise ValueError('请先固定产品提示词，再发送到豆包客户端。')
    prompt=Path(config['全文固定提示词文件']);plan=json.loads(Path(config['固定分镜指定文件']).read_text())['策划']
    from reference_nine import select
    rows=select(config) if config.get('九图模式') else [{'文件':x,'名称':'参考图'} for x in config.get('创作参考图片',[])]
    return prepare(home,prompt.read_text(),rows,plan['duration'],config.get('豆包账号模型','Seedance 2.0 Mini'))

def prepare(home,prompt,rows,seconds,model):
    if not prompt.strip():raise ValueError('固定提示词为空。')
    if not 1<=len(rows)<=9:raise ValueError('参考图需为1–9张。')
    for row in rows:
        if not Path(row['文件']).is_file():raise ValueError('参考图缺失：'+row.get('名称',''))
    folder=Path(home)/'豆包客户端发送'/time.strftime('%Y%m%d-%H%M%S')
    folder=folder.with_name(folder.name+'-'+str(time.time_ns())[-6:]);images=folder/'参考图';images.mkdir(parents=True)
    bindings=[]
    for i,row in enumerate(rows,1):
        src=Path(row['文件']);dst=images/(f'{i:02d}'+src.suffix.lower());shutil.copy2(src,dst)
        bindings.append({'编号':i,'名称':row.get('名称','参考图'),'文件':str(dst.resolve()),'SHA256':hashlib.sha256(dst.read_bytes()).hexdigest()})
    (folder/'固定提示词.txt').write_text(prompt)
    manifest={'状态':'待上传','模式':'上传后核对并单次提交','秒数':seconds,'工作站模型偏好':model,'实际客户端模型':'本入口不切换模型，请以豆包界面为准','提示词SHA256':hashlib.sha256(prompt.encode()).hexdigest(),'图片':bindings,'创建时间':time.time(),'提醒':'当前客户端时长4–15秒。25秒H3提示词仅作为草稿上传，不能直接按当前时长提交。' if seconds>15 else ''}
    save(folder/'发送清单.json',manifest);return folder

def probe():
    result=subprocess.run(['/usr/bin/osascript','-e','tell application "System Events" to tell process "Doubao" to get {position, size} of front window'],capture_output=True,text=True,timeout=15)
    if result.returncode:raise ValueError('无法控制豆包：请开启小顽意/启动程序的辅助功能权限。'+result.stderr.strip()[-200:])
    return result.stdout.strip()

def upload(folder,auto_submit=True):
    folder=Path(folder).resolve();manifest=json.loads((folder/'发送清单.json').read_text())
    if manifest['状态']!='待上传':raise ValueError('这份发送包已处理或上次结果待核对，禁止自动重复上传；请新建发送包。')
    text=(folder/'固定提示词.txt').read_text()
    if hashlib.sha256(text.encode()).hexdigest()!=manifest['提示词SHA256']:raise ValueError('固定提示词被修改，停止上传。')
    for row in manifest['图片']:
        if hashlib.sha256(Path(row['文件']).read_bytes()).hexdigest()!=row['SHA256']:raise ValueError('参考图被修改，停止上传。')
    with (folder.parent/'客户端上传.lock').open('w') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise ValueError('另一个客户端上传正在运行，请等待完成。')
        subprocess.run(['/usr/bin/open','-a','Doubao'],check=True)
        probe()
        from doubao_ui_state import observe
        observe()  # Fail before any click when screen capture is unavailable.
        manifest.update(状态='上传中',开始时间=time.time());save(folder/'发送清单.json',manifest)
        try:
            result=subprocess.run(['/usr/bin/osascript',str(Path(__file__).with_name('doubao_upload.applescript')),str(folder/'参考图'),str(folder/'固定提示词.txt'),str(Path(__file__).with_name('doubao_click.js')),sys.executable,str(Path(__file__).with_name('doubao_ui_state.py')),str(manifest['秒数']),manifest['工作站模型偏好']],capture_output=True,text=True,timeout=100)
            if result.returncode:raise ValueError(result.stderr.strip()[-500:])
            manifest.update(状态='已填入客户端草稿，待目视核对',完成时间=time.time(),结果=result.stdout.strip())
        except Exception as error:
            manifest.update(状态='上传中断，需核对客户端；不会自动重试',错误=str(error),完成时间=time.time());raise
        finally:save(folder/'发送清单.json',manifest)
    if auto_submit:
        from doubao_submit import submit
        return submit(folder)
    return manifest

if __name__=='__main__':
    import sys
    folder=Path(sys.argv[1]) if len(sys.argv)>1 else prepare_fixed(Path(__file__).parent)
    print(json.dumps(upload(folder),ensure_ascii=False))
