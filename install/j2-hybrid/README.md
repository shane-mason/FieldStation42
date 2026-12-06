# FieldStation42 — J2 Hybrid Shutdown

Installation, testing, troubleshooting and rollback for the Raspberry Pi 5 J2 momentary power button.

## Overview

A brief J2 press invokes a full-screen GTK shutdown message through Labwc. After two seconds, the helper requests a graceful `systemctl poweroff`. The custom Plymouth theme is intended to continue displaying the shutdown message after the desktop exits, until the system powers off. Both screens use a black background, white power symbol, **SHUTTING DOWN**, and gray **Please wait...** text. Pointer movement toward the upper-left corner is best effort, not guaranteed cursor hiding.

The existing boot theme (`pix` on the tested Pi) is preserved by using a shutdown-only Plymouth configuration. The installer does not explicitly change firmware settings or rebuild the initramfs; normal package installation hooks may still run.

## Requirements

- Raspberry Pi 5, Raspberry Pi OS / Debian 12 Bookworm, Labwc Wayland desktop and systemd.
- Tested environment: aarch64, kernel `6.12.93+rpt-rpi-2712`, Plymouth `22.02.122-3+rpt1`.
- Desktop user `pi` (or the actual logged-in desktop user), sudo access, connected monitor and SSH access for testing.
- Existing `/etc/xdg/labwc/rc.xml` with an `XF86PowerOff` binding, and `/etc/plymouth/plymouthd.conf`.
- Package repository access if dependencies are missing. The installer installs Plymouth and its themes, GTK 3/Python GI/Cairo dependencies as needed, and attempts to install `wlrctl`.

## 1. Install or update

Copy `j2_hybrid_shutdown_updated.zip` to `~/FieldStation42/install/` on the Pi. Back up any locally modified installer files before extracting over an existing directory. No uninstall is required for an update of this package.

```bash
cd ~/FieldStation42/install
unzip -o j2_hybrid_shutdown_updated.zip
cd j2-hybrid
bash enable_j2_power_button.sh --install
```

The installer requests sudo when needed, checks the `poweroff.target` dependency tree, installs the theme and systemd override, verifies the service, and configures the Labwc binding. It preserves an existing `rc.xml.bak`. An installation failure may leave some files installed; inspect the error and status before retrying.

Reboot to activate a newly changed Labwc binding (save work first):

```bash
sudo reboot
```

Reconnect after reboot and return to the installer directory:

```bash
cd ~/FieldStation42/install/j2-hybrid
```

## 2. Verify installation

```bash
bash enable_j2_power_button.sh --status
sudo plymouth-set-default-theme
sudo systemctl cat plymouth-poweroff.service
```

Confirm the Labwc power key calls `/usr/local/bin/j2_shutdown_display`, the poweroff dependency tree contains `plymouth-poweroff.service`, and the service has the following drop-in settings:

```ini
[Service]
BindReadOnlyPaths=/etc/j2-shutdown/plymouthd.conf:/etc/plymouth/plymouthd.conf
ExecStart=
ExecStart=/usr/sbin/plymouthd --mode=shutdown --attach-to-session --tty=/dev/tty1
```

The default theme should remain the original boot theme (observed as `pix`). An inactive poweroff service during normal desktop operation is expected.

## 3. Test the GTK splash

Run as the logged-in desktop user, **without sudo**, from the desktop terminal or SSH while the desktop is running:

```bash
bash enable_j2_power_button.sh --preview
```

Expected: the full-screen message appears for about two seconds and closes without shutting down. The pointer may move toward the upper-left corner. If SSH cannot identify a unique Wayland socket, use the desktop terminal or set `WAYLAND_DISPLAY` to the correct socket name. A direct desktop preview is also available:

```bash
/usr/local/bin/j2_shutdown_display --preview
```

## 4. Test the Plymouth splash

**Use SSH only. Save all graphical work first.** This preview stops the display manager, closes graphical applications and restarts the desktop if it was previously active. It does not request a shutdown.

```bash
bash enable_j2_power_button.sh --preview-plymouth
```

Enter `y` at the prompt. Watch the connected monitor, not the SSH terminal. The custom splash should appear for approximately ten seconds, then the desktop should return. A successful exit status alone does not establish that the splash was visible.

The revised preview clears an existing Plymouth daemon, waits two seconds, checks that Plymouth is no longer active, switches to VT1, and starts Plymouth with `--tty=/dev/tty1` while retaining the real kernel command line. A private systemd bind mount selects the custom theme without replacing the global boot configuration. Debug output is written to `/tmp/j2-custom-debug.log`.

## 5. Test the actual J2 shutdown

