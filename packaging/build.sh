#!/bin/sh
# Builds the download for the system it runs on into out/assets. Python 3.13 with packaging/requirements.txt and this
# package installed is on the path.
set -eu
rm -rf out/build out/dist out/assets
mkdir -p out/assets
build() {
    name=$1 script=$2
    shift 2
    pyinstaller --noconfirm --clean --onefile --console --copy-metadata haze-wifi --name "$name" \
        --workpath out/build --specpath out/build --distpath out/dist "$@" "$script"
}
# Proves that the finished program reaches the password store. Only on GitHub's machines: elsewhere it would delete the
# saved network.
check() {
    "$1" --version
    if [ "${GITHUB_ACTIONS:-}" = true ]; then "$1" forget; fi
}
case "$(uname -s)" in
    Darwin)
        # For Apple silicon and Intel in one file. The Python on the path has to hold both.
        build haze-wifi packaging/show.py --target-architecture universal2
        python packaging/notices.py > out/dist/THIRD-PARTY-NOTICES.txt
        check ./out/dist/haze-wifi
        # An archive keeps the file executable. The folder keeps the license files out of the user's own folder.
        mkdir -p out/build/haze-wifi-app/haze-wifi
        cp out/dist/haze-wifi out/dist/THIRD-PARTY-NOTICES.txt LICENSE out/build/haze-wifi-app/haze-wifi/
        tar -czf out/assets/HazeWifi-mac.tar.gz -C out/build/haze-wifi-app haze-wifi
        ;;
    *)
        build HazeWifi packaging/show.py
        build HazeWifiSetup packaging/setup.py
        build HazeWifiTV packaging/tv.py
        PYTHONUTF8=1 python packaging/notices.py > out/assets/THIRD-PARTY-NOTICES-Windows.txt
        check ./out/dist/HazeWifi.exe
        cp out/dist/HazeWifi.exe out/dist/HazeWifiSetup.exe out/dist/HazeWifiTV.exe out/assets/
        ;;
esac
