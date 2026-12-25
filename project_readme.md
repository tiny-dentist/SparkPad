# SparkPad project notes

> [!WARNING]
> **Install, test and use SparkPad at your own risk.** This experimental software runs with administrator privileges, changes device access and can activate controller motors and adaptive triggers. Back up important data and settings before making changes. Stop using the controller if you feel discomfort or unexpected resistance.
>
> SparkPad is provided as is, without warranty of any kind. To the fullest extent permitted by applicable law, the authors, maintainers and contributors are not liable for any injury, harm, damage or loss arising from installing, testing, using or removing SparkPad. This includes damage to hardware or software, data loss and system downtime.

Start with the [setup guide](README.md) for installation and daily use. This document records the tested configuration, measurements and earlier compatibility experiments.

Experimental local Bluetooth to USB bridge for **one standard Sony DualSense (054c:0ce6)** on Ubuntu ARM64. Uses Python 3.12 standard library and the Linux vhci_hcd module. No network listener, custom kernel module or BlueZ change. Automatic startup uses an optional systemd service. Run only from a trusted copy of this directory because the foreground bridge runs with root privileges.

## 007 First Light on the DGX Spark

On December 25, 2026 the player confirmed working controls, adaptive trigger resistance and detailed haptics in 007 over Bluetooth. Steam and Proton opened the virtual USB DualSense. The physical Bluetooth device stayed restricted and HDMI remained the desktop output.

With automatic startup installed, connect the controller over Bluetooth and let the virtual USB controller appear before launching the game. Otherwise follow the manual startup instructions below. Keep **Steam Input disabled for 007** and **SparkPad-Experimental-20261209** selected. The installed profile disables automatic Sony XInput fallback for this game. Keep the DualSense playback endpoint available in four-channel mode. The standalone effect tests are optional.

If controls stop responding, check `python3 sparkpad.py status` and `python3 native/profile.py status`. The successful session followed removal of four stale DualSense XInput entries from this game's Wine prefix. They stayed absent after exit. No routine registry cleanup is needed. See [the discovery test](#first-light-discovery-through-windows-management-instrumentation) before considering changes. Older test results below describe earlier configurations.

## Automatic startup on Bluetooth connection

From this folder, run `./autostart.sh install` once in a regular terminal. The installer prompts for sudo, verifies the unit and rule, and installs a root-owned copy under `/usr/local/lib/sparkpad`. Power off the controller, wait five seconds, then reconnect over Bluetooth. An existing foreground bridge will exit on disconnection. Steam can stay open. No terminal or password is needed on future connections. This does not launch Steam or pair the pad.

The rule applies system-wide to **one standard Bluetooth DualSense** (0005:054C:0CE6), regardless of its address. It requests root-only access for physical input and hidraw nodes before desktop access is granted. It does not match the USB bridge or other models. The service is bound to the hidraw device and stops on disconnect. Do not run a second bridge manually. Disconnect other wired or Bluetooth DualSense controllers. Keep the existing Steam Snap access rule installed.

- Check status with `./autostart.sh status`. With a connected pad, expect an active service, restricted Bluetooth and accessible USB. With no pad connected, no service needs to run.
- Read logs with `journalctl -b -u 'sparkpad@*.service' -n 30 --no-pager`. If startup fails, Bluetooth access remains restricted until the rule is removed and the controller reconnected.
- After changing bridge code, rerun `./autostart.sh install` and reconnect. The service uses the installed copy.
- To return to manual operation, run `./autostart.sh remove` and reconnect. This leaves the USB Steam access rule and 007 configuration in place.

On the tested reconnect, the systemd service started while Steam stayed open. Steam opened one virtual USB controller. The Bluetooth hidraw node was restricted, although a legacy joystick node remained readable through an ACL. Device hiding is intended to avoid duplicate Steam input and does not guarantee isolation from every local process.

## Input timing

The bridge answers a pending USB input request when a fresh Bluetooth report arrives. When several reports arrive together, it keeps the newest analog position per button state and buffers up to eight button transitions. The previous version waited four milliseconds before answering each request. The USB descriptors, trigger reports, audio conversion and 007 profile remain unchanged.

