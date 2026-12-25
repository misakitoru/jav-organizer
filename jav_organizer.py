import os
import shutil
import time
import threading
import json
import tkinter as tk
from tkinter import filedialog, messagebox, ttk, scrolledtext
import sys
import re
import unicodedata
import urllib.request
import subprocess

# 版本号从同目录 version.txt 读取
def load_version():
    try:
        base = os.path.dirname(os.path.abspath(sys.argv[0]))
        ver_file = os.path.join(base, "version.txt")
        if os.path.exists(ver_file):
            with open(ver_file, "r", encoding="utf-8") as f:
                return f.read().strip() or "1.0.0"
    except Exception:
        pass
    return "1.0.0"

VERSION = load_version()
UPDATE_URL = "https://raw.githubusercontent.com/misakitoru/jav-organizer/main/jav_organizer.py"
VERSION_URL = "https://raw.githubusercontent.com/misakitoru/jav-organizer/main/version.txt"
LOG_FILE = "log.txt"

# pywinauto 延迟导入
_Application = None

def get_application():
    global _Application
    if _Application is None:
        try:
            from pywinauto import Application
            _Application = Application
        except ImportError:
            _Application = False
    return _Application if _Application else None

CONFIG_FILE = "config.json"
STUDIO_MAP_FILE = "studio_map.json"

