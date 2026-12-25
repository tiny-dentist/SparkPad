#!/bin/bash
# Isolated controller diagnostic. No Steam game or game prefix is started.
set -eu
cd "$(dirname "$0")"
test "$(id -u)" != 0
base="$HOME/snap/steam/common/sparkpad-test"
[[ $1 =~ ^check-[a-zA-Z0-9_-]+$ ]]
variant=$1
shift
test -f "$base/$variant/pfx/system.reg"
install -m755 probe.exe "$base/$variant/probe.exe"
exec snap run --shell steam -c '
set -eu
export FEX_SERVERSOCKETPATH=$SNAP_USER_COMMON/.fex-emu/FEXServer.Socket FEX_APP_CONFIG_LOCATION=$SNAP_USER_COMMON/fex_config/ FEX_ROOTFS=$SNAP_USER_COMMON/x86_rootfs/
export STEAM_COMPAT_CLIENT_INSTALL_PATH="$SNAP_USER_COMMON/.local/share/Steam"
export STEAM_COMPAT_DATA_PATH="$SNAP_USER_COMMON/sparkpad-test/$1"
shift
export PULSE_SERVER=unix:/run/user/$(id -u)/pulse/native
export SteamAppId=0 SteamGameId=0
cd "$STEAM_COMPAT_DATA_PATH"
export STEAM_COMPAT_INSTALL_PATH="$PWD"
export PRESSURE_VESSEL_FILESYSTEMS_RO="/snap/steam/current/usr/share/fex-emu:/snap/steam/current/usr/lib/aarch64-linux-gnu/fex-emu:/var/lib/snapd/hostfs:/var/lib/snapd/lib"
common="$STEAM_COMPAT_CLIENT_INSTALL_PATH/steamapps/common"
profile=$1
shift
proton="$common/Proton - Experimental/proton"
case "$profile" in
    stock) ;;
    installed|installed-native)
        if [ "$profile" = installed-native ]; then export PROTON_SONY_AUTO_XINPUT=0; profile=installed; fi
        proton="$STEAM_COMPAT_CLIENT_INSTALL_PATH/compatibilitytools.d/SparkPad-Experimental-20261209/proton"
        test -x "$proton"
        ;;
    mixed|client)
        proton="$PWD/tool/proton"
        ;;
    ge|ge-audio|ge-native)
        proton="$STEAM_COMPAT_CLIENT_INSTALL_PATH/compatibilitytools.d/GE-Proton11-12-x86_64/proton"
        test -x "$proton"
        export PROTONFIXES_DISABLE=1 PROTONFIXES_DISABLE_UPSCALERS=1
        if [ "$profile" != ge ]; then
            export PROTON_KEEP_SONY_AUDIO_ENDPOINT_VISIBLE=1 PROTON_SONY_WINDOWS_DEVICE_NAMES=1
        fi
        if [ "$profile" = ge-native ]; then export PROTON_SONY_AUTO_XINPUT=0; fi
        ;;
    *) exit 2 ;;
esac
launch() {
"$SNAP/usr/bin/bwrap" --bind / / --dev-bind /dev /dev --proc /proc \
  --bind "$SNAP_USER_COMMON" "$FEX_ROOTFS$SNAP_USER_COMMON" -- \
  "$SNAP/usr/bin/FEX" /bin/sh "$common/SteamLinuxRuntime_4/_v2-entry-point" --verb=runinprefix -- \
  "$proton" "$@"
}
# Refresh even for stock. The original prefix may have been used by GE.
launch getcompatpath "$PWD/probe.exe"
sys="$PWD/pfx/drive_c/windows/system32"
libs="${proton%/proton}/files/lib/wine"
for f in drivers/winebus.sys drivers/hidclass.sys mmdevapi.dll xinput1_4.dll dinput8.dll dinput.dll lsteamclient.dll; do
    cmp "$sys/$f" "$libs/x86_64-windows/${f##*/}" || exit 3
done
echo "Controller and audio libraries match $profile"
if [ "$profile" = stock ] || [ "$profile" = mixed ] || [ "$profile" = installed ] || [ "$profile" = client ]; then
    libs="$common/Proton - Experimental/files/lib/wine"
    if [ "$profile" = installed ] || [ "$profile" = client ]; then
        libs="$STEAM_COMPAT_CLIENT_INSTALL_PATH/compatibilitytools.d/SparkPad-Experimental-20261209/files/lib/wine"
    fi
    for f in vkd3d-proton/x86_64-windows/d3d12.dll vkd3d-proton/x86_64-windows/d3d12core.dll dxvk/x86_64-windows/dxgi.dll; do
        cmp "$sys/${f##*/}" "$libs/$f" || exit 4
    done
    echo "D3D12, D3D12Core and DXGI match selected graphics baseline"
fi
if [ "$1" = init3 ] || [ "$1" = identity ] || [ "$1" = identity-buttons ]; then
    export HOME="$SNAP_USER_COMMON"
    export WINEDEBUG="-all,err+steamclient,warn+steamclient"
    test -r "$HOME/.steam/sdk64/steamclient.so"
fi
if [ "$2" = results ]; then
    grep -Fqx "\"RelayInclude\"=\"xinput9_1_0.XInputGetState;xinput1_4.XInputGetState\"" "$PWD/pfx/user.reg" || exit 5
    export WINEDEBUG="-all,+timestamp,+pid,+tid,probe.exe:+relay,probe.exe:+loaddll"
fi
launch runinprefix "$PWD/probe.exe" "$common/007 First Light/Retail/libScePad.dll" "$1"
' sparkpad "$variant" "$@"
