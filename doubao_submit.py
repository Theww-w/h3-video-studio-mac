"""Read visible client state and submit once; ambiguous outcomes are never retried."""
import json,subprocess,time,hashlib,re
from pathlib import Path
from doubao_client import save
HOME=Path(__file__).parent

def screen(folder):
    code='ObjC.import("CoreGraphics"); var a=ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo(1,0))); JSON.stringify(a.filter(x=>(x.kCGWindowOwnerName==="豆包"||x.kCGWindowOwnerName==="Doubao")&&x.kCGWindowLayer===0&&x.kCGWindowBounds.Width>=900).map(x=>({id:x.kCGWindowNumber,bounds:x.kCGWindowBounds})))'
    r=subprocess.run(['osascript','-l','JavaScript','-e',code],capture_output=True,text=True,check=True);windows=json.loads(r.stdout)
    if len(windows)!=1:raise ValueError('请只保留一个豆包主窗口。')
    image=Path(folder)/f'提交核对-{time.time_ns()}.png';capture=subprocess.run(['/usr/sbin/screencapture','-x','-o','-l',str(windows[0]['id']),str(image)],capture_output=True)
    if capture.returncode or not image.is_file() or image.stat().st_size==0:raise ValueError('无法截图核对豆包，已停止自动操作，尚未发送。请在系统设置→隐私与安全性→屏幕与系统音频录制中开启小顽意或其启动程序，重启后使用核对并提交豆包草稿。')
    result=subprocess.run(['swift',str(HOME/'client_screen.swift'),str(image)],capture_output=True,text=True,timeout=40)
    if result.returncode:raise ValueError('读取豆包屏幕失败，请检查屏幕录制权限。')
    data=json.loads(result.stdout);data['bounds']=windows[0]['bounds'];save(Path(folder)/'客户端屏幕核对.json',data);return data

def verify(data,manifest):
    texts=[x['text'] for x in data['text']];joined=' '.join(texts)
    if '视频生成' not in joined:raise ValueError('未确认当前是视频生成模式，未提交。')
    seconds=int(manifest.get('秒数',manifest.get('时长',14)))
    if not re.search(rf'(?<!\d){seconds}\s*[s秒]',joined,re.I):raise ValueError(f'未确认豆包当前为{seconds}秒，请先在客户端设置{seconds}秒。')
    if re.search(r'\b\d{1,2}%|上传失败|重新上传',joined):raise ValueError('图片仍在上传或上传失败，未提交。')
    model=manifest.get('工作站模型偏好','')
    if model and model not in joined:raise ValueError('客户端模型与工作站偏好未核对一致，未提交。')
    if any(x in joined for x in ['购买','支付','充值','额度不足']):raise ValueError('客户端出现额度或支付提示，已停止。')
    return True

def submit(folder,dry_run=False):
    folder=Path(folder);m=json.loads((folder/'发送清单.json').read_text());marker=folder/'客户端提交意图.json'
    if marker.exists():raise ValueError('本任务已尝试提交，需核对客户端结果；禁止自动再次点击。')
    if m['状态']!='已填入客户端草稿，待目视核对':raise ValueError('需要先完成上传与文本校验。')
    verify(screen(folder),m)
    # Last text readback immediately before the only submit action; no Return sent before marker.
    prompt=folder/'固定提示词.txt'
    script='''on run argv
set expected to read (POSIX file (item 1 of argv)) as «class utf8»
set oldClipboard to the clipboard
tell application "Doubao" to activate
tell application "System Events" to tell process "Doubao"
keystroke "a" using command down
keystroke "c" using command down
delay 0.3
end tell
set actual to the clipboard as text
set the clipboard to oldClipboard
set AppleScript's text item delimiters to return
set pieces to text items of actual
set AppleScript's text item delimiters to linefeed
set actual to pieces as text
set AppleScript's text item delimiters to ""
if actual is not expected then error "草稿文本核对不一致，未发送。"
end run'''
    r=subprocess.run(['osascript','-',str(prompt)],input=script,text=True,capture_output=True,timeout=15)
    if r.returncode:raise ValueError(r.stderr[-300:])
    if dry_run:return {'状态':'提交前核对通过，未点击生成','已提交':False}
    save(marker,{'时间':time.time(),'状态':'即将单次提交','提示词SHA256':m['提示词SHA256']})
    subprocess.run(['osascript','-e','tell application "System Events" to tell process "Doubao" to key code 124','-e','tell application "System Events" to tell process "Doubao" to key code 36'],check=True,capture_output=True)
    m.update(状态='已点击发送，待核对生成状态',提交时间=time.time());save(folder/'发送清单.json',m)
    return m
