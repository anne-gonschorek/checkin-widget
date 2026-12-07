#!/bin/sh
# Builds Checkin.app and installs it to ~/Applications. Run: sh build.sh && open ~/Applications/Checkin.app
set -e
cd "$(dirname "$0")"
# A script error leaves a page blank, so the pages must parse before anything is installed (30 Oct: a stray comment broke the briefing).
if command -v node >/dev/null; then node -e 'for (const f of ["widget.html", "briefing-template.html", "projects-template.html"]) { const h = require("fs").readFileSync(f, "utf8"); for (const m of h.matchAll(/<script>([\s\S]*?)<\/script>/g)) new Function(m[1]) }' || { echo "page script error: not installed"; exit 1; }; fi
rm -rf Checkin.app && mkdir -p Checkin.app/Contents/MacOS Checkin.app/Contents/Resources
swiftc -O -target arm64-apple-macos13 widget.swift -o Checkin.app/Contents/MacOS/Checkin
cp widget.html cal.py make_briefing.py save_briefing.py briefing-template.html make_projects.py projects-template.html quotes.json Clawd.js photos/*.jpg Checkin.app/Contents/Resources/
cat > Checkin.app/Contents/Info.plist <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>Checkin</string>
<key>CFBundleIdentifier</key><string>local.checkin.widget</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleVersion</key><string>1</string>
<key>CFBundleName</key><string>Checkin</string>
<key>LSUIElement</key><true/>
</dict></plist>
EOF
codesign --force -s - Checkin.app
mkdir -p ~/Applications && rm -rf ~/Applications/Checkin.app && cp -R Checkin.app ~/Applications/
# Restart so the new build actually runs (the login agent would also bring it back; the one-copy guard stops doubles).
pkill -x Checkin; sleep 1; open ~/Applications/Checkin.app
sleep 4; pgrep -x Checkin >/dev/null || { sleep 6; open ~/Applications/Checkin.app; } # a fresh copy can be refused at first launch (23 Nov): try once more