With the Bluetooth controller connected, run `python3 latency.py --seconds 15` as the desktop user. The script compares the virtual pad's sensor timestamps with aggregate packet counters for hci0. It does not store controller movements or capture Bluetooth packet contents. Adapter traffic includes other devices. USB intervals exclude game rendering, display latency and stick deadzones.

In two 15-second samples on the Spark outside 007, the fresh report rate increased from 137 to 258 per second and the median interval fell from 5.01 ms to 2.15 ms. Gaps over 20 ms persisted and overlapped Bluetooth reception pauses. The service log reports maximum Bluetooth input gaps and counts above 20 ms for each ten-second window. The input and output totals are cumulative. The first upgrade preserves the old program at `/usr/local/lib/sparkpad/before-latency.py`.

### In-game comparison on December 25, 2026

Two one-minute samples during 007 First Light compared the same low-latency bridge with different audio routes. The player used the sticks or triggers for over 90% of each sample. PipeWire showed active game audio links to the Bluetooth headset in the first run and HDMI in the second. Routing alone cannot establish what the player heard. SparkPad continued to receive trigger commands and rear-channel waveforms.

| Measurement | Bluetooth headset | HDMI |
|---|---:|---:|
| Fresh reports per second | 102.9 | 245.5 |
| Median interval | 3.55 ms | 2.74 ms |
| 95th percentile interval | 28.82 ms | 17.00 ms |
| Intervals above 20 ms | 23.61% | 4.67% |
| Gaps above 20 ms per second | 24.28 | 11.47 |

The Bluetooth sample combined 45 seconds before and 15 seconds after a separate ten-second window containing a 9.33-second controller dropout. SparkPad's Bluetooth input log confirmed the dropout while the game window kept updating. The HDMI sample covered a continuous minute. Longer gaps coincided with pauses in adapter traffic in both samples. The tests suggest comparing audio routes when investigating jitter. They do not establish a single cause, and the player reported no noticeable improvement in aiming.

To repeat the comparison, keep the game scene, controller, graphics and bridge version consistent. Run `python3 latency.py --seconds 60` during active play for each audio route. Check `wpctl status` for the game's actual output. Leave the controller's quad playback device enabled. Compare fresh timestamps and gaps, and record any dropout separately. The diagnostic does not change audio settings.

### Graphics and input are separate checks

The December 25 kernel logs recorded three NVIDIA Xid 31 copy-engine write faults attributed to 007 and separate graphics-engine read faults attributed to GNOME Shell. One game fault preceded the reported crash by 13 seconds while the bridge continued processing input. These observations do not identify a root cause. No graphics workaround was applied. Loading the Reflex and frame generation libraries also did not establish that Reflex was actively pacing frames. No Reflex diagnostic is enabled by SparkPad.

## Manual startup without automatic mode

1. Exit Steam from its menu, close other controller tools and connect the pad by Bluetooth. Leave its cable disconnected. Open a terminal here and run

   ```sh
   cd "$HOME/Documents/ChatGPT/Dualsense compatibility"
   python3 sparkpad.py probe
   sudo /usr/bin/python3 -I sparkpad.py run
   ```

2. Leave that running. After a few seconds, open a second terminal as your usual desktop user. Hold the controller and run

   ```sh
   cd "$HOME/Documents/ChatGPT/Dualsense compatibility"
   python3 sparkpad.py test-usb
   ```

   Expect Bluetooth **restricted**, USB **accessible**, brief R2 resistance, then separate left and right pulses. The test selects Pro Audio on the controller if needed for four channels. WirePlumber can remember that choice. Keep your usual speakers or headphones as the desktop default. You can change the controller profile back in sound settings or with `wpctl set-profile CARD_ID PROFILE_INDEX`.

3. Open Steam normally, look for a single DualSense in Settings → Controller. In the game's Properties → Controller, select **Disable Steam Input** for games supporting native DualSense. Start the game after the controller is ready. Check its own haptics and trigger settings. The bridge prints the first trigger command and first nonzero haptics frame, including test traffic. Exit and restart the bridge before launching Steam again for clean counters.

4. Exit Steam and press Ctrl+C in the bridge terminal to disconnect virtual USB and restore original device permissions. A Bluetooth disconnect ends the session. Reconnect and rerun. If forcibly killed, power-cycle the controller to recreate its device nodes. The signed VHCI module can remain loaded until reboot.

## Diagnostics and limits

