"""Local text detection and conservative cropping, with retained raw frames."""
import json
import shutil
import subprocess
from pathlib import Path
from PIL import Image


def boxes(path):
    home=Path(__file__).resolve().parent
    executable=home/'runtime'/'caption_boxes'
    source=home/'caption_boxes.swift'
    if not executable.is_file() or executable.stat().st_mtime<source.stat().st_mtime:
        executable.parent.mkdir(exist_ok=True)
        subprocess.run(['swiftc',str(source),'-o',str(executable)],check=True,capture_output=True)
    result=subprocess.run([str(executable),str(path)],check=True,capture_output=True,text=True,timeout=30)
    return json.loads(result.stdout)


def clean_frame(video, at, target, extract):
    target=Path(target)
    raw_folder=target.parent/'原始帧'
    raw_folder.mkdir(exist_ok=True)
    raw=raw_folder/target.name
    extract(video,at,raw)
    detected=boxes(raw)
    with Image.open(raw) as image:
        if not detected:
            image.save(target)
            return {'时间':at,'处理':'未检测到文字','原始帧':str(raw)}
        top=max(0.,min(b[1] for b in detected)-.02)
        bottom=min(1.,max(b[3] for b in detected)+.02)
        if max(top,1-bottom)<.55:
            raise ValueError(f'{at:.2f} 秒字幕位于主要画面，无法安全裁剪，将保留原帧继续。')
        w,h=image.size
        region=(0,0,w,int(top*h)) if top>=1-bottom else (0,int(bottom*h),w,h)
        image.crop(region).save(target)
    if boxes(target):
        target.unlink(missing_ok=True)
        raise ValueError(f'{at:.2f} 秒去字幕后仍检测到文字，将保留原帧继续。')
    return {'时间':at,'处理':'裁剪后复检通过','原始帧':str(raw),'裁剪区域':region}


def reference_frame(video, at, target, extract):
    import uuid
    target=Path(target)
    errors=[]
    for offset in (0.,-.12,.12,-.25,.25):
        candidate=target.with_name(target.stem+'_'+uuid.uuid4().hex[:8]+target.suffix)
        try:
            result=clean_frame(video,max(0.,at+offset),candidate,extract)
            candidate.replace(target)
            journal=target.parent/'字幕处理记录.json'
            history=json.loads(journal.read_text()) if journal.exists() else []
            history.append(dict(result,输出帧=target.name))
            journal.write_text(json.dumps(history,ensure_ascii=False,indent=2),encoding='utf-8')
            return
        except (ValueError,subprocess.SubprocessError) as error:
            errors.append(str(error))
            candidate.unlink(missing_ok=True)
    # User policy: no Codex/web repair. Preserve the original if local cleanup fails.
    raw_folder=target.parent/'原始帧'
    raw_folder.mkdir(exist_ok=True)
    raw=raw_folder/('保留_'+target.stem+'.png')
    extract(video,max(0.,at),raw)
    with Image.open(raw) as image:image.convert('RGB').save(target)
    result={'时间':at,'处理':'本机无法安全去字幕，保留原帧继续；未调用Codex',
            '原始帧':str(raw),'可能含字幕':True,'本机处理说明':errors[-1:] }
    journal=target.parent/'字幕处理记录.json'
    history=json.loads(journal.read_text()) if journal.exists() else []
    history.append(dict(result,输出帧=target.name))
    journal.write_text(json.dumps(history,ensure_ascii=False,indent=2),encoding='utf-8')
