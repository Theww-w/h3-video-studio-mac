"""Local candidate intake for the existing studio."""
import sqlite3
import tkinter as tk
from decimal import Decimal, InvalidOperation
from tkinter import messagebox, ttk

MONEY = ('预计售价', '采购价', '包装与运费', '平台费用', '单件推广费用', '单件售后损失')


def profit(values):
    try:
        amounts = [Decimal(value.strip()) for value in values]
        if any(not x.is_finite() or x < 0 or x > 10**9 or x % Decimal('0.01') for x in amounts):
            raise ValueError
    except (InvalidOperation, ValueError):
        raise ValueError('请把每项金额填为非负数，最多两位小数；没有费用请填 0。') from None
    return amounts[0] - sum(amounts[1:])


def mount(notebook, home, catalog, handoff):
    page = ttk.Frame(notebook, style='Commerce.TFrame', padding=(24, 18))
    notebook.insert(0, page, text='选品核价')
    db_path = home / '选品.sqlite3'

    def database():
        db = sqlite3.connect(db_path)
        db.execute('CREATE TABLE IF NOT EXISTS candidates (sku TEXT PRIMARY KEY, data TEXT NOT NULL)')
        return db

    import json
    from contextlib import closing

    names = ('SKU', '商品名称', '供应商', '起订量', '交期', *MONEY, '样品状态', '产品方案')
    fields = {name: tk.StringVar(page) for name in names}
    status = tk.StringVar(page)
    ttk.Label(page, text='选品核价', style='Commerce.Title.TLabel').pack(anchor='w', pady=(0, 12))
    form = ttk.Frame(page, style='Commerce.TFrame')
    form.pack(fill='x')
    for n, (name, var) in enumerate(fields.items()):
        row, col = divmod(n, 3)
        row *= 2
        ttk.Label(form, text=name, style='Commerce.TLabel').grid(row=row, column=col, sticky='w', padx=(0, 8), pady=(4, 2))
        if name == '样品状态':
            ttk.Combobox(form, textvariable=var, values=('待打样', '待验收', '已通过', '未通过'),
                         state='readonly', width=12).grid(row=row+1, column=col, sticky='ew', padx=(0, 12))
        elif name == '产品方案':
            profile = ttk.Combobox(form, textvariable=var, state='readonly', width=22)
            profile.grid(row=row+1, column=col, sticky='ew', padx=(0, 12))
        else:
            ttk.Entry(form, textvariable=var, width=14).grid(row=row+1, column=col, sticky='ew', padx=(0, 12))
        form.columnconfigure(col, weight=1)

    buttons = ttk.Frame(page, style='Commerce.TFrame')
    buttons.pack(fill='x', pady=(12, 6))
    ttk.Label(page, textvariable=status, style='Commerce.Note.TLabel').pack(anchor='w', pady=(0, 6))
    columns = ('SKU', '商品名称', '供应商', '预计单件利润', '样品状态')
    table = ttk.Treeview(page, columns=columns, show='headings', selectmode='browse', style='Commerce.Treeview', height=3)
    for name in columns:
        table.heading(name, text=name)
        table.column(name, width=95, minwidth=70)
    scroll = ttk.Scrollbar(page, orient='vertical', command=table.yview)
    scroll.pack(side='right', fill='y')
    table.configure(yscrollcommand=scroll.set)
    table.pack(fill='both', expand=True)
    rows = {}

    def estimate(*_):
        try:
            value = profit([fields[name].get() for name in MONEY])
            status.set(f'预计单件利润 ¥{value:.2f}')
        except ValueError:
            status.set('填齐预计售价和各项单件费用后自动核算。')

    def refresh():
        with closing(database()) as db:
            records = db.execute('SELECT sku, data FROM candidates ORDER BY sku').fetchall()
        table.delete(*table.get_children())
        rows.clear()
        for sku, raw in records:
            data = json.loads(raw)
            value = profit([data[name] for name in MONEY])
            item = table.insert('', 'end', values=(sku, data['商品名称'], data['供应商'],
                                                     f'¥{value:.2f}', data['样品状态']))
            rows[item] = data

    def saved_row(_=None):
        if table.selection():
            for name, value in rows[table.selection()[0]].items():
                fields[name].set(value)

    def clear():
        table.selection_remove(*table.selection())
        for field in fields.values():
            field.set('')
        fields['样品状态'].set('待打样')

    def save(prepare=False):
        data = {name: var.get().strip() for name, var in fields.items()}
        try:
            if not data['SKU'] or not data['商品名称']:
                raise ValueError('请填写 SKU 和商品名称。')
            value = profit([data[name] for name in MONEY])
            if prepare and (value <= 0 or data['样品状态'] != '已通过'):
                raise ValueError('进入创作前，请确认预计单件利润大于 0、样品已通过。')
            if prepare and data['产品方案'] not in profiles:
                raise ValueError('请选择已有产品方案。新商品可在「自动制作」先新增产品。')
            with closing(database()) as db, db:
                db.execute('INSERT INTO candidates VALUES (?, ?) ON CONFLICT(sku) DO UPDATE SET data=excluded.data',
                           (data['SKU'], json.dumps(data, ensure_ascii=False)))
            refresh()
            status.set(f'已保存 {data["SKU"]}，预计单件利润 ¥{value:.2f}')
            if prepare:
                handoff(profiles[data['产品方案']])
        except (OSError, sqlite3.Error, ValueError) as error:
            messagebox.showerror('选品核价', str(error), parent=page)

    profiles = {}

    def refresh_profiles():
        profiles.clear()
        for row in catalog(home):
            key = f'{row["型号"]} / {row["类型"]} · {row["方案"]}'
            profiles[key] = row['方案']
        profile['values'] = tuple(profiles)

    profile.configure(postcommand=refresh_profiles)
    for name in MONEY:
        fields[name].trace_add('write', estimate)
    ttk.Button(buttons, text='新建候选商品', style='Plain.TButton', command=clear).pack(side='left')
    ttk.Button(buttons, text='保存核价', style='Soft.TButton', command=save).pack(side='left', padx=8)
    ttk.Button(buttons, text='保存并打开创作设置', style='Go.TButton', command=lambda: (refresh_profiles(), save(True))).pack(side='left')
    table.bind('<<TreeviewSelect>>', saved_row)
    clear()
    refresh()
    return page
