"""One batch approval, bounded API generation, resumable tasks and candidate assembly."""
import json
import os
import threading
import time
from pathlib import Path

PROVIDERS = ('RunningHub', '豆包API')


def preflight(home, config, provider, sources, limit):
    from creative_versions import key, read
    if provider not in PROVIDERS:
        raise ValueError('懒人模式仅支持RunningHub或豆包API；客户端需要人工接管。')
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 1000:
        raise ValueError('请设置本批生成条数为1–1000；默认0次不提交。')
    if sources and limit > len(sources):
        raise ValueError('导入视频时，生成上限不能超过视频条数；不导入则按设置条数生成。')
    images = config.get('创作参考图片') or config.get('固定参考图') or config.get('产品图片', [])
    if not 1 <= len(images) <= 9 or any(not Path(p).is_file() for p in images):
        raise ValueError('先选择有效产品方案，需有1–9张参考图。')
    field = '豆包固定模板配置' if provider == '豆包API' else '固定模板配置'
    template = Path(config.get(field, ''))
    if not template.is_file():
        raise ValueError('该产品缺少当前渠道模板，请先使用AI一键换产品生成双模板。')
    import hashlib
    meta = read(template)
    prompt = (template.parent/meta['文件']).read_text('utf-8')
    if hashlib.sha256(prompt.encode()).hexdigest() != meta.get('SHA256'):
        raise ValueError('产品模板校验失败，请重新保存该方案。')
    key('DeepSeek')
    key('RunningHub' if provider == 'RunningHub' else 'Doubao')
    if provider == 'RunningHub':
        cloud_file = Path(config.get('云端配置', ''))
        if not cloud_file.is_file():
            raise ValueError('先在生成设置绑定RunningHub工作流。')
        cloud = read(cloud_file)
        graph = Path(config.get('固定图文批次', ''))/'固定工作流.json'
        if not graph.is_file():
            graph = Path(cloud.get('graphFile', ''))
        if not graph.is_file():
            raise ValueError('RunningHub工作流文件不存在，请重新绑定。')
        workflow = read(graph)
        output_node = str(cloud.get('outputNode', ''))
        if not cloud.get('workflowId') or not output_node:
            raise ValueError('RunningHub缺少工作流ID或输出节点，请先完成绑定。')
        if any(not isinstance(workflow.get(node, {}).get('inputs'), dict)
               for node in (('7','14','27',output_node) if workflow.get('30',{}).get('inputs',{}).get('values.a')==['27',0] and all(workflow.get(n,{}).get('inputs',{}).get('length')==['30',1] for n in ('7','14')) else ('7','14','27','9200','9201',output_node))):
            raise ValueError('工作流节点与当前H3适配器不匹配，未调用策划或生成。')
    from studio import probe
    for source in sources:
        source = Path(source)
        if not source.is_file() or source.suffix.lower() not in ('.mp4', '.mov', '.mkv', '.webm', '.m4v'):
            raise ValueError('视频文件无效：' + source.name)
        duration, _ = probe(source)
        if duration <= 0:
            raise ValueError('视频无法读取：' + source.name)
    return list(images)


def prepare(home, sources, provider, limit):
    from creative_versions import read, save
    from product_profiles import FIELDS
    home = Path(home)
    sources = list(dict.fromkeys(str(Path(p).resolve()) for p in sources))
    config = read(home/'自动工作.local.json', {})
    images = preflight(home, config, provider, sources, limit)
    # Do not persist credentials from config or environment in the batch snapshot.
    allowed = set(FIELDS + ['当前产品方案', '云端配置', '豆包模型', '豆包账号模型'])
    snapshot = {k: v for k, v in config.items() if k in allowed}
    snapshot.update({'视频生成渠道': provider, '随机20到30秒': provider == 'RunningHub',
                     '创作指定秒数': None if provider == 'RunningHub' else 15,
                     '创作参考图片': images, '九图模式': False})
    folder = home/'懒人批次'/str(time.time_ns())
    folder.mkdir(parents=True)
    # Freeze templates and all image roles before another product can be selected.
    from product_profiles import save_profile
    snapshot.update(save_profile(folder, '本批产品', snapshot))
    save(folder/'配置快照.json', snapshot)
    inputs = sources if sources else [''] * limit
    manifest = {'参考模式': '视频参考' if sources else '纯图片创作', '产品': config.get('产品', '当前产品'), '渠道': provider, '生成上限': limit,
                '补生成上限': 0, '状态': '待开始', '输出': '', '候选秒数': 0,
                '条目': [{'来源': p, '批次': '', '状态': '待处理' if i < limit else '超出本批额度',
                          '说明': '', '视频': '', '候选': False} for i, p in enumerate(inputs)]}
    save(folder/'批次.json', manifest)
    return folder


