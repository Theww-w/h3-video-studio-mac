"""Swap complete ingredient identity, not isolated nouns with stale attributes."""
import re
from narration_sync import FOODS
LOOKS={
 '苹果':('apple','ONE apple with its reference skin color, rounded shape and existing peeled tracks, held steady'),
 '梨':('pear','ONE pear with its reference pear-shaped outline, yellow-green skin and existing peeled tracks, held steady'),
 '芒果':('mango','ONE mango with its reference elongated curved shape, smooth skin and existing peeled tracks, held steady'),
 '西瓜':('watermelon','ONE watermelon section supported on its flat cut face, reference green rind facing up; exposed flesh is not peeled'),
 '冬瓜':('wax gourd','ONE wax gourd section supported on its flat cut face, reference green rind facing up; exposed flesh is not peeled'),
 '哈密瓜':('Hami melon','ONE Hami melon section supported on its flat cut face, reference netted rind facing up; exposed flesh is not peeled'),
 '南瓜':('pumpkin','ONE pumpkin section supported on its flat cut face, reference rind color and texture facing up; exposed flesh is not peeled')}
CONTACT='Only the TOP transverse peeling blade, spanning the two original outer corners, contacts the intact skin. Keep the full rigid head unchanged and both eye holes and enclosed smile-mouth opening clear of the skin; they are not cutters. Peel originates only at the TOP blade contact, never passes through a hole. Use a natural tilt of the original rigid tool, not a redesigned blade or elongated head.'
def apply(base,rows,shift=0):
    ingredients=[r for r in rows if r.get('角色')=='果蔬']
    if not ingredients:return base
    slots=[s for s in base['shots'] if any(re.search(pattern,s['visual'],re.I) for pattern in FOODS.values()) and re.search(r'peel|shav|rind|skin',s['visual'],re.I)]
    # A closing composition listing several foods is not a single-food action slot.
    slots=[s for s in slots if sum(bool(re.search(p,s['visual'],re.I)) for p in FOODS.values())==1]
    if len(slots)!=len(ingredients):raise ValueError('食材镜头与本次参考图数量不一致，未生成含混的轮换提示词。')
    for index,shot in enumerate(slots):
        row=ingredients[(index+shift)%len(ingredients)];name=row['名称']
        if name not in LOOKS:raise ValueError('尚未配置食材外观：'+name)
        english,shape=LOOKS[name];number=row['图片编号']
        shot['食材']=name;shot['参考图编号']=number
        shot['visual']=(f'Locked three-quarter overhead close-up in the same kitchen. Ingredient identity is ONLY <Picture {number}>: {shape}. '
          f'Show the {english} clearly before its name is spoken; keep this same object on screen for the whole line. '
          'Left hand stabilizes it away from the blade path; right hand uses the unchanged peeler from <Picture 1>. '
          'Start on one adjacent intact strip beside the reference existing peeled track. Blade contacts skin first, makes ONE short normal-speed pull, '
          'then one narrow thin shaving progressively separates AT THE BLADE and falls. Lift the tool slightly; the new exposed stripe remains. '
          'No fruit morphing, crossfade, replay or regrowth. '+CONTACT)
        shot['voiceover']=''
    return base
