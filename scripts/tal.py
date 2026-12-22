"""Skriver dagens tal for begge områder til en fil: python scripts/tal.py tal.json

Bruges af .github/workflows/tal.yml til eksemplerne på hjemmesiden, fordi en
browser ikke må hente direkte fra Energinet. Koden er den samme som i
integrationen, men kræver ikke Home Assistant.
"""

from __future__ import annotations

import asyncio
import json
import sys
import types
from datetime import UTC, datetime
from pathlib import Path

from aiohttp import ClientSession

# Pakkens __init__ henter Home Assistant; her skal kun de rene filer bruges.
MAPPE = Path(__file__).resolve().parents[1] / "custom_components" / "energimoduler"
pakke = types.ModuleType("energimoduler")
pakke.__path__ = [str(MAPPE)]
sys.modules["energimoduler"] = pakke

from energimoduler.beregn import byg_data  # noqa: E402
from energimoduler.const import ALDER, KILDE, OMRAADER  # noqa: E402
from energimoduler.energinet import Energinet, EnerginetFejl, EnerginetPause  # noqa: E402

FORSOEG = 4


async def hent(energinet: Energinet, navn: str, nu: datetime):
    """Ét datasæt. Beder Energinet om en pause, holdes den."""
    for nr in range(1, FORSOEG + 1):
        try:
            return await energinet.hent(navn, nu)
        except EnerginetPause as pause:
            if nr == FORSOEG:
                raise
            await asyncio.sleep(pause.sekunder + 5)
    raise AssertionError


async def main(fil: str) -> None:
    """Skriver kun filen, hvis alt er hentet, så siden aldrig får halve tal."""
    nu = datetime.now(UTC)
    ud = {}
    try:
        async with ClientSession(trust_env=True) as session:
            for omraade in OMRAADER:
                energinet = Energinet(session, omraade)
                raa = {navn: await hent(energinet, navn, nu) for navn in ALDER}
                ud[omraade] = byg_data(
                    omraade=omraade, raa=raa, nu=nu, moms=True, tillaeg=0.0, hentet=nu, kilde=KILDE
                )
    except EnerginetFejl as fejl:
        print(f"::warning::Tallene er ikke opdateret: {fejl}")
        return
    Path(fil).write_text(json.dumps(ud, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


asyncio.run(main(sys.argv[1]))