- `python3 sparkpad.py status` shows both underlying devices and available ALSA playback details. Linux still lists Bluetooth. The bridge restricts access to its hidraw, event, joystick and mouse nodes for all ordinary applications while running. Existing open handles survive. Session ACL changes or a Steam backend that lists inaccessible devices may still show a duplicate. If so, check status as your desktop user and restart Steam. Do not globally blacklist Sony's VID/PID because the virtual pad shares them.
- With the bridge stopped, `python3 sparkpad.py pulse` sends a short waveform directly over Bluetooth. If it works but test-usb fails, inspect `wpctl status`, `lsusb -d 054c:0ce6` and `sudo journalctl -k -n 100` for USB/IP, HID and sound errors. A successful write alone cannot prove a physical effect.
- If the USB test works but the game lacks effects, check game support, Proton and Snap access. The bridge cannot add missing native game support. USB HID output carries adaptive triggers and ordinary rumble. The bridge averages channels 3 and 4 of 48 kHz quad PCM down to signed 3 kHz stereo and sends Bluetooth report 0x32. Front audio is discarded, microphone returns silence. No headset, speaker, firmware update, Edge or multiple-pad support. Audio timing is experimental.
- `python3 -m unittest -v` exercises synthetic input, feature handling, output, PCM conversion and a local simulated USB/IP host. The Spark has enumerated the virtual USB device and Steam has opened it. Timing and game support still need per-title validation.

## Licensing

SparkPad is released under the [MIT License](LICENSE). Copyright © 2026 Rahul Singh. The USB descriptors retain [Jihong Min’s MIT license and copyright notice](descriptors/LICENSE). The automatic installer copies both licenses alongside their respective files.

## Sources and alternatives

