#!/bin/zsh -l
# Installerar det spelet behöver och lägger appen Darträknare i Program i din hemmapp.
cd "${0:A:h}" || exit 1
export PATH="$HOME/.local/bin:$PATH"
fel() { print "\n$1"; exit 1; }

[[ $(uname) == Darwin ]] || fel "Spelet fungerar bara på Mac."
case $PWD/ in
  /Volumes/*|"$HOME/Downloads/"*) print "Tips: flytta gärna mappen dit den ska ligga kvar, till exempel Dokument, innan du installerar." ;;
esac

if ! command -v uv >/dev/null; then
  print "Spelet behöver programmet uv (https://docs.astral.sh/uv), som hämtar Python åt det."
  read -q "?Hämta och installera uv från astral.sh? (j/n) " svar
  [[ $svar == [jJyY] ]] || fel "Avbrutet. Inget är installerat."
  print
  curl -LsSf https://astral.sh/uv/install.sh | sh || fel "Det gick inte att hämta uv. Är datorn uppkopplad?"
fi
print "\nHämtar Python och bildbiblioteken. Första gången tar det någon minut."
uv sync --no-dev || fel "Installationen misslyckades. Meddelandet ovanför säger varför."

chmod +x *.command
xattr -dr com.apple.quarantine . 2>/dev/null  # annars frågar macOS om varje fil för sig
app="${DART_APPAR:-$HOME/Applications}/Darträknare.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
mall=$(<verktyg/starta.zsh)
print -r -- "${mall/__MAPP__/${(qq)PWD}}" > "$app/Contents/MacOS/starta"
chmod +x "$app/Contents/MacOS/starta"
cp design/logga/logga.icns "$app/Contents/Resources/"
cp verktyg/Info.plist "$app/Contents/"
codesign --force -s - "$app" 2>/dev/null

print "\nKlart! Starta Darträknare från Spotlight, Raycast eller Program i din hemmapp."