def assess(batch):
    """Sampling is a candidate filter, never a full-video acceptance receipt."""
    from creative_versions import read
    latest = read(Path(batch)/'AI单片检查最新.json', {})
    data = read(Path(latest.get('数据', '')), {}) if latest.get('数据') else {}
    if not isinstance(data.get('issues'), list) or not isinstance(data.get('limitations'), list):
        return False, 'AI检查未完成，待人工复核。'
    if data['issues']:
        return False, 'AI发现问题，已保留原片与检查报告，未自动补生成。'
    limitations = ' '.join(str(x) for x in data['limitations'])
    if any(word in limitations for word in ('无法验证音画', '无法核对音画', '识别未完成', '无法确认产品', '无法确认接触')):
        return False, '关键动作或音画同步未确认，待人工复核。'
    return True, '采样检查未发现问题，仅作为待验收候选，不代表逐帧通过。'


def assemble(folder, manifest):
    from studio import probe
    from finished_join import merge
    selected, total = [], 0.0
    for item in manifest['条目']:
        if not item.get('候选') or not item.get('视频'):
            continue
        duration, _ = probe(Path(item['视频']))
        if total + duration <= 180:
            selected.append(Path(item['视频']))
            total += duration
        if total >= 120:
            break
    manifest['候选秒数'] = round(total, 2)
    if len(selected) < 2:
        manifest['汇总说明'] = '不足两条可拼接候选，原片和报告已保存；不额外生成。'
        return
    name = '待验收长片.mp4' if total >= 120 else '待验收预览_不足120秒.mp4'
    output = Path(folder)/'04_混剪成片'/name
    if not output.exists():
        merge(selected, output)
    manifest['输出'] = str(output)
    manifest['汇总说明'] = '按任务顺序拼接整条候选，保留原声和所有原片。' + (
        '不足120秒，不循环凑时长、不额外扣费。' if total < 120 else '请完整观看验收。')


def run(folder, stop, notify=lambda text: None):
    from creative_versions import read, save, create, launch, video
    import file_lock as lock_api
    folder = Path(folder)
    manifest_file = folder/'批次.json'
    with (folder/'批次运行.lock').open('a') as lock:
        try:
            lock_api.flock(lock, lock_api.LOCK_EX | lock_api.LOCK_NB)
        except BlockingIOError:
            raise ValueError('该批次正在运行，请勿重复开始。') from None
        manifest = read(manifest_file)
        config = read(folder/'配置快照.json')
        home = folder.parent.parent
        manifest['状态'] = '运行中'
        save(manifest_file, manifest)
        for number, item in enumerate(manifest['条目'], 1):
            if item['状态'] in ('已完成', '待复核', '处理失败', '超出本批额度'):
                continue
            if stop.is_set():
                manifest['状态'] = '已暂停'
                save(manifest_file, manifest)
                return
            notify(f"第{number}条 / 共{manifest['生成上限']}条：准备或恢复任务")
            try:
                if not item.get('批次'):
                    batch = create(home, item['来源'] or None, config['创作参考图片'],
                                   config.get('创作要求', ''), config_override=config)
                    item['批次'] = str(batch)
                    item['状态'] = '已建任务'
                    save(manifest_file, manifest)
                batch = Path(item['批次'])
                # An old worker may survive closing the UI. Wait for it instead of duplicating it.
                while True:
                    with (batch/'运行.lock').open('a') as worker_lock:
                        try:
                            lock_api.flock(worker_lock, lock_api.LOCK_EX | lock_api.LOCK_NB)
                            break
                        except BlockingIOError:
                            time.sleep(1)
                # A review marker without a result needs checking; never create a paid replacement.
                if not video(batch):
                    sent = read(batch/'RunningHub任务.json', {})
                    if not sent.get('taskId') and (batch/'策划请求已发起.json').exists():
                        item.update(状态='待复核', 说明='上次请求结果待核对，不自动重复付费。')
                        save(manifest_file, manifest)
                        continue
                item['状态'] = '运行中'
                save(manifest_file, manifest)
                if not video(batch):
                    process = launch(home, batch)
                    while process.poll() is None:
                        # Pausing stops subsequent submissions. The current cloud task is allowed to finish.
                        time.sleep(1)
                clip = video(batch)
                if clip:
                    candidate, reason = assess(batch)
                    item.update(视频=str(clip), 候选=candidate, 状态='已完成' if candidate else '待复核', 说明=reason)
                else:
                    job = read(batch/'创作任务.json', {})
                    row = read(Path(job['root'])/'创作队列.json', {}).get(job['identity'], {})
                    item.update(状态='待复核' if (batch/'RunningHub任务.json').exists() else '处理失败',
                                说明=row.get('错误') or row.get('状态') or '未获得成片，请查看任务日志。')
            except Exception as error:
                item.update(状态='处理失败', 说明=str(error)[:700])
            save(manifest_file, manifest)
            notify(f"第{number}条：{item['状态']}；{item['说明']}")
        if stop.is_set():
            manifest['状态'] = '已暂停'
        else:
            try:
                assemble(folder, manifest)
                manifest['状态'] = '已完成，待验收'
            except Exception as error:
                manifest.update(状态='拼接失败，可继续恢复', 汇总说明=str(error)[:700])
        save(manifest_file, manifest)
        notify(manifest['状态'] + '。' + manifest.get('汇总说明', ''))


