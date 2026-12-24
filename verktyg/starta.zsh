#!/bin/zsh
# Startar spelet i ett Terminal-fönster i bakgrunden. Är det redan igång öppnas bara sidan,
# om inte koden har ändrats sedan dess: då startas det om.
P=__MAPP__
if /usr/bin/curl -sf -m 2 http://localhost:8501/state >/dev/null; then
  pid=$(/usr/sbin/lsof -tiTCP:8501 -sTCP:LISTEN | head -1)
  since=$(LC_ALL=C /bin/ps -o lstart= -p $pid | /usr/bin/xargs)
  iso=$(LC_ALL=C /bin/date -j -f "%a %b %d %T %Y" "$since" "+%Y-%m-%d %T")
  if [[ -n $iso && -z $(/usr/bin/find "$P/dartraknare" -name "*.py" -newermt "$iso") ]]; then
    exec /usr/bin/open http://localhost:8501
  fi
fi
[[ -x "$P/spela.command" ]] || exec /usr/bin/osascript -e 'display alert "Darträknaren hittades inte" message "Mappen verkar ha flyttats. Kör installera.command i den igen."'
exec /usr/bin/open -g -a Terminal "$P/spela.command"
