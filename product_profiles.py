"""Local product profiles never contain API credentials."""
import json,shutil,time
from pathlib import Path
FIELDS=['豆包固定模板配置','产品专属双模板','随机20到30秒','固定分镜指定文件','固定分镜说明','产品分类','产品型号','视频类型','创作允许重新设计','九图模式','九图产品图','九图酒瓶图','九图Logo图','水果参考图库','产品','平台','素材目录','产品图片','产品合图','Logo细节图','固定模板配置','固定图文批次','固定参考图','创作参考图片','创作要求','创作功能规则','创作参考视频','创作指定秒数']
def save_profile(home,name,config):
 folder=Path(home)/'产品方案'/name;folder.mkdir(parents=True,exist_ok=True)
 data={k:config[k] for k in FIELDS if k in config}
 # Snapshot mutable reference files and prompt rather than shared automatic sheet.
 for field in ['产品图片','固定参考图','创作参考图片']:
  paths=[]
  for i,value in enumerate(data.get(field,[])):
   src=Path(value)
   if src.is_file():
    dst=folder/(field+str(i)+src.suffix);shutil.copy2(src,dst) if src.resolve()!=dst.resolve() else None;paths.append(str(dst.resolve()))
  data[field]=paths
 if data.get('产品图片'):data['产品合图']=data['产品图片'][0]
 for field,stem in [('固定模板配置','固定'),('豆包固定模板配置','豆包固定')]:
  template=Path(data.get(field,''))
  if template.is_file():
   d=json.loads(template.read_text('utf-8'));src=template.parent/d['文件'];dst=folder/(stem+'提示词.txt');shutil.copy2(src,dst) if src.resolve()!=dst.resolve() else None;d['文件']=dst.name
   meta=folder/('模板配置.json' if field=='固定模板配置' else '豆包模板配置.json')
   meta.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf-8');data[field]=str(meta.resolve())
 (folder/'方案.local.json').write_text(json.dumps(data,ensure_ascii=False,indent=2));return data

def switch(home,name):
 home=Path(home);p=home/'自动工作.local.json';current=json.loads(p.read_text());target=json.loads((home/'产品方案'/name/'方案.local.json').read_text())
 for key in ['固定模板配置','产品合图']+(['豆包固定模板配置'] if target.get('豆包固定模板配置') else []):
  if not Path(target.get(key,'')).is_file():raise ValueError('方案素材缺失：'+key)
 for field in FIELDS:current.pop(field,None)
 current.update(target);current['自动启动']=False;current['创作参考视频']='';current['当前产品方案']=name
 p.write_text(json.dumps(current,ensure_ascii=False,indent=2));return current

VIDEO_TYPES=['功能演示','口播带货','剧情种草','使用教程','细节展示']
def catalog(home):
 home=Path(home);rows=[]
 for p in (home/'产品方案').glob('*/方案.local.json'):
  d=json.loads(p.read_text());name=d.get('产品',p.parent.name)
  category=d.get('产品分类') or ('削皮器' if '削皮' in name else '剪刀' if '剪' in name else '其他产品')
  rows.append({'方案':p.parent.name,'分类':category,'型号':d.get('产品型号',name),'类型':d.get('视频类型','功能演示')})
 return rows

def save_variant(home,category,model,kind,config):
 import hashlib
 for value in [category,model,kind]:
  if not value or len(value)>60:raise ValueError('分类、型号和视频类型不能为空，且不超过60字。')
 identity='方案_'+hashlib.sha256(json.dumps([category,model,kind],ensure_ascii=False).encode()).hexdigest()[:16]
 target=Path(home)/'产品方案'/identity/'方案.local.json'
 if target.exists():raise ValueError('此分类、型号和视频类型组合已经存在，请直接切换。')
 data=dict(config);data.update({'产品分类':category,'产品型号':model,'视频类型':kind,'产品':model,'素材目录':str(Path(home)/'自动投放'/identity)})
 save_profile(home,identity,data);return identity
