"""Small OS-specific operations used by the shared desktop UI."""
import os
import subprocess
import sys
from pathlib import Path


def open_path(path):
    if os.name == 'nt':
        os.startfile(str(path))
    else:
        subprocess.Popen(['/usr/bin/open', str(path)])


def save_service_key(service, secret):
    if sys.platform == 'darwin':
        result = subprocess.run(['/usr/bin/security', 'add-generic-password', '-U', '-s',
                                 'H3Studio.' + service, '-a', os.environ.get('USER', 'user'),
                                 '-w', secret], capture_output=True)
        if result.returncode:
            return result
    os.environ[service.upper() + '_API_KEY'] = secret
    return subprocess.CompletedProcess([], 0)


def ensure_config(home):
    import json
    home = Path(home)
    target = home/'自动工作.local.json'
    if not target.exists():
        target.write_text(json.dumps({'产品': '尚未选择产品', '平台': '通用',
            '素材目录': str(home/'自动投放'), '制作模式': '视频图片AI创作',
            '自动启动': False, '视频生成渠道': 'RunningHub',
            '随机20到30秒': True, '创作指定秒数': None}, ensure_ascii=False, indent=2), encoding='utf-8')
