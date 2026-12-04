import ast
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

from product_replacement import generate, save_and_switch, SECTIONS
from product_profiles import switch, save_profile
from PIL import Image


class ReplacementTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.home = Path(self.temp.name)
        self.image = self.home/'new.png'
        Image.new('RGB', (8, 8), 'green').save(self.image)
        (self.home/'自动工作.local.json').write_text(json.dumps({
            'API_TEST_SECRET': 'retain-only-in-main', '当前产品方案': 'old',
            '九图Logo图': 'old-logo.png', '水果参考图库': ['old-fruit.png'],
            '豆包固定模板配置': 'old-peeler-template.json'}), encoding='utf-8')
        self.result = dict(category='厨具', model='绿色剪刀', video_type='功能演示',
            observations='可见绿色手柄、金属刀刃。', uncertainties='具体用途需用户确认。',
            h3_prompt='\n'.join(s+': scissors <Picture 1>' for s in SECTIONS),
            doubao_prompt='15秒绿色剪刀 <Picture 1>，最后远景。')

    def tearDown(self):
        self.temp.cleanup()

    def read(self):
        return json.loads((self.home/'自动工作.local.json').read_text('utf-8'))

    def test_generate_uses_only_current_images_and_does_not_change_config(self):
        before = self.read()
        def fake(content, instruction, home):
            self.assertIn('20–30', instruction)
            self.assertIn('15秒', instruction)
            self.assertNotIn('old-peeler', str(content))
            return dict(self.result)
        result = generate(self.home, [self.image], ask_fn=fake)
        self.assertEqual(before, self.read())
        self.assertEqual(result['images'], [str(self.image.resolve())])

    def test_reject_invalid_image_number_without_switching(self):
        bad = dict(self.result, doubao_prompt='<Picture 9>')
        with self.assertRaises(ValueError):
            generate(self.home, [self.image], ask_fn=lambda *args: bad)
        self.assertEqual(self.read()['当前产品方案'], 'old')

    def test_save_switch_and_resnapshot_isolate_both_templates_and_images(self):
        first = dict(self.result, images=[str(self.image)])
        identity = save_and_switch(self.home, first)
        scissors = self.read()
        self.assertTrue(scissors['随机20到30秒'])
        self.assertIsNone(scissors['创作指定秒数'])
        self.assertNotIn('九图Logo图', scissors)
        self.assertNotIn('水果参考图库', scissors)
        self.assertEqual(scissors['API_TEST_SECRET'], 'retain-only-in-main')
        for field, prompt in [('固定模板配置', first['h3_prompt']), ('豆包固定模板配置', first['doubao_prompt'])]:
            meta = Path(scissors[field])
            data = json.loads(meta.read_text('utf-8'))
            self.assertEqual((meta.parent/data['文件']).read_text('utf-8'), prompt)
            self.assertEqual(data['SHA256'], hashlib.sha256(prompt.encode()).hexdigest())
        profile = self.home/'产品方案'/identity/'方案.local.json'
        self.assertNotIn('API_TEST_SECRET', json.loads(profile.read_text('utf-8')))
        save_profile(self.home, identity, scissors)
        other = dict(first, model='白色杯子', observations='白色杯体',
                     h3_prompt=first['h3_prompt'].replace('scissors', 'cup'), doubao_prompt='15秒杯子 <Picture 1>')
        second = save_and_switch(self.home, other)
        switch(self.home, identity)
        self.assertEqual(self.read()['产品'], '绿色剪刀')
        self.assertEqual(self.read()['豆包固定模板配置'], scissors['豆包固定模板配置'])
        switch(self.home, second)
        self.assertEqual(self.read()['产品'], '白色杯子')
        self.assertNotEqual(self.read()['豆包固定模板配置'], scissors['豆包固定模板配置'])
        for p in self.read()['创作参考图片']:
            self.assertTrue(Path(p).is_file())

    def test_switch_to_old_profile_clears_doubao_override(self):
        identity = save_and_switch(self.home, dict(self.result, images=[str(self.image)]))
        c = self.read()
        c.pop('豆包固定模板配置')
        c.pop('产品专属双模板')
        save_profile(self.home, 'legacy', c)
        switch(self.home, 'legacy')
        self.assertNotIn('豆包固定模板配置', self.read())
        self.assertNotIn('产品专属双模板', self.read())

    def test_real_job_creation_selects_channel_template_and_duration(self):
        from creative_versions import create
        from unittest.mock import patch
        result = dict(self.result, images=[str(self.image)])
        save_and_switch(self.home, result)
        global_templates = self.home/'提示词模板'
        global_templates.mkdir()
        (global_templates/'豆包.txt').write_text('STALE_PEELER_TEMPLATE', encoding='utf-8')
        graph = self.home/'graph.json'
        graph.write_text('{}', encoding='utf-8')
        cloud = self.home/'cloud.json'
        cloud.write_text(json.dumps({'graphFile': str(graph)}), encoding='utf-8')
        for provider in ('豆包API', '豆包网页登录', 'RunningHub'):
            config = self.read()
            config.update({'视频生成渠道': provider, '云端配置': str(cloud)})
            (self.home/'自动工作.local.json').write_text(json.dumps(config), encoding='utf-8')
            with patch('creative_versions.key', return_value='fake-test-only'), patch('doubao_skill.snapshot', return_value={}):
                batch = create(self.home, None, config['创作参考图片'], 'NEW_PRODUCT_ONLY')
            job = json.loads((batch/'创作任务.json').read_text('utf-8'))
            self.assertNotIn('STALE_PEELER_TEMPLATE', job['创意要求'])
            expected = result['h3_prompt'] if provider == 'RunningHub' else result['doubao_prompt']
            self.assertEqual((batch/'固定产品动作基线.txt').read_text('utf-8'), expected)
            if provider == 'RunningHub':
                self.assertIn(job['指定秒数'], range(20, 31))
            else:
                self.assertEqual(job['指定秒数'], 15)
                from creative_versions import prepare_graph, render
                self.assertIn('15秒绿色剪刀', render(expected, {'duration': 15}))
                with patch('narration_sync.contract', return_value=''), patch('seedance_2.prompt', side_effect=lambda text: text):
                    prepare_graph(batch, {'duration': 15}, '')
                outgoing = (batch/'H3参考包/本视频专属提示词.txt').read_text('utf-8')
                self.assertIn('15秒绿色剪刀', outgoing)
                self.assertNotIn('STALE_PEELER_TEMPLATE', outgoing)


if __name__ == '__main__':
    for name in ('studio.py', 'creative_versions.py', 'product_profiles.py', 'product_replacement.py'):
        ast.parse(Path(__file__).with_name(name).read_text('utf-8'))
    unittest.main()
