import gi,json,os
from pathlib import Path
gi.require_version('Gtk','3.0')
from gi.repository import Gtk
out=Path('/tmp/hermes-computer-check.json')
w=Gtk.Window(title='Hermes Computer Check');w.set_default_size(420,220);w.move(500,300)
b=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=18);b.set_border_width(20);w.add(b)
label=Gtk.Label(label='Computer-use verification');b.pack_start(label,False,False,0)
e=Gtk.Entry();e.set_placeholder_text('Verification text');b.pack_start(e,False,False,0)
button=Gtk.Button(label='Verify input');b.pack_start(button,False,False,0)
button.connect('clicked',lambda _:out.write_text(json.dumps({'text':e.get_text(),'clicked':True,'pid':os.getpid()})))
w.connect('destroy',Gtk.main_quit);w.show_all();Gtk.main()