Save all work and ensure the Pi can be powered on again. Briefly press and release J2 once; do not hold the button. This test really powers off the Pi and disconnects SSH.

Expected sequence:

1. GTK shutdown screen appears immediately for about two seconds.
2. Graceful system shutdown begins without a confirmation dialog.
3. Plymouth displays the matching shutdown screen as the desktop releases the display.
4. The system powers off. A brief blank interval or early display loss may occur depending on hardware and shutdown ordering.

Power the Pi back on using the normal supported power-on method. Verify that the original boot splash and desktop still work. Do not disconnect power until shutdown has completed.

If persistent journal history is available, inspect the previous boot's shutdown logs:

```bash
sudo journalctl -b -1 -u plymouth-poweroff.service --no-pager
sudo journalctl -b -1 --no-pager | grep -Ei 'plymouth|poweroff|backlight' | tail -80
```

## Troubleshooting

### Black Plymouth preview or existing daemon

Check the debug log and graphics device ownership:

```bash
sudo pgrep -a plymouthd
sudo plymouth --ping; echo "Ping status: $?"
sudo grep -Ei 'error|fail|drm|renderer|device|theme|script|master|denied|console|terminal|png' /tmp/j2-custom-debug.log | tail -150
sudo fuser -v /dev/dri/card*
cat /proc/cmdline
```

A ping status of 1 normally indicates no responding daemon. The original preview showed a black screen even with Labwc stopped; the corrected VT1 preview with the original kernel command line and custom configuration displayed the splash successfully. The individual contribution of each change was not isolated.

If the desktop fails to return after a preview, run from SSH:

```bash
sudo plymouth quit || true
sudo systemctl start display-manager
```

### Theme or display problems

```bash
cat /etc/j2-shutdown/plymouthd.conf
ls -lh /usr/share/plymouth/themes/j2-shutdown/
file /usr/share/plymouth/themes/j2-shutdown/shutdown.png
find /usr/lib -path '*plymouth*' -name '*.so'
systemctl cat rpi-display-backlight.service
ls -l /sys/class/backlight/
```

The PNG is 600 x 230, RGB. The theme uses the Plymouth script plugin and centers the image, scaling down when needed. The Pi backlight service can turn off compatible display backlights during actual shutdown; do not disable it without establishing that it is responsible. The observed libpng sRGB profile warning in the default-theme debug test was not by itself evidence of failure.

### Dependency check fails

```bash
systemctl list-dependencies --all --plain --no-pager poweroff.target | grep -i plymouth
```

The updated installer checks `poweroff.target`, not `systemd-poweroff.service`. If the vendor poweroff service is missing, investigate the package/service configuration rather than forcing shutdown ordering changes.

## Rollback

Remove only the custom Plymouth configuration, keeping GTK shutdown active:

```bash
bash enable_j2_power_button.sh --restore
```

Restore the saved Labwc configuration separately (inspect the backup first; this restores the entire saved XML file, including any older unrelated settings):

```bash
bash enable_j2_power_button.sh --restore-gtk
sudo reboot
```

These commands do not uninstall dependencies or remove the GTK helper. The original Labwc backup is retained. The Plymouth restore removes the package's custom drop-in, theme files and shutdown-specific configuration, not the original boot theme.

## File layout

| Package file | Purpose |
| --- | --- |
| `enable_j2_power_button.sh` | Main installer, previews, status and rollback |
| `install-gtk.sh` | GTK helper and Labwc binding installer |
| `shutdown.conf` | Shutdown-only theme selection |
| `90-j2-shutdown.conf` | Systemd poweroff service override |
| `theme/j2-shutdown.plymouth` | Theme definition |
| `theme/j2-shutdown.script` | Image placement and scaling |
| `theme/shutdown.png` | Shutdown artwork |
| `README.txt` | Original package quick reference |

Installed locations: `/usr/local/bin/j2_shutdown_display`, `/etc/xdg/labwc/rc.xml` and its `.bak` backup, `/etc/j2-shutdown/plymouthd.conf`, `/etc/systemd/system/plymouth-poweroff.service.d/90-j2-shutdown.conf`, and `/usr/share/plymouth/themes/j2-shutdown/`.

## Validation status

- Single-press graceful shutdown and GTK splash: previously reported working.
- Custom Plymouth splash: visually confirmed on the Pi using the corrected manual preview.
- Original boot theme: confirmed as `pix` during diagnostics.
- Updated ZIP installation and full GTK-to-Plymouth handoff during actual poweroff: still require hardware verification. The vendor shutdown ordering is unchanged; a successful standalone preview does not guarantee a seamless real shutdown.