- [vDS](https://github.com/hurryman2212/vds/blob/ec531599dfdd02e14ce68efd8c0d2dcb439894a5/include/vds/ds5_usb.h) supplies the four standard DualSense descriptor arrays in descriptors/ under the included MIT license. Its Linux backend uses a custom kernel module and requires disabling BlueZ input, which also affects Bluetooth mice and keyboards.
- [DualSenseClient](https://github.com/DualSenseClient/DualSenseClient) has Linux USB/IP emulation and a privileged helper. [dualsense-bt2usb](https://github.com/cedr0x00/dualsense-bt2usb) documents HID translation and duplicate-address handling but lacks USB audio and leaves both devices visible.
- [dualsense-neo protocol notes](https://github.com/forgerpl/dualsense-neo/blob/main/SPEC.md), [SAxense](https://github.com/egormanga/SAxense) and [DS5Dongle](https://github.com/awalol/DS5Dongle) document wireless audio and haptics. See also [Proton game compatibility](https://github.com/ValveSoftware/Proton/issues/5900) and [Linux USB/IP](https://docs.kernel.org/usb/usbip_protocol.html).

## Steam rumble troubleshooting

Keep HDMI as the system default. Ordinary rumble uses the controller's Linux force-feedback or HID interface and does not require an audio output selection. With SparkPad running, use `python3 sparkpad.py test-rumble` from the desktop account for a single 800 ms vibration. The bridge prints `USB rumble received` with motor strengths when a nonzero command starts (limited to once per second). If that works but Steam sends no command, check Steam Settings → Controller → Game Rumble and use an explicit rumble test. Simply viewing the button test may not request vibration.

For waveform effects, select the DualSense Analog Surround 4.0 output in the volume controls and raise only its volume if needed, keeping HDMI as default. The bridge clears legacy rumble mode when rear-channel PCM starts. Restart the bridge after updating the script. The ALSA and PipeWire playback paths were exercised on the Spark. Game support and physical effects still require checking per title.

### Checking Steam on ARM64

Run `python3 sparkpad.py status` as your desktop user. Look for **Steam PID … holds USB**. A Bluetooth device listed as restricted is expected. If Steam holds Bluetooth too, exit the Steam client completely and relaunch it while the bridge stays running. On the Spark, Steam runs through FEX and its process name can be `exe`. The startup check also checks the executable name in the command line.

Starting with this update the bridge prints cumulative traffic counts every ten seconds in its terminal. USB output includes LED and other commands. Nonzero rumble counts motor requests, PCM bytes count audio traffic including silence, and haptic frames count nonzero waveforms. In Steam use the **Rumble** button within the input test when available. Merely entering the screen does not invoke that button. Existing bridge processes must be restarted to load code updates.

### Repeat the Steam Snap SDL test

With SparkPad running on the DGX Spark, run `./test-steam.sh` as the desktop user. It uses the Steam Snap's bundled x86-64 SDL3 under FEX to request one 700 ms vibration through the virtual USB gamepad. It does not press Steam's Rumble button. On this installation that button invokes Steam's controller identification function. A successful SDL test checks the lower-level path independently. The stock Steam Snap on this Spark denied direct USB hidraw access before installation of the optional rule. Games that need direct HID access for triggers may be affected.

For a two-pulse comparison run `./test-steam.sh --both`. The short pulse (0.7 seconds) uses Steam SDL3, followed by a pause and a longer pulse (1.5 seconds) using Linux FF_RUMBLE directly. Both run inside the Steam Snap on the same virtual USB controller. A successful request confirms software acceptance. Compare the physical pulses with the bridge's nonzero rumble messages.

### Earlier 007 controller trials

The **Proton Experimental** trial with **Disable Steam Input** left the game unresponsive to controller input. See the [isolated controller test](#experimental-with-selected-sony-controller-components) for the next candidate. GE-Proton 11-12 produced visible graphics glitches on the loading screen of this title. See [per-game settings and rollback](#per-game-settings-and-rollback). Leave the bridge running before opening Steam. Keep HDMI as the default output.

The fallback for app 3768760 is Steam Input enabled with the PS5 gamepad layout and Steam's default Proton. This provided controls and PlayStation prompts, with no confirmed native effects. Use the rollback below to return to that configuration.

### Optional direct HID access for the ARM64 Steam Snap

With SparkPad running, use `./steam-hid.sh install` in a regular desktop terminal. Only rule installation and reloading require administrator access. The script creates `/etc/udev/rules.d/69-sparkpad-steam.rules` and uses the existing Steam Snap device helper. The rule matches hidraw nodes for standard USB DualSense devices (054c:0ce6) on the Linux USB/IP virtual host, including other USB/IP bridges with that identity. It excludes Bluetooth, physical USB controllers and unrelated devices. It persists across reboots. It does not change Steam Input settings.

Restart Steam while keeping the bridge running. Run `./steam-hid.sh check` as your desktop user. A PASS means an x86-64 process inside the Steam Snap opened the virtual USB HID node read/write, confirmed the bus and IDs, and read a live input report. This is separate from game support. If an update changes the Snap, recheck access.

To undo, exit Steam, stop SparkPad, run `./steam-hid.sh remove`, then restart SparkPad and Steam. This removes only the custom rule. The existing Steam Input layout remains available.

### Earlier Proton Experimental results

Both Steam and the game's Wine device process opened the USB HID device after installing the rule. The early Proton Experimental trial did not respond with the override set to 1. This was previously mislabeled as disabled. It is Steam's default setting, so that trial did not establish how forced-off input behaves. The manual Disable Steam Input selection saved 0. The [Steam ROM Manager controller code](https://github.com/SteamGridDB/steam-rom-manager/blob/master/src/lib/controller-manager.ts) also treats 1 as the default. The corrected scripts distinguish 0 (disabled), 1 (default) and 2 (enabled).

## Standalone native feature check, without starting the game

Leave the game closed. With SparkPad running and the HID access rule installed, run from this project directory as the desktop user.

```bash
python3 native/check.py effects --full-level
```

Wait for the Cross prompt. Tap ✕, squeeze R2 and move the left stick for six seconds, then feel for a left pulse followed by a right pulse. The trigger resets before audio starts. The optional `--full-level` temporarily raises just the quad DualSense sink to 100% and restores its previous volume on exit. HDMI remains the default. If interrupted, check controller volume and reconnect the pad if a trigger remains active.

- `python3 native/check.py inspect` checks live input, USB bus, controller type and the 48 kHz quad endpoint with the matching Windows device container ID.
- `python3 native/check.py automatic --full-level` tests R2 for two seconds without waiting for Cross, queries the controller's feedback status and sends left/right grip waveforms through WASAPI. Success verifies software responses. Physical confirmation remains separate.
- `native/build.sh` rebuilds the Windows test program using MinGW. If the compiler is missing, it downloads Ubuntu packages to a temporary directory and extracts them without root. The check builds on demand.

The test uses an isolated temporary copy of the existing 3768760 Proton prefix, Steam Linux Runtime 4, Proton Experimental, FEX, and the installed game's libScePad.dll. No game executable is launched. The test does not alter game files, change Steam Input or supply a replacement controller DLL. It tests the Sony controller API and Windows audio separately from the game's own input logic and audio engine. It requires the Steam Snap installation paths on this Spark. The runtime can print unrelated Vulkan layer warnings on this machine.

During the standalone test the Sony API read Cross, left-stick movement and R2 travel to 255. The user confirmed R2 resistance and both waveform pulses. The copied-prefix runtime test also opened a USB DualSense, reported no firmware update required, confirmed trigger status and delivered four channels to the controller. This standalone test preceded the successful in-game session. This test left the Steam settings untouched.

Public API references include [duaLib](https://github.com/WujekFoliarz/duaLib) and the [Windows controller example](https://github.com/MasonLeeBack/libscepad_windows_sdk/blob/master/example.cpp). See also the [Vibepollo notes on matching audio endpoints](https://github.com/Nonary/Vibepollo/blob/master/docs/linux/playstation-controllers.md).

## GE-Proton comparison on DGX Spark

The first comparison used four profiles. Run these with the game closed and SparkPad running. The game executable is never invoked. Each test uses a new temporary copy of the prefix, which takes about 400 MB. For each run the launcher refreshes Proton's libraries in the copy and compares winebus.sys, mmdevapi.dll and xinput1_4.dll against the chosen build. The stock test also compares d3d12.dll, d3d12core.dll and dxgi.dll against Proton Experimental. This checks which files were installed. The probe does not render the game. It leaves Steam's actual tool selection, launch options, and controller override unchanged.

| Profile | Proton tool | Sony configuration | XInput before, during, after native input |
| --- | --- | --- | --- |
| stock | Proton Experimental | defaults | 0, 0, 0 |
| ge | GE-Proton11-12-x86_64 | defaults | 1, 0, 1 |
| ge-audio | GE-Proton11-12-x86_64 | visible Sony audio endpoint and Windows names | 1, 0, 1 |
| ge-native | GE-Proton11-12-x86_64 | same audio settings, automatic XInput off | 0, 0, 0 |

These counts are for the one controller present during the test. All four profiles matched the Sony device to a four-channel 48 kHz endpoint. The default GE profile displayed the same endpoint name as ge-audio. The two settings were included in ge-audio to cover games querying the endpoint early. Their necessity on 11-12 is unproven.

```bash
python3 native/check.py inspect --profile ge
python3 native/check.py combined --profile ge-audio --full-level
python3 native/check.py hands-on --profile ge-audio --full-level
```

Combined mode runs a short rumble and switches to waveform mode with R2 resistance active. The probe polls Sony input and trigger state during WASAPI output. Hands-on mode waits for Cross for up to two minutes, then plays a short rumble and two left/right pairs. Move the left stick significantly and squeeze R2 gently throughout the six seconds. Exit code 9 indicates that a physical action was missing during playback. Controller volume is restored afterward. The test is an independent Windows client, so it cannot prove what the game's engine or Steam overlay will do.

Sources: [GE-Proton 11-12 controller ownership](https://github.com/GloriousEggroll/proton-ge-custom/blob/GE-Proton11-12/docs/CONTROLLERS.md) and [Vibepollo's investigation of First Light on GE-Proton 11-5](https://github.com/Nonary/Vibepollo/blob/master/docs/linux/playstation-controllers.md).

### Per-game settings and rollback

The user confirmed R2 resistance and both left/right pulse pairs in the standalone GE-Proton11-12-x86_64 hands-on test. The probe read full R2 travel and 1,230 stick-motion samples with the waveform stream active. WASAPI succeeded despite an ALSA surround40 warning. PipeWire showed both rear channels connected. This test used full controller volume, then restored it to 40%. This did not verify the full GE build in-game.

The user observed graphics glitches during loading with GE-Proton11-12. For that trial Steam returned to the inherited Proton Experimental selection without GE launch flags. The later working configuration uses the custom tool described below.

- Use `python3 native/profile.py status` to read the saved tool override, controller mode and GE flags. The original stock trial reports `inherited Proton selection | controller: native | Sony flags in launch options: False`. Confirm the inherited tool in Steam's `logs/compat_log.txt` under the mapping for AppID 0.
- With Steam fully closed, `python3 first-light.py steam-input` enables the working fallback for controls. Use `python3 first-light.py native` to disable translation again. These commands preserve launch options and the compatibility tool. Reopen Steam after changing the setting.
- If the earlier GE profile is still applied, exit Steam and run `python3 native/profile.py stock` to remove the tool override and both GE flags while disabling Steam Input. Use `python3 native/profile.py restore` instead to remove that profile and enable Steam Input. Both commands expect the existing GE profile. They do not delete the Wine prefix or change saved games.

The legacy GE profile commands `preview` and `apply` are retained for reproducing the earlier comparison from the fallback configuration. Avoid applying that profile on this Spark due to the graphics issue. The per-game tool mapping uses the priority 250 format from [ProtonUp-Qt](https://github.com/DavidoTek/ProtonUp-Qt/blob/main/pupgui2/steamutil.py).

The helper expects one Steam Snap account and the existing game settings on this Spark. It refuses conflicting changes. Each file is replaced atomically, with a rollback attempt if the second write fails. Avoid starting Steam while the helper is writing.

### Experimental with selected Sony controller components

Steam's controller log showed forced-off input and an empty mapping during the live 007 failure. Wine held the USB HID node and 007 loaded libScePad.dll. There was no controller audio stream. These observations do not identify why the game ignored input.

Creating the mixed profile requires the local builds `experimental-11.0-20261209-x86_64` and `GE-Proton11-12` in the Steam Snap paths defined in `native/mixed.py`. The installer rejects newer versions. The helper expects one Steam account, existing launch options for 007, Steam Input disabled for the game and no existing per-game tool override. If the custom tool is already installed and selected, use `python3 native/profile.py status` instead of rebuilding it.

The mixed profile uses Proton Experimental 11.0-20261209 and copies only the x64 Wine controller, XInput and audio components listed in `native/mixed.py` from the locally installed GE-Proton11-12. It leaves Steam's original installations and game files alone. It is an experimental combination of two builds. It does not contain every GE patch and needs retesting when either build changes.

* `python3 native/check.py inspect --profile mixed` uses a disposable copy (about 2 GB including the prefix). The inspected system32 D3D12, D3D12Core and DXGI files matched Experimental byte for byte. The standalone test exposed one XInput slot, released it while the Sony API read the controller, and restored it on close. The controller's four-channel audio endpoint matched. See [GE's controller documentation](https://github.com/GloriousEggroll/proton-ge-custom/blob/GE-Proton11-12/docs/CONTROLLERS.md) for the fallback behavior. These checks do not validate the game's input, graphics or physical effects.
* `python3 native/check.py combined --profile installed` uses the installed SparkPad-Experimental-20261209 tool and a temporary prefix to test rumble, grip waveforms and R2 resistance. The Sony flags are in the custom tool’s user_settings.py, so the game launch options can stay unchanged. Leave the game closed during the test.
* `python3 native/profile.py preview-mixed` verifies the current stock native trial and simulates rollback without writing to Steam.
* With 007 and Steam fully closed and SparkPad running, `python3 native/profile.py mixed` creates the local SparkPad-Experimental-20261209 tool and assigns it to 007 alone. Restart Steam to load it. This preserves MangoHud and the disabled Steam Input override. Use `python3 native/profile.py status` to check the saved selection.
* With Steam closed, `python3 native/profile.py unmix` removes just that selection. The tool remains installed for reuse. To also restore previously working translated controls, use `python3 first-light.py steam-input` and then restart Steam. This fallback may limit native effects.

### Checking DirectInput alongside Sony input

The first custom build retained Experimental's DirectInput libraries. The user reported normal graphics and no input in 007. In a standalone reproduction, 45 DirectInput reads made the automatic XInput slot disappear before Sony input opened. The revised custom build includes the matching 64-bit dinput.dll and dinput8.dll. See the [GE-Proton controller ownership notes](https://github.com/GloriousEggroll/proton-ge-custom/blob/GE-Proton11-12/docs/CONTROLLERS.md#automatic-sony-xinput-fallback).

With 007 closed, run `python3 native/check.py coexist --profile installed` for the read test or `python3 native/check.py coexist-effects --profile installed` for the same check with rumble, adaptive R2 and waveform playback. The expected slot masks before DirectInput, during DirectInput, during Sony input, after closing Sony input and after releasing DirectInput are 1, 1, 0, 1, 1. Exit 10 indicates DirectInput initialization or polling failed. Exit 11 indicates an unexpected slot sequence. The revised installed build passed the combined standalone test. The later successful game session also used the native identity setting and registry cleanup described below.

To capture a single 007 session, the custom tool checks for a marker named `next` under `~/snap/steam/common/sparkpad-test/first-light-trace/`. It consumes the marker on launch. The local Proton log `steam-3768760.log` in that private directory includes command line and paths, loaded modules, XInput calls, and audio endpoint activity. Review it before sharing. Removing the marker cancels a pending trace. Recreating the marker schedules another trace and the next logged launch replaces the previous log. Standalone tests do not consume the marker.

### Steam controller slot diagnostic

The Dec 12 game trace showed a DualSense at XInput slot 0, while 007 sent 15,327 reads and 15,327 vibration calls to 4294967295 (unsigned −1). The first mixed tool exposed the pad to XInput but returned no controllers in the standalone Steam Input check. The updated SparkPad tool uses GE 11-12's matched 64-bit lsteamclient.dll and lsteamclient.so to provide Sony controller metadata. It kept the existing graphics files. The direct Steam interface now reports one controller, with a verified handle-to-slot round trip and live ✕ and left-stick input at slot 0. This tests one API path outside 007. A working XInput fallback alone cannot prove native trigger or grip effects.

Read about [Steam's gamepad index](https://partner.steamgames.com/doc/api/ISteamInput#GetGamepadIndexForController), [valid XInput slots](https://learn.microsoft.com/en-us/windows/win32/api/xinput/nf-xinput-xinputgetstate) and [GE's Steam identity support](https://github.com/GloriousEggroll/proton-ge-custom/blob/GE-Proton11-12/docs/CONTROLLERS.md#priority-and-steam-identity).

Run these commands from the project as the desktop user with 007 closed. Keep Steam and SparkPad running for the input checks.

- `python3 native/check.py identity --profile installed` asks the running Steam client for Input006 via a temporary pipe, checks both mapping directions and reads XInput 9.1.0 at the supplied index. It loads the locally installed Steam API DLL in a disposable prefix with AppID 0. It does not start 007.
- `python3 native/check.py identity-buttons --profile installed` also waits up to 90 seconds for ✕ and a wide left-stick movement. For the installed profile, graphics checks compare the prefix with the installed snapshot. The global Proton Experimental installation can update separately.
- `python3 native/slots.py` summarizes only the game process in the last trace. Check the displayed date. A call count includes failed requests. To retain the existing log and enable another one for the next launch, run `python3 native/slots.py --arm` while the game is closed.
- `python3 native/client.py status` checks the two Steam interface files. To undo just this change, close 007, wait for Wine to finish, then run `python3 native/client.py restore`. Use `python3 native/client.py apply` to reapply it. These commands check the two specific builds, preserve a rollback copy inside the custom tool, and leave the original Proton and GE installations untouched.

### December 25 in-game result and diagnostic limits

The Steam interface update corrected the slot requested by 007. All 14,953 XInput reads and 14,951 vibration requests in the December 25 trace used slot 0. The player still reported no response while the game was in focus. The trace recorded requests only. A valid slot number does not establish a successful read, a changing button state or a physical effect. At that stage only the Steam Input fallback had confirmed in-game input. The later registry cleanup and native test are documented above.

For the standalone test, `python3 native/check.py coexist --profile installed --slot-results 2>&1 | python3 native/returns.py` summarizes completed XInput reads by slot. Use `identity` in place of `coexist` for the Steam identity test. This enables Wine relay tracing only inside a disposable copy of the prefix. The diagnostic can print substantial Wine driver output, so pipe it directly to the summarizer. The probe intentionally opens the Sony API during coexistence testing. During that interval the automatic fallback can report disconnected even though the Sony path works. The December 25 game trace cannot establish whether 007 encountered that condition. No game registry settings are modified by this check.

### One-session 007 return-code diagnostic

The Dec 25 instrumented launch captured one successful XInput 1.3 request on slot 0. All 125 subsequent XInput 9.1.0 reads used 0xffffffff (−1) and returned 160, [ERROR_BAD_ARGUMENTS](https://learn.microsoft.com/en-us/windows/win32/debug/system-error-codes--0-499-). XInput 1.4 logged the same forwarded reads. Count these once. This proves those calls failed. The earlier launch requested slot 0 and had no return-code tracing, so this finding cannot explain every session. The main thread stopped before the menu test could be verified.

`python3 native/diagnose.py arm` is for deliberate use with 007 and Wine closed. It preserves the previous log, adds the two-function RelayInclude filter in this game's Wine user.reg and temporarily scopes the custom tool's one-shot logging to 007FirstLight.exe. The filter does not include button data. It can affect performance and timing. The command does not launch the game. Analyze the latest log with `python3 native/returns.py < "$HOME/snap/steam/common/sparkpad-test/first-light-trace/steam-3768760.log"`. After the game and Wine exit, use `python3 native/diagnose.py clean` to remove the diagnostic changes. This preserves other changes made to the registry during the session.

### Native identity at startup

The custom tool now disables automatic Sony XInput fallback specifically when starting 007. Keep Steam Input disabled for the game and leave SparkPad running. HDMI remains the desktop output.

Compare the two discovery paths with 007 closed. Both commands use temporary prefix copies.

```bash
python3 native/check.py init3 --profile installed
python3 native/check.py init3 --profile installed-native
```

The first uses the tool's standalone defaults. DirectInput reported VID 045e and PID 028e before Sony initialization. The second uses the new game setting and DirectInput reported Sony 054c and 0ce6. Both tests obtained 50 changing samples with scePadInit3, observed a connection after one retry, and matched the controller to quad audio. Neither had a Steam handle during Sony ownership. When no handle exists, the probe itself uses −1 as a sentinel. Passing it to XInput returns 160. This does not establish how 007 selected its index. The subsequent in-game test after registry cleanup confirmed all three features.

### Read-only session monitor

Run `python3 native/observe.py --seconds 60` as the desktop user while SparkPad is connected. This opens a separate read-only USB handle and lists active PipeWire links into the DualSense sink. It sends no controller commands and records no audio. Cross and stick counts are reports, not distinct presses. R2_max ranges from 0 to 255. The two feedback bytes are shown as R2 then L2, including the report ID in the offset calculation [as in DualSense Explorer](https://github.com/nondebug/dualsense/blob/main/dualsense-explorer.html). The observed idle value was 0909. USB activity does not prove the game consumed input. RL and RR links can carry silence. Check SparkPad's haptic frame counter and physical feedback during gameplay.

### First Light discovery through Windows Management Instrumentation

On December 25 the menu missed Cross and stick input while the game had focus. SparkPad's virtual HID reported both, plus an R2 pull to 255. The game process had automatic Sony XInput fallback disabled. Changing the current HID identity alone left four historic WINEXINPUT records behind. The [Windows XInput identification example](https://learn.microsoft.com/en-us/windows/win32/xinput/xinput-and-directinput) compares IG_ device IDs by vendor and product. A disconnected device can therefore affect detection if Wine still lists it.

Run these checks as the desktop user with Steam and SparkPad running. Each makes its own temporary prefix copy.

```bash
python3 native/check.py pnp --profile installed-native
python3 native/check.py pnp-clean --profile installed-native
```

The initial copy returned 4 IG_ matches for Sony 054c:0ce6 and one native USB HID. The filtered copy returned zero matches and retained the native HID. Exit 21 means a matching XInput entry exists. Exit 20 means enumeration failed or the native HID was absent. The normal WMI end-of-enumeration result is 1. These checks do not test game input or actuators.

With the game and Wine closed, `python3 native/legacy.py --apply` backs up the game prefix's system.reg under ~/snap/steam/common/sparkpad-test/registry-backups and removes the tested WINEXINPUT IG_00 and IG_03 DualSense records. It leaves USB, HID, unrelated devices, user.reg and saves alone. After the cleanup, the player confirmed menu navigation, gameplay input, adaptive triggers and detailed haptics. The four stale records remained absent after exit. The backup is a full registry snapshot. Restoring that file later would also revert any subsequent system.reg changes.
