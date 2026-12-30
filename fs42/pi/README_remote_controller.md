# 📱 FieldStation42 Remote Controller

Control your FieldStation42 server with a remote control. Use:
 * any IR remote using Flirc USB or customize keyboard mappings for direct control.
 * Your TV's remote if connected through HDMI

## 🚀 Quick Start with Flirc USB

**Flirc USB** lets you use any IR remote with your Raspberry Pi. It's the easiest way to get remote control working!

### 1. Set up Flirc USB
1. **Get Flirc**: Buy a [Flirc USB receiver](https://flirc.tv/) (~$20)
2. **Install Flirc software** on your computer:
   ```bash
   # Download from https://flirc.tv/more/flirc-usb
   # Or install via package manager
   sudo apt install flirc
   ```

3. **Program your remote** using the Flirc GUI. Pick one of the two schemes below.

   **Standard scheme (recommended for new setups).** The arrows and OK work like a normal TV remote, so they also work inside apps on executable channels (for example VacuumTube):
   - Numbers **0-9** → keyboard numbers `0-9`
   - **Home/Guide** → `Home`
   - **Direction pad Up / Down / Left / Right** → `Up` / `Down` / `Left` / `Right` arrows
   - **OK/Select** → `Enter`
   - **Back** → `Esc` or `Backspace` (passed to apps, FS42 ignores it)
   - **Channel Up / Down** → `Page Up` / `Page Down`
   - **Volume Up / Down / Mute** → the media keys `Volume Up` / `Volume Down` / `Mute`
   - **Last/Recall** → `F1`
   - **Power/Stop** → `End`

   Then, from your FieldStation42 folder, turn the scheme on and restart the remote controller:
   ```bash
   cp docs/examples/remote_controller_standard.json runtime/remote_controller.json
   systemctl --user restart fs42-remote-controller
   ```

   **Classic scheme.** The original FS42 layout. If your remote is already set up this way, you don't need to change anything:
   - Numbers **0-9** → keyboard numbers `0-9`
   - **Home/Guide** → `Home`
   - **Volume Up / Down** → `Right Arrow` / `Left Arrow`
   - **Channel Up / Down** → `Up Arrow` / `Down Arrow`
   - **Last/Recall** → `Backspace`
   - **Power/Stop** → `End`
   - **Direction pad Up / Down** → `Page Up` / `Page Down` (move up/down in the interactive guide and PPV)
   - **Direction pad Left / Right** → `[` / `]` (move left/right in the interactive guide)
   - **OK/Select** → `Enter`

   With the classic scheme, apps on executable channels see the arrow keys as well, so pressing up or down inside an app also changes the channel.

4. **Plug Flirc** into your Raspberry Pi and you're done!

### 2. Run the Remote Controller
```bash
# Install dependencies
pip install evdev requests

# Run (needs sudo for input device access)
sudo python3 remote_controller.py
```

## ⚙️ Customize Key Mappings

Don't have Flirc? Want different keys? Put your mappings in `runtime/remote_controller.json` and restart the remote controller. Each entry maps a function to a key name:

```json
{
  "key_mappings": {
    "show_guide": "g",
    "channel_up": "w",
    "channel_down": "s",
    "volume_up": "pageup",
    "volume_down": "pagedown",
    "power_stop": "space",
    "exit": "q"
  }
}
```

- A function you leave out keeps its classic key, unless your file already uses that key for something else.
- Set a function to `null` to turn it off. The standard scheme does this for `exit`, so Esc can be used as Back in apps.
- `docs/examples/remote_controller_standard.json` lists every function and is a good starting point.

The same file can also set `use_systemctl` and `systemctl_to_toggle`, which control what the power button does.

### Available Key Names
- **Letters**: `a` through `z`
- **Function keys**: `f1` through `f12`
- **Arrows**: `up`, `down`, `left`, `right`
- **Navigation**: `home`, `end`, `pageup`, `pagedown`, `insert`, `delete`
- **Punctuation**: `leftbrace` (`[`), `rightbrace` (`]`), `comma`, `dot`, `minus`, `equal`
- Any other Linux key name works too: it's the `KEY_` name in lowercase without the prefix (run `sudo evtest` to see them)
- **Common**: `space`, `enter`, `tab`, `backspace`, `esc`
- **Modifiers**: `leftshift`, `rightshift`, `leftctrl`, `rightctrl`, `leftalt`, `rightalt`

## 🔧 Configuration

### Server Settings
Change the FieldStation42 server location:
```bash
# Environment variables
FS42_HOST=192.168.1.100 FS42_PORT=8080 sudo python3 remote_controller.py

# Or edit the script directly
FS42_HOST = '192.168.1.100'
FS42_PORT = '8080'
```

These settings can be set on a commandline, or you can edit `~/.config/systemd/user/fs42-remote-controller.service` if you are using systemd to startup the service. Add an environment variable line to your service, then reload and restart the remote, eg:

```
[Service]
Type=simple
WorkingDirectory=/home/station42/FieldStation42
Environment="FS42_INPUT_DEVICE=hdmi"
ExecStart=/home/station42/FieldStation42/env/bin/python3 fs42/pi/remote_controller.py
Restart=on-failure
RestartSec=10
StandardOutput=journal
StandardError=journal
```

### Input Device Selection

By default, the remote controller automatically finds your Flirc device. If you have multiple input devices or want to use a specific keyboard, you can specify which one to use. Alternatively, you can pass the string `hdmi` to use the HDMI-cec remote interface through your TV.

**Command-line options:**
```bash
# List all available input devices
sudo python3 remote_controller.py --list-devices

# Use a specific device path
sudo python3 remote_controller.py -d /dev/input/event3

# Use device by index (from --list-devices output)
sudo python3 remote_controller.py -d 0

# Use device by name pattern (finds first match)
sudo python3 remote_controller.py -d flirc
sudo python3 remote_controller.py -d keyboard
python3 remote_controller.py -d hdmi
```

**Environment variable:**
```bash
# Set device persistently via environment variable
FS42_INPUT_DEVICE=keyboard sudo python3 remote_controller.py

# Combine with other settings
FS42_HOST=192.168.1.100 FS42_INPUT_DEVICE=1 sudo python3 remote_controller.py
```

**How device selection works:**
1. **Device path** (`/dev/input/event3`) - Uses exact device path
2. **Device index** (`0`, `1`, `2`) - Uses device at that position in the list
3. **Name pattern** (`flirc`, `keyboard`) - Finds first device containing that text
4. **Auto-detect** (default) - Automatically finds Flirc, or uses first available device

## 📺 Remote Functions

| Function | Classic Key | Standard Key | Description |
|----------|-------------|--------------|-------------|
| **Numbers 0-9** | `0-9` | `0-9` | Channel selection (always works) |
| **Show Guide** (`show_guide`) | `Home` | `Home` | Display program guide |
| **Volume Up** (`volume_up`) | `Right Arrow` | `Volume Up` | Increase volume by 2% |
| **Volume Down** (`volume_down`) | `Left Arrow` | `Volume Down` | Decrease volume by 2% |
| **Mute** (`mute`) | `m` | `Mute` | Mute/unmute |
| **Channel Up** (`channel_up`) | `Up Arrow` | `Page Up` | Next channel |
| **Channel Down** (`channel_down`) | `Down Arrow` | `Page Down` | Previous channel |
| **Last Channel** (`last_channel`) | `Backspace` | `F1` | Go back to the previous channel |
| **Power/Stop** (`power_stop`) | `End` | `End` | Stop the player |
| **Navigation Up** (`navigation_up`) | `Page Up` | `Up Arrow` | Move up in the interactive guide / next item in PPV |
| **Navigation Down** (`navigation_down`) | `Page Down` | `Down Arrow` | Move down in the interactive guide / previous item in PPV |
| **Navigation Left** (`navigation_left`) | `[` | `Left Arrow` | Move left in the interactive guide (stops at the current time) |
| **Navigation Right** (`navigation_right`) | `]` | `Right Arrow` | Move right in the interactive guide (up to 24 hours ahead) |
| **Confirm** (`confirm`) | `Enter` | `Enter` | Tune to the highlighted channel in the guide / play in PPV |
| **Subtitles / Audio** (`toggle_subtitles`, `cycle_subtitles`, `cycle_audio`) | `v` / `j` / `a` | `v` / `j` / `a` | Toggle subtitles, cycle subtitle tracks, cycle audio tracks |
| **Exit** (`exit`) | `Esc` | (off) | Exit remote controller |

The navigation keys only do something on web channels that listen for them: the interactive guide and PPV. They're sent to the server as `POST /player/web/key/{PageUp|PageDown|NavLeft|NavRight|Enter}`.

### Executable Channels
On an executable channel, the app gets your remote's key presses directly, and FS42 ignores the navigation keys. Channel, volume, guide, last channel and power still work as usual. With the standard scheme, the app can use the arrows, OK and Back.

If you run the controller with `-d all`, it takes exclusive control of every input device, so apps don't get any keys. Use the default Flirc device (or `-d flirc`) if you use executable channels.

### Channel Selection
- Press **1** → Wait 1 second → Switch to channel 1
- Press **1**, **2** → Wait 1 second → Switch to channel 12  
- Press **1**, **2**, **3** → Immediately switch to channel 123

## 🔧 Installation & Requirements

### Prerequisites
- **Raspberry Pi** (or any Linux system)
- **Python 3** with pip
- **FieldStation42** server running
- **Flirc USB** (recommended) or keyboard access

### Install Dependencies

For Flirc:
```bash
pip install evdev requests
```

For HDMI:
```bash
sudo apt install cec-utils
pip install requests
```

### Run the Controller
```bash
# Standard usage (may need sudo for input device access)
sudo python3 remote_controller.py

# Custom server location
FS42_HOST=192.168.1.50 sudo python3 remote_controller.py
```

## 🐛 Troubleshooting

### "Permission denied" Error
```bash
# Run with sudo to access input devices
sudo python3 remote_controller.py
```

### "No keyboard/remote devices found"
- Check that Flirc USB is plugged in
- Verify with: `ls /dev/input/event*`
- Try running with sudo
- Use `--list-devices` to see all available input devices

### Remote Not Responding
1. **Check Flirc programming**: Use Flirc GUI to verify key mappings
2. **Test device**: Run `evtest` to see if keys are detected
3. **Check server**: Verify FieldStation42 is running on correct host/port

### Custom Keys Not Working
- Check available keys: Look at the `get_key_name_from_code()` function
- Test key names: Use `evtest` to see the actual key names your device sends

## 🎯 Pro Tips

1. **Flirc Setup**: Use the Flirc GUI's "Full Keyboard" controller template for best results
2. **SSH Usage**: Perfect for headless Raspberry Pi setups via SSH
3. **Multiple Remotes**: Each family member can program their own remote buttons
4. **Key Testing**: Use `sudo evtest` to see what keys your device actually sends
5. **Background Running**: Use `screen` or `tmux` to run the controller in the background

---

**Happy channel surfing! 📺✨**