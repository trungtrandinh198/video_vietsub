from pathlib import Path
from typing import Protocol

from ..types import Segment


class ASRBackend(Protocol):
    def transcribe(self, wav: Path) -> list[Segment]: ...
