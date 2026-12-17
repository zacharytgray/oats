"""Exercise the built frontend in WebKitGTK with no network or login."""
import os
from pathlib import Path
import subprocess
import tempfile
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")


fixture = """
window.events = []
const meeting = {id:'example',title:'Design',started:'2026-12-16T10:00:00-06:00',
  duration:0,notes:'',lines:[],folder:'',status:'Draft'}
window.__TAURI__ = {core:{invoke:async(_, {message})=>{
  if(message.op==='edit')events.push(message.folder)
  return {items:[meeting],detail:meeting,connected:true,active:null,
    folders:[{id:'mock',name:'Team',visibility:'workspace',audience:'All members'}]}
}}}
window.addEventListener('load',()=>{
  const menu=document.getElementById('folder')
  if(menu.disabled || menu.value || menu.options.length!==2)throw Error('default')
  let warning=''
  window.confirm=text=>{warning=text;return false}
  menu.value='mock'
  menu.dispatchEvent(new Event('change'))
  if(menu.value!=='' || events.length || !warning.includes('All members'))throw Error('cancel')
  window.confirm=()=>true
  menu.value='mock'
  menu.dispatchEvent(new Event('change'))
  if(events.join()!=='mock')throw Error('save')
  document.title='Passed'
})
window.onerror=message=>{document.title='Failed: '+message}
"""


def check():
    from gi.repository import Gtk, WebKit2, GLib
    window = Gtk.Window()
    view = WebKit2.WebView()
    window.add(view)
    window.show_all()
    base = Path("dist").resolve()
    html = (base / "index.html").read_text().replace(
        '<script defer', '<script>'+fixture+'</script><script defer')
    view.connect("notify::title", lambda v, _: Gtk.main_quit() if v.get_title() != "Oats" else None)
    view.load_html(html, base.as_uri()+"/")
    GLib.timeout_add_seconds(8, Gtk.main_quit)
    Gtk.main()
    assert view.get_title() == "Passed", view.get_title()
    print("Passed private default, audience warning, cancellation and confirmed folder selection")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(HOME=tmp, WLR_BACKENDS="headless", WLR_RENDERER="pixman",
                          WLR_LIBINPUT_NO_DEVICES="1", WEBKIT_DISABLE_DMABUF_RENDERER="1")
        display = Path(tmp) / "display"
        config = Path(tmp) / "sway.conf"
        config.write_text(f"exec echo $WAYLAND_DISPLAY > {display}\n")
        with subprocess.Popen(["sway", "-c", config], stderr=subprocess.DEVNULL) as compositor:
            try:
                for _ in range(30):
                    if display.exists():
                        break
                    time.sleep(.1)
                os.environ["WAYLAND_DISPLAY"] = display.read_text().strip()
                check()
            finally:
                compositor.terminate()
