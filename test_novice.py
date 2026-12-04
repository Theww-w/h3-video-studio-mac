import json
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

from platform_support import ensure_config, open_path, save_service_key


class NoviceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.home = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_first_launch_creates_safe_config_and_preserves_existing(self):
        ensure_config(self.home)
        target = self.home/'自动工作.local.json'
        data = json.loads(target.read_text('utf-8'))
        self.assertFalse(data['自动启动'])
        self.assertEqual(data['产品'], '尚未选择产品')
        target.write_text('{"my_setting":true}', encoding='utf-8')
        ensure_config(self.home)
        self.assertEqual(json.loads(target.read_text('utf-8')), {'my_setting': True})

    def test_mac_keychain_and_windows_session_key_paths(self):
        with patch('platform_support.sys.platform', 'darwin'), patch('platform_support.subprocess.run') as run:
            run.return_value.returncode = 0
            save_service_key('DeepSeek', 'fake-test-value')
            self.assertIn('/usr/bin/security', run.call_args.args[0])
        with patch('platform_support.sys.platform', 'win32'), patch('platform_support.subprocess.run') as run:
            save_service_key('Doubao', 'fake-test-value')
            run.assert_not_called()
        import os
        os.environ.pop('DEEPSEEK_API_KEY', None)
        os.environ.pop('DOUBAO_API_KEY', None)

    def test_lazy_window_optional_video_and_zero_quota_does_not_request_key(self):
        from lazy_mode import open_dialog
        ensure_config(self.home)
        root = tk.Tk()
        root.withdraw()
        try:
            open_dialog(root, self.home)
            root.update_idletasks()
            nodes = []
            def scan(w):
                nodes.append(w)
                for child in w.winfo_children():
                    scan(child)
            scan(root)
            buttons = {str(w.cget('text')): w for w in nodes if w.winfo_class() == 'TButton'}
            self.assertIn('添加参考视频（选填）', buttons)
            self.assertIn('清空视频，改用纯图片创作', buttons)
            with patch('tkinter.messagebox.showerror') as error, patch('tkinter.simpledialog.askstring') as key:
                buttons['一键开始本批'].invoke()
                error.assert_called_once()
                key.assert_not_called()
        finally:
            root.destroy()

    def test_fresh_main_routes_lazy_user_to_product_creation_without_crash(self):
        import studio
        errors = []
        original_tk = tk.Tk
        def factory(*args, **kwargs):
            win = original_tk(*args, **kwargs)
            win.report_callback_exception = lambda *args: errors.append(args)
            def invoke():
                nodes = []
                def scan(w):
                    nodes.append(w)
                    for child in w.winfo_children():
                        scan(child)
                scan(win)
                button = next(w for w in nodes if w.winfo_class() == 'TButton' and str(w.cget('text')) == '小白懒人模式')
                button.invoke()
                self.assertTrue(any(isinstance(w, tk.Toplevel) and '一键换产品' in w.title() for w in win.winfo_children()))
            win.after(100, invoke)
            return win
        with patch.object(studio, 'HOME', self.home), patch('tkinter.Tk', side_effect=factory), \
             patch('tkinter.messagebox.showinfo'), patch('sys.argv', ['studio.py', '--ui-test']):
            studio.gui()
        self.assertEqual(errors, [])


if __name__ == '__main__':
    unittest.main()
