"""Export local repair requests, then resume from user-returned images."""
import hashlib
import json
import shutil
import webbrowser
from pathlib import Path


def directory(video,at):
    home=Path(__file__).resolve().parent
    video=Path(video)
    with video.open('rb') as stream:
        digest=hashlib.file_digest(stream,'sha256').hexdigest()
    identity=digest[:20]+'_'+str(round(at*1000))
    return home/'网页去字幕待办'/identity


def resolve(video,at,target,extract,detect):
    folder=directory(video,at)
    folder.mkdir(parents=True,exist_ok=True)
    original=folder/'原始帧.png'
    if not original.exists():
        extract(video,at,original)
    prompt='请只去除这张视频帧上的屏幕字幕和水印文字，修复遮挡背景。保持产品、实体Logo、手指、食材、切割位置、动作状态、构图和尺寸。不要添加文字，不要改变物体形状。请返回修复后的图片。'
    (folder/'网页修复说明.txt').write_text(prompt+'\n\n将返回图片另存为本目录下的「修复完成.png」或「修复完成.jpg」。工作台会自动复检并继续。',encoding='utf-8')
    if not any((folder/name).is_file() for name in ('修复完成.png','修复完成.jpg','修复完成.jpeg','修复完成.webp')):
        from codex_repair import repair
        repair(folder)
    returned=next((folder/name for name in ('修复完成.png','修复完成.jpg','修复完成.jpeg','修复完成.webp') if (folder/name).is_file()),None)
    state={'视频':str(video),'秒':at,'状态':'等待网页修复','回填目录':str(folder)}
    if returned:
        from PIL import Image
        try:
            with Image.open(returned) as image:image.verify()
            detected=detect(returned)
            approval=folder/'实物文字复核.json'
            if detected and approval.is_file():
                review=json.loads(approval.read_text('utf-8'))
                image_hash=hashlib.sha256(returned.read_bytes()).hexdigest()
                # Only exact, visually reviewed physical markings in this image may pass.
                if review.get('图片SHA256')==image_hash:
                    allowed=review.get('实物文字框',[])
                    detected=[box for box in detected if not any(
                        len(region)==4 and all(abs(a-b)<.002 for a,b in zip(box,region))
                        for region in allowed)]
            if detected:
                state['状态']='修复图仍有文字，请重新处理'
            else:
                with Image.open(returned) as image:image.convert('RGB').save(target)
                state['状态']='修复图复检通过'
                (folder/'状态.json').write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8')
                return {'时间':at,'处理':'网页修复后本机OCR复检通过','原始帧':str(original),'修复帧':str(returned)}
        except (OSError,ValueError):
            state['状态']='修复图尚未保存完成'
    (folder/'状态.json').write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8')
    raise ValueError('等待网页修复：'+str(folder))
