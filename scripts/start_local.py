"""Interactive launcher for the real local test workspace; no token in command line."""

import argparse
import json
import os
from pathlib import Path
import queue
import sys
import threading
import webbrowser

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from aibotmanh.local_test import LaunchError, LaunchOptions, LocalTestServer
from aibotmanh.providers import VILAO_BASE_URL


def main():
    import tkinter as tk
    from tkinter import ttk
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--autostart',action='store_true')
    parser.add_argument('--port',type=int,default=8000)
    args=parser.parse_args()
    root=tk.Tk();root.title('AIBotManh · Chạy thử trên máy này');root.geometry('690x690');root.minsize(620,640)
    app=LauncherWindow(root,tk,ttk,args.port)
    if args.autostart:root.after(300,app.start)
    root.mainloop()


class LauncherWindow:
    def __init__(self,root,tk,ttk,port=8000,db_path=None,state_path=None):
        self.root=root;self.tk=tk;self.server=None;self.thread=None;self.closing=False;self.state_written=False;self.events=queue.Queue()
        self.db_path=Path(db_path) if db_path else ROOT/'data/local-test/workspace.db'
        self.state_path=Path(state_path) if state_path else ROOT/'data/local-test/launcher-state.json'
        self.port=tk.StringVar(value=str(port));self.mode=tk.StringVar(value='disabled')
        self.previous_mode=self.mode.get()
        self.model=tk.StringVar();self.endpoint=tk.StringVar();self.key=tk.StringVar()
        self.coding_key=tk.StringVar()
        self.sources=tk.BooleanVar(value=True);self.audit=tk.BooleanVar(value=True);self.worker=tk.BooleanVar(value=True)
        self.status=tk.StringVar(value='Sẵn sàng. Dữ liệu test được lưu riêng tại data/local-test/workspace.db.')
        canvas=tk.Canvas(root,highlightthickness=0);scroll=ttk.Scrollbar(root,orient='vertical',command=canvas.yview)
        scroll.pack(side='right',fill='y');canvas.pack(side='left',fill='both',expand=True);canvas.configure(yscrollcommand=scroll.set)
        frame=ttk.Frame(canvas,padding=22);window=canvas.create_window((0,0),window=frame,anchor='nw');frame.columnconfigure(1,weight=1)
        frame.bind('<Configure>',lambda event:canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>',lambda event:canvas.itemconfigure(window,width=event.width))
        ttk.Label(frame,text='AIBotManh · Bản test local',font=('SF Pro Display' if sys.platform=='darwin' else 'Segoe UI',17,'bold')).grid(row=0,column=0,columnspan=2,sticky='w',pady=(0,10))
        ttk.Label(frame,text='Backend thật · chỉ 127.0.0.1 · không tự gọi AI hoặc crawl lúc khởi động.',wraplength=610).grid(row=1,column=0,columnspan=2,sticky='w',pady=(0,12))
        labels=[('Cổng local',self.port),('Model ID',self.model),('Endpoint compatible',self.endpoint),('API key (chỉ trong phiên)',self.key)]
        self.inputs=[]
        for row,(label,value) in zip((2,4,5,6),labels):
            ttk.Label(frame,text=label).grid(row=row,column=0,sticky='w',pady=7)
            field=ttk.Entry(frame,textvariable=value,show='*' if row==6 else '')
            field.grid(row=row,column=1,sticky='ew',pady=7);self.inputs.append(field)
            if row==5:self.endpoint_input=field
        ttk.Label(frame,text='Chế độ AI').grid(row=3,column=0,sticky='w')
        modes=ttk.Combobox(frame,textvariable=self.mode,values=('disabled','inherit','openai','openai-compatible','vilao'),state='readonly')
        modes.grid(row=3,column=1,sticky='ew');self.inputs.append(modes)
        modes.bind('<<ComboboxSelected>>',self.change_mode)
        ttk.Label(frame,text='vilao: dùng endpoint Vilao có sẵn và khóa Chat riêng. disabled: thử chức năng local không cần model. inherit: dùng cấu hình từ shell.',wraplength=610).grid(row=7,column=0,columnspan=2,sticky='w',pady=10)
        self.source_box=ttk.Checkbutton(frame,text='Bật nguồn công khai vimicro.vn nếu workspace chưa có nguồn',variable=self.sources)
        self.source_box.grid(row=8,column=0,columnspan=2,sticky='w',pady=5);self.inputs.append(self.source_box)
        self.audit_box=ttk.Checkbutton(frame,text='Chạy System Auditor mỗi 5 phút cho VIMICRO',variable=self.audit)
        self.audit_box.grid(row=9,column=0,columnspan=2,sticky='w',pady=5);self.inputs.append(self.audit_box)
        self.worker_box=ttk.Checkbutton(frame,text='Chạy worker nền liên tục (tự xử lý nhiệm vụ trong hàng đợi)',variable=self.worker)
        self.worker_box.grid(row=10,column=0,columnspan=2,sticky='w',pady=5);self.inputs.append(self.worker_box)
        self.start_button=ttk.Button(frame,text='Khởi động bản test',command=self.start);self.start_button.grid(row=11,column=0,columnspan=2,sticky='ew',pady=12)
        self.copy_button=ttk.Button(frame,text='1. Sao chép token đăng nhập',command=self.copy_token,state='disabled');self.copy_button.grid(row=12,column=0,columnspan=2,sticky='ew',pady=4)
        self.open_button=ttk.Button(frame,text='2. Mở AIBotManh',command=self.open_browser,state='disabled');self.open_button.grid(row=13,column=0,columnspan=2,sticky='ew',pady=4)
        ttk.Label(frame,textvariable=self.status,wraplength=610).grid(row=14,column=0,columnspan=2,sticky='w',pady=12)
        ttk.Label(frame,text='Dán token vào trang đăng nhập. Giữ cửa sổ này để server, worker và observer chạy; đóng để dừng. Không gửi token/API key qua chat.',wraplength=610).grid(row=15,column=0,columnspan=2,sticky='w')
        root.protocol('WM_DELETE_WINDOW',self.close)
        ttk.Label(frame,text='GitHub token cho Coding (tùy chọn, chỉ trong phiên)').grid(row=16,column=0,columnspan=2,sticky='w')
        coding_entry=ttk.Entry(frame,textvariable=self.coding_key,show='*');coding_entry.grid(row=17,column=0,columnspan=2,sticky='ew');self.inputs.append(coding_entry)
        root.after(150,self.poll)

    def change_mode(self,_event):
        mode=self.mode.get()
        previous=self.previous_mode
        if mode==previous:return
        self.previous_mode=mode
        self.key.set('')
        if mode=='vilao':
            self.endpoint.set(VILAO_BASE_URL)
            self.endpoint_input.configure(state='readonly')
            self.model.set('claude-opus-5')
        else:
            if previous=='vilao':
                self.endpoint.set('')
            self.endpoint_input.configure(state='normal')

    def start(self):
        if self.closing or self.thread and self.thread.is_alive() or self.server and self.server.alive():return
        try:
            options=LaunchOptions(port=int(self.port.get().strip()),db_path=self.db_path,model_mode=self.mode.get().strip(),model=self.model.get().strip(),base_url=self.endpoint.get().strip(),api_key=self.key.get().strip(),enable_vimicro=self.sources.get(),auto_audit=self.audit.get(),auto_worker=self.worker.get())
            options.coding_github_token=self.coding_key.get().strip()
            self.server=LocalTestServer(options)
        except (ValueError,LaunchError) as error:
            self.status.set(str(error) if isinstance(error,LaunchError) else 'Cổng không hợp lệ.');return
        self.start_button.configure(state='disabled')
        for field in self.inputs:field.configure(state='disabled')
        self.status.set('Đang khởi động và xác minh đúng backend của phiên này…')
        server=self.server
        def work():
            try:server.start();self.events.put(('ready',None))
            except LaunchError as error:self.events.put(('error',str(error)))
            except Exception:self.events.put(('error','Không khởi động được phiên test local.'))
        self.thread=threading.Thread(target=work,daemon=True);self.thread.start()

    def poll(self):
        if self.closing:return
        try:
            while True:
                event,value=self.events.get_nowait()
                if event=='ready':
                    self.key.set('')
                    self.coding_key.set('')
                    self.copy_button.configure(state='normal');self.open_button.configure(state='normal')
                    self.status.set('Đã chạy '+self.server.url+'. '+(' '.join(self.server.warnings) if self.server.warnings else 'Sao chép token rồi mở ứng dụng.'))
                    self.write_state('ready')
                else:
                    self.status.set(value);self.reset_controls()
        except queue.Empty:pass
        if self.server and self.server.ready and not self.server.alive():
            self.server.stop();self.status.set('Backend đã dừng. Dữ liệu test vẫn được giữ; khởi động lại để tiếp tục.');self.reset_controls();self.write_state('stopped')
        self.root.after(150,self.poll)

    def reset_controls(self):
        self.start_button.configure(state='normal');self.copy_button.configure(state='disabled');self.open_button.configure(state='disabled')
        for field in self.inputs:field.configure(state='readonly' if field.winfo_class()=='TCombobox' else 'normal')
        if self.mode.get()=='vilao':self.endpoint_input.configure(state='readonly')

    def copy_token(self):
        if not self.server or not self.server.ready:return
        self.root.clipboard_clear();self.root.clipboard_append(self.server.token);self.root.update_idletasks()
        self.status.set('Đã sao chép token của phiên này. Dán vào trang đăng nhập; không chia sẻ token.')

    def open_browser(self):
        if self.server and self.server.ready:webbrowser.open(self.server.url)

    def write_state(self,status):
        # Non-secret operational metadata only; never used to kill/attach by PID.
        path=self.state_path
        try:
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(json.dumps({'status':status,'url':self.server.url,'launcher_pid':os.getpid(),'run_mode':'local-test'}),encoding='utf-8')
            self.state_written=True
        except OSError:pass

    def close(self):
        self.closing=True
        if self.server:
            self.server.stop()
            try:
                if self.root.clipboard_get()==self.server.token:self.root.clipboard_clear()
            except self.tk.TclError:pass
            if self.state_written:self.write_state('stopped')
        self.key.set('');self.coding_key.set('');self.root.destroy()


if __name__=='__main__':main()
