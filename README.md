# SparkPad

SparkPad connects **one standard Sony DualSense over Bluetooth** and presents it to Linux games as a USB DualSense. It lets games with native DualSense support send adaptive trigger effects, rumble and waveform haptics over the wireless connection.

> [!WARNING]
> **Install, test and use SparkPad at your own risk.** This experimental software runs with administrator privileges, changes device access and can activate controller motors and adaptive triggers. Back up important data and settings before making changes. Stop using the controller if you feel discomfort or unexpected resistance.
>
> SparkPad is provided as is, without warranty of any kind. To the fullest extent permitted by applicable law, the authors, maintainers and contributors are not liable for any injury, harm, damage or loss arising from installing, testing, using or removing SparkPad. This includes damage to hardware or software, data loss and system downtime.

Tested on an NVIDIA DGX Spark running Ubuntu 24.04 ARM64 with the Steam Snap and Proton. A player confirmed controls, trigger resistance and detailed haptics in **007 First Light** using the [game-specific setup](#007-first-light). Support varies by game.

## How it works

1. SparkPad reads and validates Bluetooth HID reports. It answers USB input requests when fresh reports arrive. During a burst it keeps the newest stick position for each button state, with room for eight pending states.
2. Linux's `vhci_hcd` driver presents a virtual USB controller and audio device. The bridge uses a local socket pair for USB/IP. It opens no network port.
3. SparkPad forwards USB output commands to the physical controller over Bluetooth. It converts the rear channels of the controller's four-channel audio stream into left and right grip vibrations.
4. With automatic startup, a udev rule restricts access to the Bluetooth controller and starts a systemd service on connection. Steam can then open the virtual USB device. Disconnecting the pad stops the service.

## Requirements

- One standard DualSense, USB ID `054c:0ce6`, paired through Linux Bluetooth settings. Disconnect its USB cable and any other DualSense controllers.
- Python 3.12 on the tested system. The bridge uses the Python standard library.
- A Linux kernel with `vhci_hcd`, plus `modprobe` and administrator access. Automatic startup uses systemd and udev.
- PipeWire and WirePlumber with `pw-dump`, `pw-cat` and `wpctl` for the audio checks.

Run commands from the repository root as your normal desktop user. The service runs as root, so review the scripts and use a trusted checkout. The installer prompts for sudo. The game and diagnostic commands run as your regular user.

## Setup

### 1. Check the system

Exit Steam for the initial setup. Pair and connect the DualSense over Bluetooth. Before installing automatic startup, run these checks.

```bash
python3 --version
modinfo vhci_hcd
command -v pw-dump pw-cat wpctl
python3 sparkpad.py probe
```

The probe should report valid Bluetooth input and successful feature reads. If SparkPad is already installed, skip the probe and use `./autostart.sh status` instead. A running bridge restricts the Bluetooth device.

### 2. Install automatic startup

```bash
./autostart.sh verify
./autostart.sh install
```

Power off the controller, wait five seconds and reconnect it over Bluetooth. Then run the status check.

```bash
./autostart.sh status
```

Look for an active service such as `sparkpad@hidraw4.service`, **Bluetooth restricted** and **USB accessible**. Device numbers can change. The installer copies the bridge and descriptors to `/usr/local/lib/sparkpad` and installs a systemd unit and udev rule. The rule applies system-wide to this controller model, regardless of Bluetooth address.

For everyday play, turn on the controller and wait for the virtual USB device before launching the game. Steam can already be open. You do not need a terminal or a second copy of SparkPad.

### 3. Grant USB access to the Steam Snap

Only use this step with the ARM64 Steam Snap. With the virtual controller connected, run the installer from a regular terminal.

```bash
./steam-hid.sh install
./steam-hid.sh check
```

A `PASS` confirms that the Snap can open the virtual device for reading and writing and receive a USB report. Start or restart Steam after installation. Other Steam packages have different device permissions.

### 4. Check rumble and native effects

With the game closed, hold the pad and run the checks one at a time.

```bash
python3 sparkpad.py test-rumble
python3 sparkpad.py test-usb
```

Expect a brief rumble. During the second check, gently squeeze R2 when prompted. You should feel resistance for two seconds, followed by separate left and right grip pulses.

Keep your regular audio device as the desktop default. The DualSense needs a separate four-channel playback endpoint for waveform effects. The USB test can select the controller's Pro Audio profile if necessary. WirePlumber may remember that change.

### 5. Configure the game

In Steam, check that one DualSense appears under **Settings → Controller**. For a game with native DualSense support, open **Properties → Controller → Disable Steam Input** for that game. Enable the game's own trigger and haptic options if available. Games that only support Xbox-style input may need Steam Input instead.

## 007 First Light

The tested DGX Spark uses **SparkPad-Experimental-20261209** with Steam Input disabled for 007. If the profile is already installed, check it with `python3 native/profile.py status` and leave the working setup in place.

The optional custom tool combines a pinned Proton Experimental graphics build with selected GE-Proton controller and audio components. It requires the exact local builds listed in [native/mixed.py](native/mixed.py). This repository does not bundle Proton or the game. A current Steam installation may have a newer Experimental build.

See [the tested profile and rollback steps](project_readme.md#experimental-with-selected-sony-controller-components) for installation prerequisites. If the menu ignores input, use the [temporary device discovery checks](project_readme.md#first-light-discovery-through-windows-management-instrumentation) before considering any registry changes. Registry cleanup is not part of normal setup.

## Manual mode

Use this instead of automatic startup. Exit Steam, connect the controller, and keep this command running in a terminal.

```bash
sudo /usr/bin/python3 -I sparkpad.py run
```

Check `python3 sparkpad.py status` from a second terminal as your desktop user, then start Steam. Exit Steam and press Ctrl+C in the bridge terminal to stop. Reconnect the controller if it disconnects or the bridge is forcibly stopped.

## Troubleshooting

| Symptom | What to check |
|---|---|
| No virtual USB device | Run `./autostart.sh status` and `journalctl -b -u 'sparkpad@*.service' -n 30 --no-pager`. Reconnect one Bluetooth pad with its USB cable unplugged. |
| Two controllers in Steam | Run `python3 sparkpad.py status`. Restart Steam with the virtual device attached if it retained an open Bluetooth handle. |
| Buttons work but haptics do not | Check the controller's four-channel output with `wpctl status`, run `test-usb` and verify the game's native support. |
| Movement feels delayed | Run `python3 latency.py --seconds 15` with the pad connected. Compare Bluetooth headphones with HDMI or wired audio. The test measures report timing, not screen response. |
| Changes to the code have no effect | Rerun `./autostart.sh install` and reconnect. The service uses its installed copy. |

## Uninstall

Exit the game and Steam. Remove only the components you installed, then power-cycle the controller to restore normal Bluetooth access.

```bash
./steam-hid.sh remove    # Only if you installed the Steam Snap rule
./autostart.sh remove   # Only if you installed automatic startup
```

These commands leave game settings and Proton profiles alone. If you want to undo the 007 profile, follow the [rollback instructions](project_readme.md#experimental-with-selected-sony-controller-components) with Steam closed.

## Limits and development

DualSense Edge, multiple pads, headset audio, microphone capture and firmware updates are outside the supported setup. The physical device remains paired and visible to Linux. Device restrictions can affect other applications while the rule is installed.

Run `python3 -m unittest -v` for the automated tests. They cover simulated USB/IP traffic, controller reports, input timing and configuration safeguards. Verify physical effects with the controller separately.

See [project notes](project_readme.md) for measurements, platform details and troubleshooting history.

## License

SparkPad is released under the [MIT License](LICENSE). Copyright © 2026 Rahul Singh.

The USB descriptors come from [vDS](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/include/vds/ds5_usb.h) and retain [Jihong Min’s MIT license and copyright notice](descriptors/LICENSE).
