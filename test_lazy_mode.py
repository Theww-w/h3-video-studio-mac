import ast
import json
import threading
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from test_product_replacement import ReplacementTests
from product_replacement import save_and_switch
from creative_versions import read, save
import lazy_mode


class LazyTests(unittest.TestCase):
    setUp = ReplacementTests.setUp
    tearDown = ReplacementTests.tearDown
    read = ReplacementTests.read

    def setup_product(self, count=12):
        save_and_switch(self.home, dict(self.result, images=[str(self.image)]))
        graph = self.home/'graph.json'
        save(graph, {node: {'inputs': {}} for node in ('7', '14', '27', '9200', '9201', '99')})
        cloud = self.home/'cloud.json'
        save(cloud, {'graphFile': str(graph), 'workflowId': 'offline-test', 'outputNode': '99'})
        config = self.read()
        config['云端配置'] = str(cloud)
        save(self.home/'自动工作.local.json', config)
        sources = []
        for i in range(count):
            p = self.home/f'source-{i}.mp4'
            p.write_bytes(b'offline fixture')
            sources.append(p)
        return sources

    def prepare(self, limit=10):
        sources = self.setup_product()
        with patch('creative_versions.key', return_value='test-only'), patch('studio.probe', return_value=(20, {})):
            return lazy_mode.prepare(self.home, sources, 'RunningHub', limit)

    def fake_create(self, home, reference, images, brief, config_override=None):
        self.assertIsNotNone(config_override)
        batch = self.home/'任务'/Path(reference).stem
        batch.mkdir(parents=True)
        save(batch/'创作任务.json', {'root': str(self.home), 'identity': batch.name})
        return batch

    def fake_launch(self, home, batch):
        (batch/'clip.mp4').write_bytes(b'candidate')
        save(batch/'report.json', {'issues': [], 'limitations': ['仅采样检查，无法保证逐帧无问题。']})
        save(batch/'AI单片检查最新.json', {'数据': str(batch/'report.json')})
        return Mock(poll=Mock(return_value=0))

    def test_zero_quota_cannot_call_keys_or_submit(self):
        sources = self.setup_product()
        with patch('creative_versions.key') as key:
            with self.assertRaises(ValueError):
                lazy_mode.prepare(self.home, sources, 'RunningHub', 0)
            key.assert_not_called()

    def test_optional_video_creates_ten_image_only_tasks_without_probing_video(self):
        self.setup_product()
        with patch('creative_versions.key', return_value='test-only'), patch('studio.probe') as probe:
            folder = lazy_mode.prepare(self.home, [], 'RunningHub', 10)
            probe.assert_not_called()
        manifest = read(folder/'批次.json')
        self.assertEqual(manifest['参考模式'], '纯图片创作')
        self.assertEqual(len(manifest['条目']), 10)
        self.assertTrue(all(x['来源'] == '' and x['状态'] == '待处理' for x in manifest['条目']))
        calls = []
        def image_create(home, reference, images, brief, config_override=None):
            self.assertIsNone(reference)
            calls.append(reference)
            return self.fake_create(home, f'image-only-{len(calls)}', images, brief, config_override)
        with patch('creative_versions.create', side_effect=image_create), \
             patch('creative_versions.launch', side_effect=self.fake_launch), \
             patch('creative_versions.video', side_effect=lambda b: b/'clip.mp4' if (b/'clip.mp4').exists() else None), \
             patch('studio.probe', return_value=(20, {})), patch('finished_join.merge'):
            lazy_mode.run(folder, threading.Event())
        self.assertEqual(len(calls), 10)
        self.assertTrue(all(x['状态'] == '已完成' for x in read(folder/'批次.json')['条目']))

    def test_real_image_only_job_has_no_reference_video_for_both_apis(self):
        from creative_versions import create
        self.setup_product()
        for provider in ('RunningHub', '豆包API'):
            with patch('creative_versions.key', return_value='test-only'):
                folder = lazy_mode.prepare(self.home, [], provider, 1)
                snapshot = read(folder/'配置快照.json')
                with patch('doubao_skill.snapshot', return_value={}):
                    batch = create(self.home, None, snapshot['创作参考图片'], '', config_override=snapshot)
            job = read(batch/'创作任务.json')
            self.assertIsNone(job['参考视频'])
            self.assertTrue(job['图片'])
            self.assertFalse((batch/'01_对标视频').exists())
            self.assertEqual(job['指定秒数'], 15) if provider == '豆包API' else self.assertIn(job['指定秒数'], range(20, 31))

    def test_preflight_rejects_missing_workflow_and_client(self):
        sources = self.setup_product()
        config = self.read()
        config['云端配置'] = 'not-a-file'
        with patch('creative_versions.key', return_value='test-only'):
            with self.assertRaises(ValueError):
                lazy_mode.preflight(self.home, config, 'RunningHub', sources, 10)
            with self.assertRaises(ValueError):
                lazy_mode.preflight(self.home, config, '豆包网页登录', sources, 10)

    def test_twelve_inputs_ten_quota_and_frozen_product_snapshot(self):
        folder = self.prepare()
        manifest = read(folder/'批次.json')
        self.assertEqual(len(manifest['条目']), 12)
        self.assertEqual(sum(x['状态'] == '待处理' for x in manifest['条目']), 10)
        self.assertEqual(manifest['补生成上限'], 0)
        snapshot = read(folder/'配置快照.json')
        self.assertNotIn('API_TEST_SECRET', snapshot)
        for field in ('固定模板配置', '豆包固定模板配置'):
            self.assertTrue(Path(snapshot[field]).is_relative_to(folder))
        self.assertTrue(all(Path(p).is_relative_to(folder) for p in snapshot['创作参考图片']))

    def test_automatic_pipeline_respects_quota_merges_and_resume_no_resubmit(self):
        folder = self.prepare()
        def merge(clips, output):
            self.assertEqual(len(clips), 6)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b'preview')
        with patch('creative_versions.create', side_effect=self.fake_create) as create, \
             patch('creative_versions.launch', side_effect=self.fake_launch) as launch, \
             patch('creative_versions.video', side_effect=lambda b: b/'clip.mp4' if (b/'clip.mp4').exists() else None), \
             patch('studio.probe', return_value=(20, {})), patch('finished_join.merge', side_effect=merge) as join:
            lazy_mode.run(folder, threading.Event())
            self.assertEqual(create.call_count, 10)
            self.assertEqual(launch.call_count, 10)
            manifest = read(folder/'批次.json')
            self.assertEqual(manifest['候选秒数'], 120)
            self.assertTrue(Path(manifest['输出']).is_file())
            lazy_mode.run(folder, threading.Event())
            self.assertEqual(launch.call_count, 10)
            self.assertEqual(join.call_count, 1)

    def test_pause_prevents_first_submission(self):
        folder = self.prepare()
        stop = threading.Event()
        stop.set()
        with patch('creative_versions.create') as create:
            lazy_mode.run(folder, stop)
            create.assert_not_called()
        self.assertEqual(read(folder/'批次.json')['状态'], '已暂停')

    def test_unknown_paid_result_is_not_retried(self):
        folder = self.prepare(limit=1)
        batch = self.home/'ambiguous'
        batch.mkdir()
        save(batch/'策划请求已发起.json', {'时间': 0})
        manifest = read(folder/'批次.json')
        manifest['条目'][0].update(状态='运行中', 批次=str(batch))
        save(folder/'批次.json', manifest)
        with patch('creative_versions.launch') as launch, patch('creative_versions.video', return_value=None):
            lazy_mode.run(folder, threading.Event())
            launch.assert_not_called()
        self.assertEqual(read(folder/'批次.json')['条目'][0]['状态'], '待复核')

    def test_issue_and_unverified_sync_do_not_auto_select(self):
        batch = self.home
        save(batch/'AI单片检查最新.json', {'数据': str(batch/'report.json')})
        for report in ({'issues': [{'problem': '变形'}], 'limitations': []},
                       {'issues': [], 'limitations': ['无法验证音画同步']}, {}):
            save(batch/'report.json', report)
            self.assertFalse(lazy_mode.assess(batch)[0])

    def test_create_with_snapshot_does_not_change_current_product(self):
        from creative_versions import create
        folder = self.prepare(limit=1)
        snapshot = read(folder/'配置快照.json')
        before = self.read()
        with patch('creative_versions.key', return_value='test-only'):
            batch = create(self.home, self.home/'source-0.mp4', snapshot['创作参考图片'],
                           'current batch', config_override=snapshot)
        self.assertEqual(before, self.read())
        self.assertIn(read(batch/'创作任务.json')['指定秒数'], range(20, 31))


if __name__ == '__main__':
    for name in ('studio.py', 'creative_versions.py', 'lazy_mode.py'):
        ast.parse(Path(__file__).with_name(name).read_text('utf-8'))
    unittest.main()
