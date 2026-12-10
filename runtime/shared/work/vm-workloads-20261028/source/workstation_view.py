from pathlib import Path
import tkinter as tk,json,re
from PIL import Image,ImageTk
root=Path.home()/'workloads';role=json.loads((root/'role.json').read_text());app=tk.Tk();app.title('Hermes · '+role['name']);app.geometry('1320x800+20+30');app.configure(bg='#101720');title=tk.Label(app,text='HERMES / '+role['name'],font=('Sans',19,'bold'),fg='#a9d65a',bg='#101720');title.pack(anchor='w',padx=18,pady=12)
status=tk.Label(app,text='Starting autonomous worker…',fg='#c8d6e5',bg='#101720');status.pack(anchor='w',padx=18)
frame=tk.PanedWindow(app,orient=tk.HORIZONTAL,bg='#101720');frame.pack(fill='both',expand=True,padx=12,pady=10)
left=tk.Frame(frame,bg='#101720');right=tk.Frame(frame,bg='#101720');frame.add(left,width=600);frame.add(right)
preview=tk.Label(left,text='Validated plots and artifacts will appear here as Hermes produces them.',fg='#b2c0cf',bg='#172330',wraplength=560);preview.pack(fill='both',expand=True)
report=tk.Text(left,height=14,bg='#172330',fg='#d5e0ea',wrap='word');report.pack(fill='both',expand=True,pady=8)
log=tk.Text(right,bg='#0c1015',fg='#b9d69d',font=('Monospace',10),wrap='word');log.pack(fill='both',expand=True)
photo=None;last_image=None
redact=lambda s:re.sub(r'(?i)(Bearer\s+|api[_-]?key[\s\"\x27:=]+)[^\s\"\x27,}]+',r'\1[redacted]',s)
def update():
 global photo,last_image
 try:
  d=json.loads((root/'status.json').read_text());status.configure(text=f"Autonomous {'working' if d.get('running') else 'continuing'} · turn {d['turn']} · Switchyard / Flint → Beam · files and sessions preserved")
  p=Path(d.get('log',''));text=p.read_text(errors='replace')[-14000:] if p.is_file() else 'Waiting for agent output…';log.delete('1.0','end');log.insert('1.0',redact(text));log.see('end')
  r=root/'STATUS.md';report.delete('1.0','end');report.insert('1.0',r.read_text()[-7000:] if r.exists() else 'Hermes is preparing its tools and first experiment. No completed result is claimed yet.')
  images=sorted((root/'evidence').rglob('*.png'),key=lambda p:p.stat().st_mtime) if (root/'evidence').exists() else []
  if images and (str(images[-1]),images[-1].stat().st_mtime)!=last_image:
   img=Image.open(images[-1]);img.thumbnail((590,430));photo=ImageTk.PhotoImage(img);preview.configure(image=photo,text='');last_image=(str(images[-1]),images[-1].stat().st_mtime)
 except (OSError,ValueError,tk.TclError):pass
 app.after(2000,update)
update();app.mainloop()
