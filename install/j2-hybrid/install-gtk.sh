#!/usr/bin/env bash
set -euo pipefail
CONFIG=/etc/xdg/labwc/rc.xml
BACKUP=$CONFIG.bak
HELPER=/usr/local/bin/j2_shutdown_display
if [[ ${1:-} == --preview ]]; then
    [[ $# == 1 && -x "$HELPER" ]] || { echo 'Install the helper first'; exit 1; }
    export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
    if [[ -z ${WAYLAND_DISPLAY:-} ]]; then
        sockets=()
        for socket in "$XDG_RUNTIME_DIR"/wayland-*; do
            [[ -S "$socket" ]] && sockets+=("$socket")
        done
        [[ ${#sockets[@]} == 1 ]] || { echo 'Cannot identify a unique Wayland socket; set WAYLAND_DISPLAY or run from the desktop'; exit 1; }
        export WAYLAND_DISPLAY=${sockets[0]##*/}
    fi
    export GDK_BACKEND=wayland
    exec "$HELPER" --preview
fi
[[ $# == 0 ]] || { echo 'Usage: enable_j2_power_button.sh [--preview]'; exit 1; }
if (( EUID != 0 )); then exec sudo bash "$0" "$@"; fi
command -v labwc >/dev/null || { echo 'ERROR: Labwc not installed'; exit 1; }
[[ -f "$CONFIG" ]] || { echo "ERROR: Missing $CONFIG"; exit 1; }
check_deps() { /usr/bin/python3 -c 'import gi, cairo; gi.require_foreign("cairo"); gi.require_version("Gtk", "3.0"); from gi.repository import Gtk'; }
if ! check_deps; then
    apt-get install -y python3-gi gir1.2-gtk-3.0 python3-cairo python3-gi-cairo
    check_deps
fi
if ! command -v wlrctl >/dev/null; then
    if ! apt-get install -y wlrctl; then
        echo 'WARNING: wlrctl unavailable; shutdown still works without pointer movement.' >&2
    fi
fi
/usr/bin/python3 - "$CONFIG" "$BACKUP" "$HELPER" <<'PY'
import sys, pathlib, re, shutil, os, tempfile
import xml.etree.ElementTree as ET
p, backup, helper = map(pathlib.Path, sys.argv[1:])
def binding(data):
    keys = [e for e in ET.fromstring(data).iter() if e.tag.split('}')[-1] == 'keybind' and e.get('key') == 'XF86PowerOff']
    if len(keys) != 1: raise ValueError('Expected exactly one XF86PowerOff binding')
    commands = [e for e in keys[0].iter() if e.tag.split('}')[-1] == 'command']
    if len(commands) != 1: raise ValueError('Expected exactly one command')
    return (commands[0].text or '').strip()
def atomic(path, data, mode, owner=None):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.'+path.name+'.')
    try:
        with os.fdopen(fd,'wb') as f: f.write(data)
        os.chmod(name, mode)
        if owner: os.chown(name,*owner)
        os.replace(name,path)
    finally:
        if os.path.exists(name): os.unlink(name)
source = '''#!/usr/bin/python3
import os, sys, fcntl, subprocess, math, cairo
import gi
 gi_placeholder
'''.replace(' gi_placeholder','') + '''gi.require_version("Gtk", "3.0")
gi.require_foreign("cairo")
from gi.repository import Gtk, GLib, Gdk
preview = "--preview" in sys.argv
if not preview:
    lock = open(os.path.join(os.environ["XDG_RUNTIME_DIR"], "j2-shutdown.lock"), "a")
    try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError: sys.exit(0)
win = Gtk.Window(title="Shutting down")
win.set_decorated(False)
win.fullscreen()
provider = Gtk.CssProvider()
provider.load_from_data(b"window, eventbox {background: #000; color: #fff;} label {color: #fff;}")
Gtk.StyleContext.add_provider_for_screen(win.get_screen(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
box.set_valign(Gtk.Align.CENTER)
box.set_halign(Gtk.Align.CENTER)
icon = Gtk.DrawingArea()
icon.set_size_request(96, 96)
def draw_power(widget, cr):
    w, h = widget.get_allocated_width(), widget.get_allocated_height()
    scale = min(w, h) / 100.0
    cr.translate((w - 100 * scale) / 2, (h - 100 * scale) / 2)
    cr.scale(scale, scale)
    cr.set_source_rgb(1, 1, 1)
    cr.set_line_width(7)
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.arc(50, 53, 36, -math.pi / 3, 4 * math.pi / 3)
    cr.stroke()
    cr.move_to(50, 8)
    cr.line_to(50, 46)
    cr.stroke()
    return False
icon.connect("draw", draw_power)
box.pack_start(icon, False, False, 0)
for markup in ( '<span size="36000" weight="bold">SHUTTING DOWN</span>', '<span size="18000" foreground="#aaaaaa">Please wait...</span>'):
    label = Gtk.Label()
    label.set_markup(markup)
    box.pack_start(label, False, False, 0)
surface = Gtk.EventBox()
surface.set_visible_window(True)
surface.set_above_child(True)
surface.set_hexpand(True)
surface.set_vexpand(True)
surface.add(box)
win.add(surface)
win.connect("destroy", Gtk.main_quit)
def finish():
    if preview:
        Gtk.main_quit()
    else:
        try:
            subprocess.run(["systemctl", "poweroff"], check=True)
        except (OSError, subprocess.CalledProcessError) as e:
            print("Shutdown failed:", e, file=sys.stderr)
            Gtk.main_quit()
    return False
# Move the pointer once; failure must not prevent shutdown.
def move_pointer():
    try:
        subprocess.Popen(["wlrctl", "pointer", "move", "-10000", "-10000"])
    except OSError as e:
        print("Pointer move unavailable:", e, file=sys.stderr)
    return False
win.show_all()
win.present()
GLib.timeout_add(100, move_pointer)
GLib.timeout_add(2000, finish)
Gtk.main()
'''
try:
    original=p.read_bytes(); current=binding(original); target=str(helper)
    print('Current power button command:',current)
    if current not in ('pwrkey','systemctl poweroff',target): raise ValueError('Unexpected existing command; no changes made')
    pattern=rb'(<keybind\b[^>]*\bkey=["\']XF86PowerOff["\'][^>]*>)(.*?)(</keybind\s*>)'
    def replace(m):
        body,n=re.subn(rb'(<command>\s*)'+re.escape(current.encode())+rb'(\s*</command>)',lambda x:x[1]+target.encode()+x[2],m[2])
        if n!=1: raise ValueError('Unexpected command formatting')
        return m[1]+body+m[3]
    updated,n=re.subn(pattern,replace,original,flags=re.S)
    if n!=1 or binding(updated)!=target: raise ValueError('Pre-write XML verification failed')
    compile(source,str(helper),'exec')
    if not backup.exists(): shutil.copy2(p,backup); print('Backup created:',backup)
    else: print('Existing backup preserved:',backup)
    atomic(helper,source.encode(),0o755)
    if updated!=original:
        st=p.stat(); atomic(p,updated,st.st_mode & 0o7777,(st.st_uid,st.st_gid))
    if binding(p.read_bytes())!=target or helper.read_text()!=source or not os.access(helper,os.X_OK): raise ValueError('Final verification failed')
    print('PASS: XML binding and executable helper verified')
except (OSError,ValueError,ET.ParseError) as e: sys.exit('ERROR: '+str(e))
PY
grep -n -A 4 'XF86PowerOff' "$CONFIG"
printf '\n%s\n' '========== J2 POWER BUTTON: INSTALLATION COMPLETE =========='
printf '%s\n' 'Preview (run as pi, without sudo; no shutdown):'
printf '  bash %q --preview\n' "$0"
cat <<'INFO'

Direct preview (from the graphical desktop):
  /usr/local/bin/j2_shutdown_display --preview

Expected behavior:
  Brief press: full-screen SHUTTING DOWN message for two seconds,
  then graceful poweroff. The onboard button behaves the same way.
  Brief press after shutdown: power on (with power connected).
  Avoid holding the button: this can force an unsafe shutdown.
  Preview also moves the pointer; it does not restore its position.

Activation:
  Reboot if this is the first installation or the binding changed.
  If the binding was already active, helper updates work immediately.
  To reboot later: sudo reboot

Verify the binding:
  grep -n -A 4 XF86PowerOff /etc/xdg/labwc/rc.xml

Restore the saved configuration (inspect the backup first):
  sudo cp /etc/xdg/labwc/rc.xml.bak /etc/xdg/labwc/rc.xml
  sudo reboot

Notes:
  Preview requires a running graphical Wayland session.
  SSH preview works as the desktop user if its socket can be detected.
  The notification ends when the graphical session terminates.
  Package updates may overwrite the system-wide Labwc configuration.
INFO
if command -v wlrctl >/dev/null; then
    echo 'Pointer: wlrctl installed; top-left movement requires compositor support.'
else
    echo 'WARNING: wlrctl missing; pointer movement will be skipped or fail.'
fi
printf '%s\n\n' '============================================================'
if [[ -t 0 ]]; then
    read -r -p 'Reboot now? [y/N] ' answer || exit 0
    if [[ "$answer" =~ ^[Yy]([Ee][Ss])?$ ]]; then systemctl reboot; fi
fi
