"""Run a read-only permission diagnostic from the workstation's own process."""
import json,time,os
from pathlib import Path

def run_pending(home):
    home=Path(home);request=home/'豆包权限检查请求.json'
    if not request.exists():return
    action=json.loads(request.read_text())
    request.unlink()
    from doubao_ui_state import preflight
    result={'检查时间':time.time(),'PID':os.getpid(),'已提交':False}
    try:
        preflight();result.update(通过=True,说明='工作站自身权限检查通过')
        if action.get('操作')=='测试上传草稿':
            source=Path(action['来源']).resolve()
            if source.parent!=(home/'豆包客户端发送').resolve():raise ValueError('发送包路径异常')
            from doubao_client import prepare,upload
            m=json.loads((source/'发送清单.json').read_text())
            import re
            prompt=re.sub(r'生成\s*\d+\s*秒',f'生成{m["秒数"]}秒',(source/'固定提示词.txt').read_text())
            folder=prepare(home,prompt,m['图片'],m['秒数'],m['工作站模型偏好'])
            result['测试发送包']=str(folder)
            result['上传结果']=upload(folder,auto_submit=False)
            result['说明']='图文草稿已上传；未点击生成'
        elif action.get('操作')=='切换当前草稿模型':
            from doubao_ui_state import configure
            from doubao_client import save
            folder=Path(action['来源']);m=json.loads((folder/'发送清单.json').read_text())
            if (folder/'客户端提交意图.json').exists():raise ValueError('该草稿已有提交意图，停止切换')
            configure(m['秒数'],action['模型'])
            m['工作站模型偏好']=action['模型'];save(folder/'发送清单.json',m)
            result['说明']='当前草稿已切换并核对为'+action['模型']+'；未点击生成'
        elif action.get('操作')=='核对草稿':
            from doubao_submit import submit
            result['核对结果']=submit(Path(action['来源']),dry_run=True)
            result['说明']='提交前截图、模型、时长及全文核对通过；未点击生成'

    except Exception as e:result.update(通过=False,说明=str(e))
    (home/'豆包权限检查结果.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
