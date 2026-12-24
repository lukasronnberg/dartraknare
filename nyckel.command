#!/bin/zsh -l
cd "${0:A:h}" || exit 1
export PATH="$HOME/.local/bin:$PATH"
exec uv run python -m dartraknare.caller --save-key
