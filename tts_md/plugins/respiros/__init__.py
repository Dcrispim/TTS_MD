"""Plugin `respiros`: 1 s de silencio depois de reticencias ("..." ou "…").

Na leitura em voz alta as reticencias passam rapido demais; o respiro da o tempo
de hesitacao que o texto pede. Se a fala fecha logo depois ("nada...」"), a pausa
entra depois do fechamento. Usa o marcador generico de pausa da base ({{pausa:N}}).
"""

from __future__ import annotations

import re

from tts_md.pauses import PAUSE_RE, marker
from tts_md.plugins import BlockPlugin

SECONDS = 1.0
# Reticencias (3+ pontos ou o caractere …), mais os fechamentos que vierem colados.
ELLIPSIS_RE = re.compile(r"(?:\.{3,}|…)+[」』\"”’»)]*")


class RespirosPlugin(BlockPlugin):
    slug = "respiros"
    description = "1 s de silêncio depois de reticências (... ou …)"
    order = 90  # marcacao: depois dos plugins que reescrevem o texto

    def handle(self, block: str) -> str:
        pause = marker(SECONDS)

        def add(match: re.Match[str]) -> str:
            before = block[: match.start()]
            after = block[match.end():]
            # Reticencias abrindo o paragrafo ("...e entao") nao pedem silencio antes de nada,
            # e um marcador que ja esteja ali nao e' duplicado.
            if not before.strip() or PAUSE_RE.match(after.lstrip()):
                return match.group(0)
            return match.group(0) + pause

        return ELLIPSIS_RE.sub(add, block)
