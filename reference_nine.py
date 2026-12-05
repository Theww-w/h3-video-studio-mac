"""Persist selection before planning so image IDs and narration never drift."""
import secrets
from pathlib import Path

def select(config):
    pool=config.get('水果参考图库',[])
    if len(pool)<6:raise ValueError('九图模式至少需要6份果蔬参考图。')
    if config.get('固定提示词直出'):
        names=config.get('固定食材顺序',[])
        chosen=[next((x for x in pool if x['名称']==name),None) for name in names]
        if len(chosen)!=6 or any(x is None for x in chosen):raise ValueError('固定食材参考图缺失，未随机替换。')
    else:chosen=secrets.SystemRandom().sample(pool,6)
    if not config.get('固定提示词直出'):chosen.sort(key=lambda row:row['顺序'])
    color=choose_product(config)
    rows=[{'角色':'产品','名称':'削皮刀','文件':color['文件'],'颜色':color.get('名称','当前颜色')}]
    rows += [{'角色':'果蔬','名称':x['名称'],'英文':x['英文'],'文件':x['文件']} for x in chosen]
    rows += [{'角色':'酒瓶','名称':'皇冠盖酒瓶','文件':config['九图酒瓶图']},{'角色':'Logo','名称':'原品牌透明Logo','文件':config['九图Logo图']}]
    for i,row in enumerate(rows,1):
        if not Path(row['文件']).is_file():raise ValueError('参考图缺失：'+row['名称'])
        row['图片编号']=i
    return rows

def identity(guide,rows):
    product=guide.split('<Subject 2>',1)[0].split('summary:',1)[0].strip()
    product+='\nIngredient sheets each show three rotated views of ONE partially peeled ingredient. Preserve most remaining skin, existing narrow peeled tracks and small detached peel strips. These are identity views, not sequential action frames. Show ONE object per scene; continue onto an adjacent intact skin strip, never regrow an old peeled area. For large melons keep the cut section stable, rind up; do not peel the exposed flesh face.\n<Subject 2> is the produce set: '+', '.join(f'<Picture {r["图片编号"]}> {r["英文"]}' for r in rows if r['角色']=='果蔬')+'.\n'
    color=next((r.get('颜色') for r in rows if r.get('角色')=='产品'),None)
    if color:
        import re
        product=re.sub(r'blue-green|blue-handled|blue grip|blue handle', 'reference-colored', product, flags=re.I)
        product+='\nProduct handle color is ONLY the selected Picture 1: '+color+'. Keep this one color throughout; no color switching.\n'
    return product+'<Subject 3> is the upright amber glass bottle with a silver crimped crown cap in <Picture 8>. <Picture 9> is original transparent brand logo artwork, a small static mark only in the closing frame. No reference labels or grid layouts in the output.'


def choose_product(config):
    pool=config.get('产品颜色图库',[])
    if config.get('随机产品颜色') and pool:
        for row in pool:
            if not Path(row['文件']).is_file():raise ValueError('产品颜色图缺失：'+row['名称'])
        return dict(secrets.choice(pool))
    return {'名称':'当前颜色','文件':config.get('九图产品图') or config.get('产品合图')}
