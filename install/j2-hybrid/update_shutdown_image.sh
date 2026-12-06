#!/usr/bin/env bash
# Run after replacing theme/shutdown.png. No reboot or shutdown is performed.
set -euo pipefail
base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
[[ $# -le 1 ]] || { echo 'Usage: update_shutdown_image.sh [image.png]' >&2; exit 2; }
image=$(realpath -- "${1:-$base/theme/shutdown.png}")
[[ -f "$image" ]] || { echo "Missing image: $image" >&2; exit 1; }
if (( EUID != 0 )); then exec sudo bash "$base/update_shutdown_image.sh" "$image"; fi
/usr/bin/python3 - "$image" <<'PY'
import sys, os, pathlib, tempfile, shutil, stat
import gi
gi.require_version('GdkPixbuf', '2.0')
from gi.repository import GdkPixbuf
src = pathlib.Path(sys.argv[1])
helper = pathlib.Path('/usr/local/bin/j2_shutdown_display')
image = pathlib.Path('/usr/share/plymouth/themes/j2-shutdown/shutdown.png')
if not helper.is_file() or not image.is_file():
    sys.exit('Install the hybrid shutdown package first.')
data = src.read_bytes()
if not data.startswith(b'\x89PNG\r\n\x1a\n'):
    sys.exit('Input must be a PNG image.')
loader = GdkPixbuf.PixbufLoader.new_with_type('png')
loader.write(data); loader.close()
pix = loader.get_pixbuf()
print(f'Validated PNG: {pix.get_width()} x {pix.get_height()}')
old = helper.read_text()
marker = '# J2_SHARED_PNG_V1'
if marker in old:
    new = old
else:
    start = 'box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)'
    end = 'surface = Gtk.EventBox()'
    if old.count(start) != 1 or old.count(end) != 1 or 'surface.add(box)' not in old:
        sys.exit('Unrecognized GTK helper; no changes made.')
    a, b = old.index(start), old.index(end)
    if a >= b: sys.exit('Unexpected helper layout; no changes made.')
    new = old[:a] + '''# J2_SHARED_PNG_V1
from gi.repository import GdkPixbuf
image_path = "/usr/share/plymouth/themes/j2-shutdown/shutdown.png"
try:
    artwork = GdkPixbuf.Pixbuf.new_from_file(image_path)
except GLib.Error as e:
    print("Cannot load shutdown artwork:", e, file=sys.stderr)
    artwork = None
box = Gtk.DrawingArea()
box.set_hexpand(True)
box.set_vexpand(True)
def draw_artwork(widget, cr):
    w, h = widget.get_allocated_width(), widget.get_allocated_height()
    cr.set_source_rgb(0, 0, 0)
    cr.paint()
    if artwork is not None and w > 0 and h > 0:
        iw, ih = artwork.get_width(), artwork.get_height()
        scale = min(1.0, w / iw, h / ih)
        cr.translate((w - iw * scale) / 2, (h - ih * scale) / 2)
        cr.scale(scale, scale)
        Gdk.cairo_set_source_pixbuf(cr, artwork, 0, 0)
        cr.paint()
    return False
box.connect("draw", draw_artwork)
''' + old[b:]
compile(new, str(helper), 'exec')
def atomic(path, content, mode):
    fd, name = tempfile.mkstemp(prefix='.'+path.name+'.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f: f.write(content)
        os.chmod(name, mode)
        os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)
for p in (helper, image):
    backup = p.with_name(p.name + '.pre-shared-image.bak')
    if not backup.exists(): shutil.copy2(p, backup)
old_image = image.read_bytes()
try:
    atomic(image, data, 0o644)
    if new != old: atomic(helper, new.encode(), 0o755)
except Exception:
    atomic(image, old_image, 0o644)
    raise
print('Updated shared image and GTK helper. Original backups preserved.')
PY
printf '\nBoth splash screens now use the installed PNG.\nGTK preview (as pi):\n  bash %q --preview\nPlymouth preview (SSH; save desktop work first):\n  bash %q --preview-plymouth\nNo reboot required.\n' "$base/enable_j2_power_button.sh" "$base/enable_j2_power_button.sh"