def open_dialog(parent, home):
    import tkinter as tk
    from tkinter import ttk, filedialog as fd, messagebox as mb, simpledialog
    from creative_versions import read
    home = Path(home)
    win = tk.Toplevel(parent)
    win.title('小白懒人模式 · 批量自动生成')
    win.geometry('760x650')
    body = ttk.Frame(win, padding=20)
    body.pack(fill='both', expand=True)
    config = read(home/'自动工作.local.json', {})
    ttk.Label(body, text='当前产品：' + config.get('产品', '尚未选择'), font=('', 16)).pack(anchor='w')
    ttk.Label(body, text='先选好产品，设置本批生成条数即可开始；参考视频选填，支持一次导入10条以上。').pack(anchor='w', pady=8)
    provider = tk.StringVar(value=config.get('视频生成渠道') if config.get('视频生成渠道') in PROVIDERS else 'RunningHub')
    ttk.Combobox(body, textvariable=provider, values=PROVIDERS, state='readonly').pack(anchor='w')
    ttk.Label(body, text='RunningHub随机20–30秒；豆包API固定15秒。客户端不支持无人值守。').pack(anchor='w', pady=6)
    sources, stop, batch, running = [], threading.Event(), [None], [False]
    file_note = tk.StringVar(value='未导入参考视频：使用产品图和固定提示词批量创作。')
    ttk.Label(body, textvariable=file_note, wraplength=700).pack(anchor='w', pady=8)
    def pick():
        values = fd.askopenfilenames(parent=win, title='批量选择对标视频，支持10条及以上',
                                    filetypes=[('视频', '*.mp4 *.mov *.mkv *.webm *.m4v')])
        if values:
            sources[:] = list(dict.fromkeys(values))
            file_note.set(f'已导入{len(sources)}条视频。按选择顺序处理，不会覆盖原文件。')
    pick_button = ttk.Button(body, text='添加参考视频（选填）', command=pick)
    pick_button.pack(anchor='w')
    def clear_sources():
        sources.clear()
        file_note.set('未导入参考视频：使用产品图和固定提示词批量创作。')
    clear_button = ttk.Button(body, text='清空视频，改用纯图片创作', command=clear_sources)
    clear_button.pack(anchor='w', pady=4)
    row = ttk.Frame(body)
    row.pack(fill='x', pady=12)
    ttk.Label(row, text='本批最多生成').pack(side='left')
    quota = tk.StringVar(value='0')
    ttk.Spinbox(row, from_=0, to=1000, textvariable=quota, width=7).pack(side='left', padx=8)
    ttk.Label(row, text='条；失败不补生成。另有AI策划与检查调用费用。').pack(side='left')
    ttk.Label(body, text='自动：按产品图与固定模板策划 → API生成 → 下载 → AI筛查 → 候选拼接；导入视频才抽12帧\n候选足够时输出2–3分钟长片；不足时输出较短预览，不循环凑时长。', wraplength=700).pack(anchor='w')
    status = tk.StringVar(value='配置好后，只需确认本批额度并开始。')
    ttk.Label(body, textvariable=status, wraplength=700).pack(anchor='w', pady=12)
    log = tk.Text(body, height=10, wrap='word', state='disabled')
    log.pack(fill='both', expand=True)
    def update(message):
        if not win.winfo_exists():
            return
        status.set(message)
        log.configure(state='normal')
        log.insert('end', message + '\n')
        log.see('end')
        log.configure(state='disabled')
    def notify(message):
        parent.after(0, update, message)
    def finished():
        running[0] = False
        if win.winfo_exists():
            start.configure(state='normal')
            resume.configure(state='normal')
            pick_button.configure(state='normal')
            clear_button.configure(state='normal')
    def execute(existing=None):
        if running[0]:
            return
        channel = provider.get()
        if existing:
            channel = read(existing/'批次.json')['渠道']
        try:
            limit = int(quota.get()) if not existing else None
            if not existing and (not 1 <= limit <= 1000 or (sources and limit > len(sources))):
                raise ValueError('请设置1–1000条；导入视频时不能超过视频条数。0次不会提交。')
        except ValueError as error:
            return mb.showerror('开始前检查', str(error), parent=win)
        for name in ('DEEPSEEK_API_KEY', 'RUNNINGHUB_API_KEY' if channel == 'RunningHub' else 'DOUBAO_API_KEY'):
            from creative_versions import key
            service={'DEEPSEEK_API_KEY':'DeepSeek','RUNNINGHUB_API_KEY':'RunningHub','DOUBAO_API_KEY':'Doubao'}[name]
            try:
                os.environ[name]=key(service)
            except ValueError:
                secret = simpledialog.askstring('首次连接', name + '（仅本次运行使用）', show='*', parent=win)
                if not secret:
                    return
                os.environ[name] = secret.strip()
        if not existing and not mb.askyesno('确认本批额度',
                f'通过{channel}最多生成{limit}条视频，另外调用DeepSeek策划和检查。失败不补生成。开始？', parent=win):
            return
        stop.clear()
        running[0] = True
        start.configure(state='disabled')
        resume.configure(state='disabled')
        pick_button.configure(state='disabled')
        clear_button.configure(state='disabled')
        snapshot = list(sources)
        def worker():
            try:
                notify('正在检查素材与配置，尚未提交生成…')
                batch[0] = existing or prepare(home, snapshot, channel, limit)
                notify('批次已保存：' + str(batch[0]))
                run(batch[0], stop, notify)
            except Exception as error:
                notify('已停止：' + str(error))
            finally:
                parent.after(0, finished)
        threading.Thread(target=worker, daemon=True).start()
    buttons = ttk.Frame(body)
    buttons.pack(fill='x', pady=12)
    start = ttk.Button(buttons, text='一键开始本批', command=execute)
    start.pack(side='left')
    def recover():
        value = fd.askopenfilename(parent=win, initialdir=home/'懒人批次', title='选择要恢复的批次.json',
                                  filetypes=[('批次记录', '*.json')])
        if not value:
            return
        folder = Path(value).parent
        if Path(value).name != '批次.json' or not (folder/'配置快照.json').is_file() or folder.parent.resolve() != (home/'懒人批次').resolve():
            return mb.showerror('恢复批次', '请选择本工作站懒人批次内的批次.json。', parent=win)
        execute(folder)
    resume = ttk.Button(buttons, text='继续已有批次', command=recover)
    resume.pack(side='left', padx=8)
    def pause():
        stop.set()
        update('将在当前任务完成后暂停，后续视频不会再提交。')
    ttk.Button(buttons, text='暂停后续任务', command=pause).pack(side='left')
    def open_output():
        folder = batch[0] or home/'懒人批次'
        folder.mkdir(parents=True, exist_ok=True)
        if os.name == 'nt':
            os.startfile(folder)
        else:
            import subprocess
            subprocess.Popen(['open', str(folder)])
    ttk.Button(buttons, text='打开本批结果', command=open_output).pack(side='right')
    def close():
        if running[0]:
            return mb.showinfo('正在处理', '可先暂停后续任务，等待当前任务结束再关闭。', parent=win)
        win.destroy()
    win.protocol('WM_DELETE_WINDOW', close)
