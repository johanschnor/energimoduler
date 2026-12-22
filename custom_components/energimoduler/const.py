"""Konstanter for Energimoduler."""

from datetime import timedelta

DOMAIN = "energimoduler"
VERSION = "0.1.1"

CONF_OMRAADE = "omraade"
CONF_MOMS = "moms"
CONF_TILLAEG = "tillaeg"

OMRAADER = ["DK1", "DK2"]
STANDARD_MOMS = True
STANDARD_TILLAEG = 0.0

OPDATER_HVERT = timedelta(minutes=5)
SIGNAL_DATA = f"{DOMAIN}_data"

# Hvor tit hvert datasæt hentes. Energinet svarer 429 på for mange kald.
ALDER = {
    "priser": timedelta(minutes=30),
    "co2": timedelta(minutes=5),
    "prognose": timedelta(minutes=30),
    "mix": timedelta(minutes=10),
    "snit": timedelta(hours=24),
}

KILDE = {
    "navn": "Energinet, Energi Data Service",
    "url": "https://www.energidataservice.dk",
    "licens": "CC BY 4.0",
}
