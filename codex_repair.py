"""Use the signed-in local Codex CLI and its built-in image tool, without API keys."""
import json
import os
import shutil
import subprocess
import time
from pathlib import Path


def repair(folder):
    folder=Path(folder).resolve()
    status_file=folder/'Codex修复状态.json'
    if status_file.exists():
        status=json.loads(status_file.read_text('utf-8'))
        if status.get('状态') in ('已发起','失败','完成'):
            return
    executable=shutil.which('codex')
    if not executable:
        bundled=Path('/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex')
        executable=str(bundled) if bundled.is_file() else None
    if not executable:
        raise ValueError('未找到本机 Codex，请安装并登录 Codex 后重试。')
    source=folder/'原始帧.png'
    target=folder/'修复完成.png'
    prompt=f"""修复附图上的屏幕字幕。先查看原始图片，再使用内置 image_gen 图片编辑工具去掉视频字幕和屏幕水印，恢复遮挡背景。保留产品本体和实体Logo、手、食材、动作状态、构图。不要用API，不要读取密钥，不要用绘图或传统算法假装修图。使用内置工具编辑后，把真实输出图片复制到 {target}。不要改动其他文件或删除原图。若没有图片编辑工具或生成失败，写出原因并停止。"""
    status={'状态':'已发起','开始时间':time.time()}
    status_file.write_text(json.dumps(status,ensure_ascii=False),encoding='utf-8')
    environment={key:value for key,value in os.environ.items() if not key.endswith('_API_KEY')}
    try:
        with (folder/'Codex修复日志.txt').open('w') as log:
            result=subprocess.run([executable,'exec','--skip-git-repo-check','--ephemeral',
                '--sandbox','workspace-write','-C',str(folder),'-i',str(source)],
                input=prompt,text=True,stdout=log,stderr=log,env=environment,timeout=600)
        if result.returncode or not target.is_file():
            raise ValueError('Codex 未返回修复图片，请查看待办目录中的修复日志。')
        from PIL import Image
        with Image.open(target) as image:image.verify()
        status['状态']='完成'
    except (OSError,ValueError,subprocess.TimeoutExpired) as error:
        status.update({'状态':'失败','原因':str(error)})
    status['结束时间']=time.time()
    status_file.write_text(json.dumps(status,ensure_ascii=False,indent=2),encoding='utf-8')