class JavOrganizer:
    def __init__(self, root):
        self.root = root
        self.root.title("JavTurbo 自动化整理器")
        self.root.geometry("1020x800")
        self.root.minsize(900, 680)
        self.studio_map = {}
        self.is_running = False
        self.monitor_thread = None
        self.javturbo_started_by_us = False
        self.sort_reverse = False
        self.processed_count = 0
        self.last_heartbeat = time.time()

        self.load_all()
        self.build_ui()
        self.log(f"软件已启动 v{VERSION}")
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(800, self.startup_countdown)

    def build_ui(self):
        # 路径配置
        path_frame = tk.LabelFrame(self.root, text="路径配置", padx=10, pady=6)
        path_frame.pack(fill="x", padx=10, pady=4)
        path_frame.columnconfigure(1, weight=1)

        tk.Label(path_frame, text="A0 缓存目录：").grid(row=0, column=0, sticky="e")
        self.path_a0 = tk.StringVar(value=self.config.get("path_a0", ""))
        tk.Entry(path_frame, textvariable=self.path_a0).grid(row=0, column=1, padx=4, sticky="ew")
        tk.Button(path_frame, text="浏览", command=lambda: self.select_path(self.path_a0)).grid(row=0, column=2)

        tk.Label(path_frame, text="A1 下载目录：").grid(row=1, column=0, sticky="e", pady=3)
        self.path_a = tk.StringVar(value=self.config.get("path_a", ""))
        tk.Entry(path_frame, textvariable=self.path_a).grid(row=1, column=1, padx=4, sticky="ew")
        tk.Button(path_frame, text="浏览", command=lambda: self.select_path(self.path_a)).grid(row=1, column=2)

        tk.Label(path_frame, text="B 刮削输出：").grid(row=2, column=0, sticky="e")
        self.path_b = tk.StringVar(value=self.config.get("path_b", ""))
        tk.Entry(path_frame, textvariable=self.path_b).grid(row=2, column=1, padx=4, sticky="ew")
        tk.Button(path_frame, text="浏览", command=lambda: self.select_path(self.path_b)).grid(row=2, column=2)

        tk.Label(path_frame, text="C 最终分类：").grid(row=3, column=0, sticky="e", pady=3)
        self.path_c = tk.StringVar(value=self.config.get("path_c", ""))
        tk.Entry(path_frame, textvariable=self.path_c).grid(row=3, column=1, padx=4, sticky="ew")
        tk.Button(path_frame, text="浏览", command=lambda: self.select_path(self.path_c)).grid(row=3, column=2)

        tk.Label(path_frame, text="JavTurbo.exe：").grid(row=4, column=0, sticky="e")
        self.javturbo_path = tk.StringVar(value=self.config.get("javturbo_path", ""))
        tk.Entry(path_frame, textvariable=self.javturbo_path).grid(row=4, column=1, padx=4, sticky="ew")
        tk.Button(path_frame, text="浏览", command=self.select_javturbo).grid(row=4, column=2)

        # 主分割区域（列表可上下拉伸）
        paned = tk.PanedWindow(self.root, orient=tk.VERTICAL, sashwidth=6, sashrelief=tk.RAISED)
        paned.pack(fill="both", expand=True, padx=10, pady=4)

        # 厂商映射
        map_frame = tk.LabelFrame(paned, text="厂商映射", padx=8, pady=4)
        paned.add(map_frame, minsize=120)

        # 搜索栏
        search_frame = tk.Frame(map_frame)
        search_frame.pack(fill="x", pady=2)
        tk.Label(search_frame, text="搜索：").pack(side="left")
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *a: self.filter_map())
        tk.Entry(search_frame, textvariable=self.search_var, width=28).pack(side="left", padx=4)
        tk.Button(search_frame, text="清除", command=lambda: self.search_var.set("")).pack(side="left", padx=2)
        tk.Button(search_frame, text="查重", command=self.check_duplicates).pack(side="left", padx=4)
        tk.Button(search_frame, text="导入子目录", command=self.import_subdirs).pack(side="left", padx=2)
        tk.Button(search_frame, text="导出映射", command=self.export_map).pack(side="left", padx=2)
        tk.Button(search_frame, text="导入映射", command=self.import_map).pack(side="left", padx=2)

        cols = ("from", "to")
        tree_frame = tk.Frame(map_frame)
        tree_frame.pack(fill="both", expand=True)
        self.map_tree = ttk.Treeview(tree_frame, columns=cols, show="headings", selectmode="extended")
        self.map_tree.heading("from", text="原始厂商名", command=lambda: self.sort_by("from"))
        self.map_tree.heading("to", text="映射到", command=lambda: self.sort_by("to"))
        self.map_tree.column("from", width=280, minwidth=100, stretch=True)
        self.map_tree.column("to", width=280, minwidth=100, stretch=True)
        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.map_tree.yview)
        hsb = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.map_tree.xview)
        self.map_tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.map_tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)

        self.map_tree.tag_configure("dup_red", background="#ffcccc")
        self.map_tree.tag_configure("dup_yellow", background="#fff3cd")

        self.map_tree.bind("<Double-1>", lambda e: self.edit_map())
        self.map_tree.bind("<Button-3>", self.show_map_menu)
        self.map_tree.bind("<Return>", lambda e: self.edit_map())
        self.map_tree.bind("<Delete>", lambda e: self.delete_map())
        self.map_tree.bind("<Control-a>", self.select_all)
        self.map_tree.bind("<Control-A>", self.select_all)

        self.map_menu = tk.Menu(self.root, tearoff=0)
        self.map_menu.add_command(label="新建", command=self.add_map)
        self.map_menu.add_command(label="编辑", command=self.edit_map)
        self.map_menu.add_command(label="删除", command=self.delete_map)

        map_btn = tk.Frame(self.root)
        map_btn.pack(fill="x", pady=2)
        # 居中容器
        center_frame = tk.Frame(map_btn)
        center_frame.pack(anchor="center")
        for text, cmd in [
            ("添加映射", self.add_map),
            ("编辑选中", self.edit_map),
            ("删除选中", self.delete_map),
            ("分集识别", self.open_multipart_settings),
        ]:
            tk.Button(center_frame, text=text, command=cmd).pack(side="left", padx=3)

        # 控制
        ctrl = tk.Frame(self.root)
        ctrl.pack(fill="x", pady=6)
        center_ctrl = tk.Frame(ctrl)
        center_ctrl.pack(anchor="center")
        self.start_btn = tk.Button(center_ctrl, text="开始监控", bg="#4CAF50", fg="white", command=self.start_monitor)
        self.start_btn.pack(side="left", padx=6)
        self.stop_btn = tk.Button(center_ctrl, text="停止监控", bg="#f44336", fg="white", command=self.stop_monitor, state="disabled")
        self.stop_btn.pack(side="left", padx=6)

        opt = tk.Frame(self.root)
        opt.pack(fill="x", padx=10)
        self.auto_start_var = tk.BooleanVar(value=self.config.get("auto_start", False))
        tk.Checkbutton(opt, text="开机自动启动", variable=self.auto_start_var, command=self.save_config).pack(side="left")

        # 日志
        log_frame = tk.Frame(paned)
        paned.add(log_frame, minsize=60)
        tk.Label(log_frame, text="日志：").pack(anchor="w")
        self.log_area = scrolledtext.ScrolledText(log_frame, height=6)
        self.log_area.pack(fill="both", expand=True)

        # 状态栏
        status = tk.Frame(self.root)
        status.pack(fill="x", side="bottom")
        self.count_label = tk.Label(status, text="共 0 条", anchor="w")
        self.count_label.pack(side="left", padx=10)
        self.comp_label = tk.Label(status, text="组件：pywinauto -", anchor="e", fg="gray")
        self.comp_label.pack(side="right", padx=6)
        tk.Button(status, text="更新组件", command=self.update_pywinauto).pack(side="right", padx=4)
        tk.Button(status, text="检查更新", command=self.check_update).pack(side="right", padx=4)
        self.refresh_map_tree()

    def check_update(self):
        """手动检查更新"""
        self.log("开始检查更新...")
        def do_check():
            try:
                self.root.after(0, lambda: self.log("正在连接服务器..."))
                req = urllib.request.Request(VERSION_URL, headers={"User-Agent": "JavOrganizer"})
                with urllib.request.urlopen(req, timeout=8) as resp:
                    remote_ver = resp.read().decode().strip()
                self.root.after(0, lambda: self.log(f"远程版本：{remote_ver}，本地版本：{VERSION}"))
                if remote_ver and remote_ver != VERSION:
                    self.root.after(0, lambda: self.prompt_update(remote_ver))
                else:
                    self.root.after(0, lambda: (self.log("已是最新版本"), messagebox.showinfo("检查更新", f"当前已是最新版本 {VERSION}")))
            except Exception as e:
                err = str(e)
                self.root.after(0, lambda err=err: (self.log(f"检查失败：{err}"), messagebox.showerror("检查更新", f"无法连接服务器\n{err}")))
        threading.Thread(target=do_check, daemon=True).start()

    def prompt_update(self, new_ver):
        self.log(f"发现新版本 {new_ver}")
        if messagebox.askyesno("发现新版本", f"当前版本 {VERSION}\n最新版本 {new_ver}\n\n是否立即更新？"):
            self.do_update()
        else:
            self.log("用户取消更新")

    def do_update(self):
        if self.is_running:
            self.log("更新前先停止监控")
            self.stop_monitor()
            time.sleep(1)
        self.log("开始下载更新...")
        def do_download():
            try:
                self.root.after(0, lambda: self.log("连接下载地址..."))
                req = urllib.request.Request(UPDATE_URL, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=30) as resp:
                    new_code = resp.read()
                if len(new_code) < 1000:
                    raise Exception(f"下载内容异常，仅 {len(new_code)} 字节")
                self.root.after(0, lambda: self.log(f"下载完成，{len(new_code)} 字节"))

                # 确定目标路径
                current = os.path.abspath(sys.argv[0])
                if not current.endswith(".py") or not os.path.exists(current):
                    current = os.path.join(os.getcwd(), "jav_organizer.py")
                self.root.after(0, lambda: self.log(f"目标文件：{current}"))

                # 备份
                backup = current + ".bak"
                if os.path.exists(current):
                    try:
                        shutil.copy2(current, backup)
                        self.root.after(0, lambda: self.log("已备份旧文件"))
                    except Exception as be:
                        self.root.after(0, lambda: self.log(f"备份失败（继续）：{be}"))

                # 写入临时文件再替换
                tmp = current + ".tmp"
                with open(tmp, "wb") as f:
                    f.write(new_code)
                os.replace(tmp, current)
                self.root.after(0, lambda: self.log("文件替换成功"))

                # 更新 version.txt
                try:
                    ver_req = urllib.request.Request(VERSION_URL, headers={"User-Agent": "Mozilla/5.0"})
                    with urllib.request.urlopen(ver_req, timeout=15) as vresp:
                        new_ver = vresp.read().decode("utf-8").strip()
                    if new_ver:
                        base = os.path.dirname(current)
                        ver_path = os.path.join(base, "version.txt")
                        with open(ver_path, "w", encoding="utf-8") as vf:
                            vf.write(new_ver + "\n")
                        self.root.after(0, lambda: self.log(f"version.txt 已更新为 {new_ver}"))
                except Exception as ve:
                    self.root.after(0, lambda: self.log(f"更新 version.txt 失败：{ve}"))

                def restart():
                    messagebox.showinfo("更新完成", "文件已更新，即将重启")
                    python = sys.executable
                    os.execl(python, python, current)
                self.root.after(0, restart)
            except Exception as e:
                err = f"{type(e).__name__}: {e}"
                self.root.after(0, lambda: self.log(f"更新失败：{err}"))
                # 提供手动更新提示
                def show_manual():
                    msg = f"自动更新失败：{err}\n\n可手动更新：\n1. 打开 https://github.com/misakitoru/jav-organizer\n2. 下载 jav_organizer.py 覆盖本地文件\n3. 重启程序"
                    messagebox.showerror("更新失败", msg)
                self.root.after(0, show_manual)
        threading.Thread(target=do_download, daemon=True).start()

    def center_window(self, win):
        win.update_idletasks()
        w, h = win.winfo_width(), win.winfo_height()
        x = (win.winfo_screenwidth() - w) // 2
        y = (win.winfo_screenheight() - h) // 2
        win.geometry(f"+{x}+{y}")

    def startup_countdown(self):
        win = tk.Toplevel(self.root)
        win.title("即将开始")
        win.geometry("320x130")
        win.transient(self.root)
        self.center_window(win)
        lbl = tk.Label(win, text="5 秒后自动开始监控", font=("微软雅黑", 11))
        lbl.pack(pady=18)
        cancelled = [False]
        tk.Button(win, text="取消", command=lambda: (cancelled.__setitem__(0, True), win.destroy())).pack()

        def tick(sec):
            if cancelled[0] or not win.winfo_exists():
                return
            lbl.config(text=f"{sec} 秒后自动开始监控")
            if sec <= 0:
                win.destroy()
                if self.path_a0.get() and self.path_a.get() and self.path_b.get() and self.path_c.get():
                    self.start_monitor()
                else:
                    self.log("路径未配置完整，已取消自动监控")
            else:
                win.after(1000, lambda: tick(sec - 1))
        tick(5)

    def load_all(self):
        self.config = {}
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    self.config = json.load(f)
                # 规范化已有路径
                for k in ("path_a0", "path_a", "path_b", "path_c", "javturbo_path"):
                    if self.config.get(k):
                        self.config[k] = os.path.normpath(self.config[k])
            except Exception as e:
                print(f"加载配置失败: {e}")
        self.studio_map = {}
        if os.path.exists(STUDIO_MAP_FILE):
            try:
                with open(STUDIO_MAP_FILE, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                self.studio_map = {k: os.path.normpath(v) if v else v for k, v in raw.items()}
            except Exception as e:
                print(f"加载映射失败: {e}")

    def save_config(self):
        self.config.update({
            "path_a0": self.path_a0.get(),
            "path_a": self.path_a.get(),
            "path_b": self.path_b.get(),
            "path_c": self.path_c.get(),
            "javturbo_path": self.javturbo_path.get(),
            "auto_start": self.auto_start_var.get()
        })
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(self.config, f, ensure_ascii=False, indent=2)
        except Exception as e:
            self.log(f"保存配置失败：{e}")

    def save_studio_map(self):
        try:
            with open(STUDIO_MAP_FILE, "w", encoding="utf-8") as f:
                json.dump(self.studio_map, f, ensure_ascii=False, indent=2)
        except Exception as e:
            self.log(f"保存映射失败：{e}")

    def filter_map(self):
        kw = self.search_var.get().strip().lower()
        for i in self.map_tree.get_children():
            self.map_tree.delete(i)
        for k, v in self.studio_map.items():
            if not kw or kw in k.lower() or kw in v.lower():
                self.map_tree.insert("", "end", values=(k, v))
        self.update_count()

    def check_duplicates(self):
        self.clear_highlight()
        items = list(self.map_tree.get_children())
        from_map = {}
        to_map = {}
        for item in items:
            vals = self.map_tree.item(item, "values")
            if not vals:
                continue
            f, t = vals[0].strip("<>").lower(), vals[1].lower()
            from_map.setdefault(f, []).append(item)
            to_map.setdefault(t, []).append(item)

        # 完全重复：红色
        red_items = []
        for group in list(from_map.values()) + list(to_map.values()):
            if len(group) > 1:
                for item in group:
                    self.map_tree.item(item, tags=("dup_red",))
                    red_items.append(self.map_tree.item(item, "values")[0])

        # 嫌疑重复：名称相似，黄色
        yellow_items = []
        keys = list(from_map.keys())
        for i, a in enumerate(keys):
            for b in keys[i+1:]:
                if a != b and (a in b or b in a) and len(a) > 1 and len(b) > 1:
                    for item in from_map.get(a, []) + from_map.get(b, []):
                        if "dup_red" not in self.map_tree.item(item, "tags"):
                            self.map_tree.item(item, tags=("dup_yellow",))
                            yellow_items.append(self.map_tree.item(item, "values")[0])

        self.log(f"查重完成：完全重复 {len(set(red_items))} 项，嫌疑重复 {len(set(yellow_items))} 项")
        if red_items:
            self.log("红色（完全重复）：" + ", ".join(set(red_items)))
        if yellow_items:
            self.log("黄色（嫌疑）：" + ", ".join(set(yellow_items)))

        # 相关项置顶
        red_set = set()
        yellow_set = set()
        for item in self.map_tree.get_children():
            tags = self.map_tree.item(item, "tags")
            if "dup_red" in tags:
                red_set.add(item)
            elif "dup_yellow" in tags:
                yellow_set.add(item)
        # 先移黄色，再移红色，保证红色在最上面
        for item in yellow_set:
            self.map_tree.move(item, "", 0)
        for item in red_set:
            self.map_tree.move(item, "", 0)

    def clear_highlight(self):
        for item in self.map_tree.get_children():
            self.map_tree.item(item, tags=())

    def refresh_map_tree(self):
        for i in self.map_tree.get_children():
            self.map_tree.delete(i)
        items = sorted(self.studio_map.items(), key=lambda x: x[0].lower(), reverse=self.sort_reverse)
        for k, v in items:
            self.map_tree.insert("", "end", values=(k, v))
        self.update_count()

    def select_all(self, event=None):
        self.map_tree.selection_set(self.map_tree.get_children())
        return "break"

    def update_count(self):
        if hasattr(self, "count_label"):
            total = len(self.studio_map)
            shown = len(self.map_tree.get_children())
            if shown == total or not self.search_var.get().strip():
                self.count_label.config(text=f"共 {total} 条")
            else:
                self.count_label.config(text=f"显示 {shown} / 共 {total} 条")

    def sort_by(self, key):
        self.sort_reverse = not self.sort_reverse
        items = [(self.map_tree.set(k, key), k) for k in self.map_tree.get_children("")]
        items.sort(reverse=self.sort_reverse)
        for index, (val, k) in enumerate(items):
            self.map_tree.move(k, "", index)

    def show_map_menu(self, event):
        item = self.map_tree.identify_row(event.y)
        if item:
            self.map_tree.selection_set(item)
        self.map_menu.post(event.x_root, event.y_root)

    def add_map(self):
        self.open_map_dialog()

    def edit_map(self):
        sel = self.map_tree.selection()
        if not sel:
            return
        vals = self.map_tree.item(sel[0], "values")
        self.open_map_dialog(vals[0], vals[1])

    def delete_map(self):
        sel = self.map_tree.selection()
        if not sel:
            return
        count = 0
        for item in sel:
            vals = self.map_tree.item(item, "values")
            if vals:
                key = vals[0]
                self.studio_map.pop(key, None)
                count += 1
        if count:
            self.save_studio_map()
            self.refresh_map_tree()
            self.log(f"已删除 {count} 条映射")

    def open_map_dialog(self, old_from=None, old_to=None):
        dlg = tk.Toplevel(self.root)
        dlg.title("编辑映射" if old_from else "添加映射")
        dlg.geometry("520x210")
        dlg.transient(self.root)
        self.center_window(dlg)

        tk.Label(dlg, text="原始名称：").grid(row=0, column=0, padx=10, pady=10, sticky="e")
        from_v = tk.StringVar(value=old_from or "")
        entry_from = tk.Entry(dlg, textvariable=from_v, width=36)
        entry_from.grid(row=0, column=1)
        entry_from.focus()
        tk.Label(dlg, text="无 <> 时自动添加；已有则保持原样", fg="gray").grid(row=1, column=1, sticky="w")

        tk.Label(dlg, text="映射到：").grid(row=2, column=0, padx=10, pady=6, sticky="e")
        to_v = tk.StringVar(value=old_to or "")
        tk.Entry(dlg, textvariable=to_v, width=30).grid(row=2, column=1, sticky="w")
        tk.Button(dlg, text="浏览", command=lambda: to_v.set(filedialog.askdirectory() or to_v.get())).grid(row=2, column=2, padx=4)

        def save():
            raw = from_v.get().strip()
            t = to_v.get().strip()
            if not raw or not t:
                messagebox.showwarning("提示", "请填写完整", parent=dlg)
                return
            try:
                # 保持组合形式作为一条：<A><B> 或 <A>B → <A><B>
                tags = re.findall(r"<([^>]+)>", raw)
                temp = re.sub(r"<[^>]*>", " ", raw)
                extras = [x.strip() for x in re.split(r"[\s,，]+", temp) if x.strip()]
                parts = [p.strip() for p in tags + extras if p.strip()]
                if not parts:
                    messagebox.showwarning("提示", "名称无效", parent=dlg)
                    return
                # 组合成一条：<Fitch><123>
                name = "".join(f"<{p}>" for p in parts)
                dest = t
                try:
                    if len(t) > 1 and t[1] == ":":
                        dest = os.path.normpath(t)
                except:
                    pass
                if old_from and old_from in self.studio_map:
                    del self.studio_map[old_from]
                self.studio_map[name] = dest
                self.save_studio_map()
                self.refresh_map_tree()
                self.log(f"已保存：{name} → {dest}")
                dlg.destroy()
            except Exception as e:
                self.log(f"保存出错：{e}")
                messagebox.showerror("保存失败", str(e), parent=dlg)

        tk.Button(dlg, text="确定", command=save).grid(row=3, column=1, pady=12)
        dlg.bind("<Return>", lambda e: save())

    def export_map(self):
        path = filedialog.asksaveasfilename(title="导出映射", defaultextension=".json", filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.studio_map, f, ensure_ascii=False, indent=2)
            self.log(f"已导出 {len(self.studio_map)} 条映射")
        except Exception as e:
            self.log(f"导出失败：{e}")

    def import_map(self):
        path = filedialog.askopenfilename(title="导入映射", filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                self.log("导入失败：格式不正确")
                return
        except Exception as e:
            self.log(f"读取失败：{e}")
            return
        conflicts = [k for k in data if k in self.studio_map and self.studio_map[k] != data[k]]
        overwrite = False
        if conflicts:
            msg = f"发现 {len(conflicts)} 条冲突，是否覆盖？\n" + "\n".join(conflicts[:8])
            overwrite = messagebox.askyesno("导入冲突", msg)
        added = updated = skipped = 0
        for k, v in data.items():
            v = os.path.normpath(v) if v else v
            if k not in self.studio_map:
                self.studio_map[k] = v
                added += 1
            elif self.studio_map[k] != v:
                if overwrite:
                    self.studio_map[k] = v
                    updated += 1
                else:
                    skipped += 1
        self.save_studio_map()
        self.refresh_map_tree()
        self.log(f"导入完成：新增 {added}，覆盖 {updated}，跳过 {skipped}")

    def import_subdirs(self):
        path = filedialog.askdirectory(title="选择要导入子目录的路径")
        if not path or not os.path.isdir(path):
            return
        count = 0
        try:
            for name in os.listdir(path):
                full = os.path.normpath(os.path.join(path, name))
                if os.path.isdir(full):
                    key = f"<{name}>"
                    if key not in self.studio_map and name not in self.studio_map:
                        self.studio_map[key] = full
                        count += 1
            if count:
                self.save_studio_map()
                self.refresh_map_tree()
            self.log(f"导入完成，新增 {count} 项")
        except Exception as e:
            self.log(f"导入失败：{e}")

    def select_path(self, var):
        path = filedialog.askdirectory(title="选择文件夹")
        if path:
            path = os.path.normpath(path)
            var.set(path)
            self.save_config()
            self.log(f"已设置路径：{path}")

    def select_javturbo(self):
        try:
            path = filedialog.askopenfilename(title="选择 JavTurbo.exe", filetypes=[("Executable", "*.exe")])
            if path:
                path = os.path.normpath(path)
                self.javturbo_path.set(path)
                self.save_config()
        except Exception as e:
            self.log(f"选择失败：{e}")

    def test_javturbo(self):
        """测试能否连接 JavTurbo 并找到按钮"""
        self.log("开始测试 JavTurbo 连接...")
        App = get_application()
        if not App:
            self.log("测试失败：未安装 pywinauto")
            messagebox.showerror("测试失败", "未安装 pywinauto\n请点击右下角「更新组件」")
            return
        try:
            app = App(backend="uia").connect(title="JavTurbo", timeout=5)
            win = app.window(title="JavTurbo")
            scan = win.child_window(title="扫描", control_type="Button").exists(timeout=2)
            scrape = win.child_window(title="刮削", control_type="Button").exists(timeout=2)
            if scan and scrape:
                self.log("测试成功：已连接，找到「扫描」和「刮削」按钮")
                messagebox.showinfo("测试成功", "已连接 JavTurbo\n找到「扫描」和「刮削」按钮")
            else:
                self.log(f"测试部分成功：连接成功，扫描={scan}，刮削={scrape}")
                messagebox.showwarning("测试结果", f"已连接窗口\n扫描按钮：{'找到' if scan else '未找到'}\n刮削按钮：{'找到' if scrape else '未找到'}")
        except Exception as e:
            self.log(f"测试失败：{e}")
            messagebox.showerror("测试失败", f"无法连接 JavTurbo\n请确认程序已打开\n\n{e}")

    def update_pywinauto(self):
        """升级 pywinauto 库"""
        self.log("开始更新 pywinauto...")
        def do_update():
            try:
                result = subprocess.run(
                    [sys.executable, "-m", "pip", "install", "-U", "pywinauto"],
                    capture_output=True, text=True, timeout=120
                )
                if result.returncode == 0:
                    # 尝试读取版本
                    ver = ""
                    try:
                        import importlib
                        import pywinauto
                        ver = getattr(pywinauto, "__version__", "")
                    except Exception:
                        pass
                    msg = f"pywinauto 已更新{('到 ' + ver) if ver else ''}"
                    self.root.after(0, lambda: (self.log(msg), messagebox.showinfo("更新完成", msg + "\n建议重启程序生效")))
                else:
                    err = (result.stderr or result.stdout or "未知错误")[-500:]
                    self.root.after(0, lambda: (self.log(f"更新失败：{err}"), messagebox.showerror("更新失败", err)))
            except Exception as e:
                e_str = str(e)
                self.root.after(0, lambda e_str=e_str: (self.log(f"更新失败：{e_str}"), messagebox.showerror("更新失败", e_str)))
        threading.Thread(target=do_update, daemon=True).start()

    def log(self, msg):
        line = f"[{time.strftime('%H:%M:%S')}] {msg}\n"
        self.log_area.insert(tk.END, line)
        self.log_area.see(tk.END)
        try:
            lines = int(self.log_area.index("end-1c").split(".")[0])
            if lines > 3000:
                self.log_area.delete("1.0", "500.0")
        except Exception:
            pass
        # 同时写入文件
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
            # 超过 5MB 时截断前半
            if os.path.getsize(LOG_FILE) > 5 * 1024 * 1024:
                with open(LOG_FILE, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
                with open(LOG_FILE, "w", encoding="utf-8") as f:
                    f.write(content[len(content)//2:])
        except Exception:
            pass

    def update_progress_line(self, prefix, pct):
        """更新进度行，只刷新百分比"""
        try:
            last_line = self.log_area.index("end-2c linestart")
            self.log_area.delete(last_line, "end-1c")
            self.log_area.insert(last_line, f"{prefix}{pct}%\n")
            self.log_area.see(tk.END)
        except:
            pass

    def get_studio_from_nfo(self, folder):
        """返回 (目标路径或厂商名, 是否已映射)"""
        for f in os.listdir(folder):
            if f.lower().endswith(".nfo"):
                try:
                    with open(os.path.join(folder, f), "r", encoding="utf-8", errors="ignore") as fh:
                        content = fh.read()
                    studios = re.findall(r"<studio>(.*?)</studio>", content, re.I | re.S)
                    studio = None
                    for s in studios:
                        s = s.strip()
                        if s and not s.upper().startswith("AV OPEN"):
                            studio = s
                            break
                    if studio:
                        self.log(f"NFO studio: [{studio}]")
                        # 按 / \ 拆分，逐段匹配映射
                        parts = re.split(r"[/\\]", studio)
                        for part in parts:
                            part = part.strip()
                            if not part:
                                continue
                            # 归一化：全半角统一 + 小写
                            part_norm = unicodedata.normalize("NFKC", part).lower()
                            # 精确匹配
                            for key, path in self.studio_map.items():
                                key_norm = unicodedata.normalize("NFKC", key).lower()
                                if key_norm == part_norm:
                                    self.log(f"精确匹配: {part} → {path}")
                                    return path, True
                            # 组合键匹配 <A><B>
                            for key, path in self.studio_map.items():
                                tags = re.findall(r"<([^>]+)>", key)
                                for tag in tags:
                                    tag_norm = unicodedata.normalize("NFKC", tag).lower()
                                    if tag_norm == part_norm:
                                        self.log(f"标签匹配: {part} → {path}")
                                        return path, True
                        # 未命中精确匹配时，尝试包含匹配（标签是 studio 的子串）
                        best = None  # (tag_len, path, tag)
                        for key, path in self.studio_map.items():
                            tags = re.findall(r"<([^>]+)>", key)
                            for tag in tags:
                                tag_norm = unicodedata.normalize("NFKC", tag).lower()
                                if len(tag_norm) >= 2 and tag_norm in part_norm:
                                    if best is None or len(tag_norm) > best[0]:
                                        best = (len(tag_norm), path, tag)
                        if best:
                            self.log(f"包含匹配: {part} 含 [{best[2]}] → {best[1]}")
                            return best[1], True
                        # 未命中映射：取第一段，替换非法字符
                        safe = re.sub(r'[<>:"/\\|?*]', "_", parts[0].strip()) if parts else "未知"
                        self.log(f"未匹配，使用: {safe}")
                        return safe or "未知", False
                except Exception as e:
                    self.log(f"读取 NFO 失败 {folder}：{e}")
        return None, False

    def cleanup_folder_a(self, path):
        if not os.path.isdir(path):
            return
        deleted = 0
        for root, dirs, files in os.walk(path):
            for f in files:
                full = os.path.join(root, f)
                try:
                    if f.lower().endswith((".url", ".html", ".txt", ".torrent")):
                        os.remove(full)
                        deleted += 1
                    elif f.lower().endswith((".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".ico")):
                        os.remove(full)
                        deleted += 1
                    elif f.lower().endswith((".mp4", ".mkv", ".avi", ".wmv", ".mov", ".flv")):
                        size = os.path.getsize(full)
                        if size <= 50 * 1024 * 1024:  # 50MB 以内
                            os.remove(full)
                            deleted += 1
                except:
                    pass
        for root, dirs, files in os.walk(path, topdown=False):
            for d in dirs:
                full = os.path.join(root, d)
                try:
                    if not os.listdir(full):
                        os.rmdir(full)
                        deleted += 1
                except:
                    pass
        if deleted:
            self.log(f"A0 清理完成，删除 {deleted} 项")

    def has_video_in_a(self, path):
        if not os.path.isdir(path):
            return False
        for root, dirs, files in os.walk(path):
            for f in files:
                if f.lower().endswith((".mp4", ".mkv", ".avi", ".wmv", ".mov", ".flv", ".ts", ".m4v")):
                    return True
        return False

    def wait_window_ready(self, window, timeout=8):
        start = time.time()
        while time.time() - start < timeout:
            try:
                window.child_window(title="扫描", control_type="Button").exists(timeout=0.5)
                return True
            except:
                time.sleep(0.4)
        return False

    def close_javturbo(self):
        App = get_application()
        if not App or not self.javturbo_started_by_us:
            return
        try:
            app = App(backend="uia").connect(title="JavTurbo", timeout=3)
            app.window(title="JavTurbo").close()
            self.log("已关闭 JavTurbo")
            self.javturbo_started_by_us = False
        except:
            pass

    def trigger_javturbo(self):
        App = get_application()
        if hasattr(self, "comp_label"):
            self.comp_label.config(text=f"组件：pywinauto {'✓' if App else '✗'}")
        if not App:
            self.log("错误：未安装 pywinauto，无法操作 JavTurbo")
            return False
        exe = self.javturbo_path.get()
        if not exe or not os.path.exists(exe):
            self.log("错误：JavTurbo 路径无效")
            return False

        for attempt in range(1, 4):
            self.log(f"尝试操作 JavTurbo（第 {attempt}/3 次）")
            try:
                app = None
                try:
                    # 只匹配顶层窗口，避免多个同名子窗口冲突
                    app = App(backend="uia").connect(title="JavTurbo", top_level_only=True, timeout=3)
                except Exception as ce:
                    self.log(f"连接失败：{ce}，尝试启动")
                    os.startfile(exe)
                    self.javturbo_started_by_us = True
                    time.sleep(5)
                    try:
                        app = App(backend="uia").connect(title="JavTurbo", top_level_only=True, timeout=10)
                    except Exception as ce2:
                        try:
                            from pywinauto import Desktop
                            wins = Desktop(backend="uia").windows()
                            titles = [w.window_text() for w in wins if w.window_text()]
                            self.log(f"当前窗口：{titles[:15]}")
                        except:
                            pass
                        self.log(f"启动后仍无法连接：{ce2}")
                        time.sleep(2)
                        continue

                window = app.window(title="JavTurbo", top_level_only=True)
                window.set_focus()
                if not self.wait_window_ready(window):
                    self.log("窗口未就绪（未找到扫描按钮），重试")
                    time.sleep(2)
                    continue
                window.child_window(title="扫描", control_type="Button").click()
                self.log("已点击「扫描」")
                time.sleep(2)
                window.child_window(title="刮削", control_type="Button").click()
                self.log("已点击「刮削」")
                return True
            except Exception as e:
                self.log(f"操作失败：{type(e).__name__}: {e}")
                time.sleep(2)
        self.log("JavTurbo 操作连续失败 3 次，跳过本轮")
        return False

    def ask_conflict(self, filename):
        """弹窗询问同名文件处理方式，返回 overwrite/skip/rename"""
        result = ["skip"]
        def on_overwrite():
            result[0] = "overwrite"
            win.destroy()
        def on_skip():
            result[0] = "skip"
            win.destroy()
        def on_rename():
            result[0] = "rename"
            win.destroy()

        win = tk.Toplevel(self.root)
        win.title("文件冲突")
        win.geometry("380x160")
        win.transient(self.root)
        win.grab_set()
        self.center_window(win)

        tk.Label(win, text=f"目标已存在：\n{filename}", wraplength=350, justify="left").pack(pady=10)
        btn_frame = tk.Frame(win)
        btn_frame.pack(pady=8)
        tk.Button(btn_frame, text="覆盖", width=8, command=on_overwrite).pack(side="left", padx=6)
        tk.Button(btn_frame, text="跳过", width=8, command=on_skip).pack(side="left", padx=6)
        tk.Button(btn_frame, text="重命名", width=8, command=on_rename).pack(side="left", padx=6)

        self.root.wait_window(win)
        return result[0]

    def move_with_progress(self, src, dst):
        """跨盘移动时在日志显示进度（同盘直接移动）"""
        src_drive = os.path.splitdrive(src)[0].upper()
        dst_drive = os.path.splitdrive(dst)[0].upper()
        name = os.path.basename(src)

        if src_drive == dst_drive:
            self.log(f"移动：{name}")
            shutil.move(src, dst)
            return

        # 跨盘：复制后删除
        dst_drive = os.path.splitdrive(dst)[0] or "目标盘"
        prefix = f"[{time.strftime('%H:%M:%S')}] {name} 移动到 {dst_drive} 中，"
        self.log_area.insert(tk.END, f"{prefix}0%\n")
        self.log_area.see(tk.END)

        # 收集所有文件
        all_files = []
        total = 0
        try:
            for root, dirs, files in os.walk(src):
                for f in files:
                    fp = os.path.join(root, f)
                    try:
                        sz = os.path.getsize(fp)
                        all_files.append((fp, sz))
                        total += sz
                    except PermissionError:
                        self.log(f"  无权限读取：{f}")
        except PermissionError as e:
            self.log(f"  无法访问源目录：{e}")
            raise

        copied = 0
        last_pct = 0
        os.makedirs(dst, exist_ok=True)
        for src_file, fsize in all_files:
            rel = os.path.relpath(src_file, src)
            dst_file = os.path.join(dst, rel)
            os.makedirs(os.path.dirname(dst_file), exist_ok=True)

            # 同名文件冲突处理
            if os.path.exists(dst_file):
                action = self.ask_conflict(os.path.basename(dst_file))
                if action == "skip":
                    self.log(f"  跳过：{os.path.basename(src_file)}")
                    continue
                elif action == "rename":
                    base, ext = os.path.splitext(dst_file)
                    i = 1
                    while os.path.exists(f"{base}-cd{i}{ext}"):
                        i += 1
                    dst_file = f"{base}-cd{i}{ext}"
                    self.log(f"  重命名为：{os.path.basename(dst_file)}")
                # overwrite 则直接覆盖

            try:
                # 先尝试打开检查是否被占用
                try:
                    with open(src_file, "rb") as test:
                        pass
                except PermissionError:
                    self.log(f"  文件被占用：{os.path.basename(src_file)}")
                    continue
                except OSError as oe:
                    if getattr(oe, "winerror", 0) in (32, 33):
                        self.log(f"  文件被占用：{os.path.basename(src_file)}")
                        continue
                    raise

                # 复制文件
                with open(src_file, "rb") as sf, open(dst_file, "wb") as df:
                    chunk = 4 * 1024 * 1024
                    while True:
                        data = sf.read(chunk)
                        if not data:
                            break
                        df.write(data)
                        copied += len(data)
                        pct = int(copied * 100 / total) if total else 100
                        if pct > last_pct:
                            self.update_progress_line(prefix, pct)
                            last_pct = pct
                shutil.copystat(src_file, dst_file)
            except PermissionError as e:
                self.log(f"  无权限复制：{os.path.basename(src_file)} - {e}")
                continue
            except Exception as e:
                self.log(f"  复制失败：{os.path.basename(src_file)} - {e}")
                continue

        self.update_progress_line(prefix, 100)
        try:
            shutil.rmtree(src)
            self.log(f"{name} 移动完成")
        except PermissionError as e:
            self.log(f"  源文件删除失败（权限）：{e}")
        except Exception as e:
            self.log(f"  源文件删除失败：{e}")

    def classify_from_b(self):
        path_b = self.path_b.get()
        path_c = self.path_c.get()
        if not os.path.isdir(path_b) or not path_c:
            return 0
        count = 0
        for name in os.listdir(path_b):
            full = os.path.join(path_b, name)
            if not os.path.isdir(full) or not re.search(r"[A-Za-z]+-?\d+", name):
                continue
            studio, mapped = self.get_studio_from_nfo(full)
            if studio is None:
                # 无 studio 时放入 C/未知/
                studio = "未知"
                mapped = False
                self.log(f"无 studio，归入未知：{name}")
            if mapped:
                # 已映射：studio 是完整目标路径
                dest_dir = os.path.join(studio, name)
            else:
                # 未映射：用厂商名在 C 下建目录
                dest_dir = os.path.join(path_c, studio, name)
            if os.path.exists(dest_dir):
                self.log(f"跳过（目标已存在）：{name} → {dest_dir}")
                continue
            try:
                os.makedirs(os.path.dirname(dest_dir), exist_ok=True)
                self.move_with_progress(full, dest_dir)
                self.log(f"分类完成：{name} → {studio}")
                count += 1
            except Exception as e:
                self.log(f"分类失败 {name}：{e}")
        return count

    def start_monitor(self):
        if not all([self.path_a0.get(), self.path_a.get(), self.path_b.get(), self.path_c.get()]):
            messagebox.showwarning("提示", "请先配置 A0、A1、B、C 路径")
            return
        if not os.path.isdir(self.path_a0.get()):
            self.log("错误：A0 路径无效")
            return
        if not os.path.isdir(self.path_a.get()):
            self.log("错误：A1 路径无效")
            return
        self.is_running = True
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self.processed_count = 0
        self.log("监控已启动")
        self.monitor_thread = threading.Thread(target=self.monitor_loop, daemon=True)
        self.monitor_thread.start()

    def stop_monitor(self):
        self.is_running = False
        self.start_btn.config(state="normal")
        self.stop_btn.config(state="disabled")
        self.close_javturbo()
        self.log("监控已停止")

    def cleanup_empty_c(self):
        """清理 C 路径下的空文件夹"""
        path_c = self.path_c.get()
        if not path_c or not os.path.isdir(path_c):
            return 0
        deleted = 0
        for root, dirs, files in os.walk(path_c, topdown=False):
            for d in dirs:
                full = os.path.join(root, d)
                try:
                    if not os.listdir(full):
                        os.rmdir(full)
                        deleted += 1
                except:
                    pass
        return deleted

    def open_multipart_settings(self):
        """分集识别设置窗口"""
        win = tk.Toplevel(self.root)
        win.title("分集识别设置")
        win.geometry("420x300")
        win.transient(self.root)
        self.center_window(win)

        enabled = tk.BooleanVar(value=self.config.get("multipart_enabled", True))
        tk.Checkbutton(win, text="启用分集识别", variable=enabled).pack(anchor="w", padx=10, pady=8)

        tk.Label(win, text="自定义规则（每行一个，匹配后重命名为 -cd1 -cd2）：").pack(anchor="w", padx=10)
        rules_text = scrolledtext.ScrolledText(win, height=8, width=48)
        rules_text.pack(padx=10, pady=4)
        rules_text.insert("1.0", self.config.get("multipart_rules", "_4K_\n_FHD_\n"))

        def save():
            self.config["multipart_enabled"] = enabled.get()
            self.config["multipart_rules"] = rules_text.get("1.0", "end").strip()
            self.save_config()
            self.log("分集识别设置已保存")
            win.destroy()

        tk.Button(win, text="保存", command=save).pack(pady=8)

    def rename_multipart(self, folder, custom_rules=None):
        """识别分集并重命名为 -cd1 -cd2"""
        if not self.config.get("multipart_enabled", True):
            return
        videos = []
        for f in os.listdir(folder):
            if f.lower().endswith((".mp4", ".mkv", ".avi", ".wmv", ".mov", ".flv")):
                full = os.path.join(folder, f)
                try:
                    if os.path.getsize(full) > 50 * 1024 * 1024:
                        videos.append(f)
                except Exception as e:
                    self.log(f"读取大小失败 {f}：{type(e).__name__}")
        if len(videos) < 2:
            return

        # 自定义规则：文件名包含规则关键词也当成分集
        rules = custom_rules or []
        groups = {}
        for v in videos:
            m = re.match(r"([A-Za-z0-9]+[-_]?\d+)", v, re.I)
            code = m.group(1).upper() if m else v
            # 检查自定义规则
            for rule in rules:
                if rule and rule in v:
                    code = code  # 保持番号分组
                    break
            groups.setdefault(code, []).append(v)

        for code, files in groups.items():
            if len(files) < 2:
                continue
            files.sort()
            for i, f in enumerate(files, 1):
                old = os.path.join(folder, f)
                ext = os.path.splitext(f)[1]
                new_name = f"{code}-cd{i}{ext}"
                new = os.path.join(folder, new_name)
                if old != new and not os.path.exists(new):
                    try:
                        os.rename(old, new)
                        self.log(f"分集重命名：{f} → {new_name}")
                    except Exception as e:
                        self.log(f"重命名失败 {f}：{type(e).__name__}: {e}")

    def process_a0(self):
        """处理 A0 缓存目录：一次扫描完成清理、分集、移动"""
        path_a0 = self.path_a0.get()
        path_a1 = self.path_a.get()
        if not path_a0 or not os.path.isdir(path_a0) or not path_a1:
            return

        # 一次扫描
        all_files = []
        folders = set()
        for root, dirs, files in os.walk(path_a0):
            folders.add(root)
            for f in files:
                all_files.append(os.path.join(root, f))

        # 检查 .!qB
        if any(os.path.basename(f).lower().endswith(".!qb") for f in all_files):
            # 有未完成文件时，仍清理已空的文件夹
            self._clean_empty_dirs(path_a0)
            return

        # 清理
        deleted = 0
        remaining_videos = []
        for full in all_files:
            f = os.path.basename(full)
            fl = f.lower()
            try:
                if fl.endswith((".url", ".html", ".txt", ".torrent")):
                    os.remove(full)
                    deleted += 1
                elif fl.endswith((".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".ico")):
                    os.remove(full)
                    deleted += 1
                elif fl.endswith((".mp4", ".mkv", ".avi", ".wmv", ".mov", ".flv")):
                    size = os.path.getsize(full)
                    if size <= 50 * 1024 * 1024:
                        os.remove(full)
                        deleted += 1
                    else:
                        remaining_videos.append(full)
            except Exception as e:
                self.log(f"清理失败 {f}：{type(e).__name__}")
        if deleted:
            self.log(f"A0 清理完成，删除 {deleted} 项")

        # 分集识别（按文件夹）
        rules = [r.strip() for r in self.config.get("multipart_rules", "").splitlines() if r.strip()]
        for folder in folders:
            self.rename_multipart(folder, rules)

        # 重新收集大视频（可能已重命名）
        remaining_videos = []
        for root, dirs, files in os.walk(path_a0):
            for f in files:
                if f.lower().endswith((".mp4", ".mkv", ".avi", ".wmv", ".mov", ".flv")):
                    full = os.path.join(root, f)
                    try:
                        if os.path.getsize(full) > 50 * 1024 * 1024:
                            remaining_videos.append(full)
                    except:
                        pass

        # 移动到 A1
        moved = 0
        for full in remaining_videos:
            f = os.path.basename(full)
            dest = os.path.join(path_a1, f)
            try:
                if os.path.exists(dest):
                    action = self.ask_conflict(f)
                    if action == "skip":
                        self.log(f"跳过（已存在）：{f}")
                        continue
                    elif action == "rename":
                        base, ext = os.path.splitext(dest)
                        i = 1
                        while os.path.exists(f"{base}-cd{i}{ext}"):
                            i += 1
                        dest = f"{base}-cd{i}{ext}"
                        self.log(f"重命名为：{os.path.basename(dest)}")
                self.move_with_progress(full, dest)
                moved += 1
            except Exception as e:
                self.log(f"移动失败 {f}：{type(e).__name__}: {e}")
        if moved:
            self.log(f"A0 → A1 移动 {moved} 个视频")

        # 清理空文件夹
        self._clean_empty_dirs(path_a0)

    def _clean_empty_dirs(self, path):
        """递归删除空文件夹（忽略系统隐藏文件）"""
        ignore = {"thumbs.db", "desktop.ini", ".ds_store"}
        for root, dirs, files in os.walk(path, topdown=False):
            for d in dirs:
                full = os.path.join(root, d)
                try:
                    items = os.listdir(full)
                    # 过滤系统文件
                    real = [i for i in items if i.lower() not in ignore and not i.startswith(".")]
                    if not real:
                        # 先删系统文件
                        for i in items:
                            try:
                                os.remove(os.path.join(full, i))
                            except:
                                pass
                        os.rmdir(full)
                        self.log(f"删除空文件夹：{d}")
                except Exception as e:
                    self.log(f"删除空文件夹失败 {d}：{type(e).__name__}")

    def monitor_loop(self):
        path_a0 = self.path_a0.get()
        path_a1 = self.path_a.get()
        while self.is_running:
            try:
                # 处理 A0
                if path_a0 and os.path.isdir(path_a0):
                    self.process_a0()

                # A1 触发 JavTurbo
                if path_a1 and os.path.isdir(path_a1):
                    if self.has_video_in_a(path_a1):
                        self.log("A1 检测到视频，开始处理...")
                        if self.trigger_javturbo():
                            self.log("等待刮削完成...")
                            for i in range(40):
                                if not self.has_video_in_a(path_a1):
                                    self.log("A1 已清空")
                                    break
                                if i % 5 == 0:
                                    self.log(f"仍在等待刮削... ({i*3}秒)")
                                time.sleep(3)
                            else:
                                self.log("等待超时，A1 仍有视频")
                            self.close_javturbo()
                            self.log("本轮刮削完成")

                classified = self.classify_from_b()
                self.processed_count += classified

                # 心跳（首次 60 秒，之后 10 分钟）
                heartbeat_interval = 60 if self.processed_count == 0 and time.time() - self.last_heartbeat < 120 else 600
                if time.time() - self.last_heartbeat > heartbeat_interval:
                    a1_status = "有视频" if path_a1 and self.has_video_in_a(path_a1) else "空闲"
                    b_count = len([n for n in os.listdir(self.path_b.get()) if os.path.isdir(os.path.join(self.path_b.get(), n))]) if os.path.isdir(self.path_b.get()) else 0
                    empty_c = self.cleanup_empty_c()
                    self.log(f"心跳：监控正常，A1 {a1_status} / B 待分类 {b_count} 个 / 本轮已处理 {self.processed_count} / C 清理空文件夹 {empty_c}")
                    self.last_heartbeat = time.time()
                time.sleep(5)
            except Exception as e:
                self.log(f"监控出错：{type(e).__name__}: {e}")
                time.sleep(5)

    def on_close(self):
        self.save_config()
        self.root.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = JavOrganizer(root)
    root.mainloop()
