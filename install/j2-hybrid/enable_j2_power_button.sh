#!/usr/bin/env bash
set -euo pipefail
base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
state=/etc/j2-shutdown
unit=plymouth-poweroff.service
drop=/etc/systemd/system/$unit.d/90-j2-shutdown.conf
theme=/usr/share/plymouth/themes/j2-shutdown
mode=${1:---install}
[[ $# -le 1 ]] || exit 2
case "$mode" in
 --help) echo 'Usage: enable_j2_power_button.sh [--install|--preview|--preview-plymouth|--status|--restore|--restore-gtk]'; exit;;
 --preview) exec bash "$base/install-gtk.sh" --preview;;
 --status) systemctl cat "$unit"; systemctl list-dependencies --all --plain --no-pager poweroff.target | grep -i plymouth || true; grep -A4 XF86PowerOff /etc/xdg/labwc/rc.xml; ls -l "$theme" "$drop"; cat /proc/cmdline; exit;;
 --install|--preview-plymouth|--restore|--restore-gtk) ;;
 *) echo 'Unknown argument; use --help'; exit 2;;
esac
if (( EUID != 0 )); then exec sudo bash "$base/enable_j2_power_button.sh" "$mode"; fi
case "$mode" in
 --install)
  apt-get install -y plymouth plymouth-themes
  systemctl cat "$unit" >/dev/null
  if ! systemctl list-dependencies --all --plain --no-pager poweroff.target | grep -F "$unit" >/dev/null; then
    echo 'ERROR: vendor Plymouth poweroff service is not in the poweroff dependency tree; refusing to alter shutdown ordering.'; exit 1
  fi
  if grep -Eq '(^| )(nosplash|plymouth.enable=0)( |$)' /proc/cmdline; then echo 'WARNING: kernel command line may disable Plymouth; no boot settings changed.'; fi
  install -d "$state" "$theme" "$(dirname "$drop")"
  # Ensure the bind mount destination exists without replacing an existing config.
  if [[ ! -e /etc/plymouth/plymouthd.conf ]]; then echo 'ERROR: missing /etc/plymouth/plymouthd.conf; refusing to create global boot configuration'; exit 1; fi
  install -m 644 "$base/theme/"* "$theme/"
  install -m 644 "$base/shutdown.conf" "$state/plymouthd.conf"
  install -m 644 "$base/90-j2-shutdown.conf" "$drop"
  systemctl daemon-reload
  systemd-analyze verify "$unit"
  bash "$base/install-gtk.sh" </dev/null
  echo 'PASS: files installed and systemd unit verified (not a hardware test).'
  ;;
 --restore)
  rm -f "$drop"; systemctl daemon-reload
  rm -f "$theme/j2-shutdown.plymouth" "$theme/j2-shutdown.script" "$theme/shutdown.png" "$state/plymouthd.conf"
  echo 'Plymouth override removed; GTK shutdown remains active.'; exit;;
 --restore-gtk)
  [[ -f /etc/xdg/labwc/rc.xml.bak ]] || { echo 'No Labwc backup'; exit 1; }
  cp -a /etc/xdg/labwc/rc.xml.bak /etc/xdg/labwc/rc.xml
  echo 'Saved Labwc configuration restored; reboot to activate. Plymouth unchanged.'; exit;;
 --preview-plymouth)
  [[ -f "$state/plymouthd.conf" ]] || { echo 'Install first'; exit 1; }
  [[ -t 0 ]] || { echo 'Interactive SSH terminal required'; exit 1; }
  read -r -p 'Run from SSH only. This closes graphical apps and restarts the desktop. Continue? [y/N] ' answer
  [[ $answer == [yY] ]] || exit 0
  desktop_active=0
  if systemctl is-active --quiet display-manager; then desktop_active=1; fi
  restore_desktop() {
    plymouth quit || true
    if (( desktop_active )); then systemctl start display-manager; fi
  }
  trap restore_desktop EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  systemctl stop display-manager
  plymouth quit || true
  sleep 2
  if plymouth --ping; then echo 'Plymouth still active; refusing preview'; exit 1; fi
  systemd-run --wait --collect --pipe \
    --property=Type=exec --property=RuntimeMaxSec=30s \
    --property="BindReadOnlyPaths=$state/plymouthd.conf:/etc/plymouth/plymouthd.conf" \
    /bin/bash -c '
      set -e
      trap "plymouth quit || true" EXIT
      chvt 1
      plymouthd --mode=shutdown --tty=/dev/tty1 --debug --debug-file=/tmp/j2-custom-debug.log
      plymouth show-splash
      sleep 10
    '
  exit;;
esac
cat <<'INFO'
=== Hybrid shutdown installation complete ===
GTK preview (as desktop user, no sudo):
  bash enable_j2_power_button.sh --preview
Plymouth preview (SSH only; closes graphical apps, restores desktop):
  bash enable_j2_power_button.sh --preview-plymouth
Status:
  bash enable_j2_power_button.sh --status
Remove only Plymouth customization:
  bash enable_j2_power_button.sh --restore
Restore saved Labwc binding separately:
  bash enable_j2_power_button.sh --restore-gtk
Reboot if Labwc binding was newly changed: sudo reboot
Briefly press J2 for actual shutdown; do not hold it.
Boot theme and initramfs were not explicitly changed. Package installation may run normal package hooks.
Plymouth handoff and DRM rendering require hardware testing.
INFO
