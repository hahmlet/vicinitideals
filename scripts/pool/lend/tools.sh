#!/usr/bin/env bash
# Chrome, FreeCAD, Node and the PC's letter widths for Factory-Sim's jobs, at the versions on Steph's PC (Chrome: today's
# stable). Run ON the machine, as root. Safe to run again: what is there already is left alone.
set -euo pipefail
FREECAD=1.1.4 FREECAD_SHA=f6dc6ba676e5ac96a565ebc8d657232f94c6158e85b4352141bd1a46f6b43434
NODE=v24.12.0 NODE_SHA=6159227e0af7d7c3c6bb2fa900452b04a6cb8841a702a79acc613209d70b04d0
export DEBIAN_FRONTEND=noninteractive
D=$(mktemp -d); trap 'rm -rf "$D"' EXIT; cd "$D"
fetch() { curl -fsSL --retry 3 -o "$2" "$1"; echo "$3  $2" | sha256sum -c --quiet; }

if [ ! -x /opt/node-$NODE/bin/node ]; then  # Debian's 18 has no WebSocket, which the viewer tests use
  fetch https://nodejs.org/dist/$NODE/node-$NODE-linux-x64.tar.gz node.tar.gz $NODE_SHA
  tar xzf node.tar.gz --no-same-owner; mv node-$NODE-linux-x64 /opt/node-$NODE
fi
ln -sfn /opt/node-$NODE/bin/node /usr/local/bin/node

if [ ! -x /opt/freecad-$FREECAD/usr/bin/freecadcmd ]; then
  fetch https://github.com/FreeCAD/FreeCAD/releases/download/$FREECAD/FreeCAD_$FREECAD-Linux-x86_64-py311.AppImage \
    f.AppImage $FREECAD_SHA
  chmod +x f.AppImage; ./f.AppImage --appimage-extract >/dev/null
  chmod -R a+rX squashfs-root; rm -rf /opt/freecad-$FREECAD; mv squashfs-root /opt/freecad-$FREECAD
fi
# its own start script sets the paths its libraries need
printf '#!/bin/sh\nexec /opt/freecad-%s/AppRun freecadcmd "$@"\n' $FREECAD > /usr/local/bin/freecadcmd
chmod 755 /usr/local/bin/freecadcmd

if ! command -v google-chrome >/dev/null; then
  curl -fsSL --retry 3 https://dl.google.com/linux/linux_signing_key.pub -o /usr/share/keyrings/google-chrome.asc
  echo "deb [arch=amd64 signed-by=/usr/share/keyrings/google-chrome.asc] https://dl.google.com/linux/chrome/deb/ stable main" \
    > /etc/apt/sources.list.d/google-chrome.list
  apt-get -qq update; apt-get -qq install -y google-chrome-stable >/dev/null
fi
rm -f /usr/local/bin/chrome  # the name Factory's tests look for first
if [ -e /dev/dri/renderD128 ] && ! grep -qi microsoft /proc/version; then
  # a real graphics chip: without it Chrome draws in software, too slowly for some tests. The runner
  # is in the group only after its next restart
  usermod -aG render factory
  printf '#!/bin/sh\nexec /usr/bin/google-chrome --use-angle=gl-egl --ignore-gpu-blocklist "$@"\n' > /usr/local/bin/chrome
  chmod 755 /usr/local/bin/chrome
else
  ln -s /usr/bin/google-chrome /usr/local/bin/chrome
fi

# The pages ask for the system's own letter, Segoe UI on the PC. Selawik is Microsoft's free one of the
# same widths; without it labels are measured wider here, and the page picks its shorter wording.
F=/usr/local/share/fonts/selawik
if [ ! -s $F/selawk.ttf ]; then
  fetch https://github.com/microsoft/Selawik/releases/download/1.01/Selawik_Release.zip s.zip \
    3f62c51e05e3b5a1e6241cf92a371f0be2ea1183aa87b30718bbd40832a8d423
  mkdir -p $F; /usr/bin/python3 -I -m zipfile -e s.zip fonts; install -m 644 fonts/*.ttf $F/
fi
rule() { echo "<?xml version=\"1.0\"?><!DOCTYPE fontconfig SYSTEM \"fonts.dtd\"><fontconfig>$1</fontconfig>"; }
rule '<match target="pattern"><test name="family"><string>Segoe UI</string></test><edit name="family"
  mode="prepend" binding="strong"><string>Selawik</string></edit></match>' > /etc/fonts/conf.d/10-factory-selawik.conf
# Chrome without a desktop asks for its system letter by no known name: after 49-sansserif.conf that is
# sans-serif, so this must come after it
rule '<alias><family>sans-serif</family><prefer><family>Selawik</family></prefer></alias>' \
  > /etc/fonts/conf.d/50-factory-selawik.conf
fc-cache -f; fc-match :family=system-ui; fc-match ""; fc-match Arial

node --version; google-chrome --version; runuser -u factory -- env HOME=/srv/factory/home freecadcmd --version
