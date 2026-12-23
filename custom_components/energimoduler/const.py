"""Konstanter for Energimoduler."""

from datetime import timedelta

DOMAIN = "energimoduler"
VERSION = "0.5.0"

CONF_OMRAADE = "omraade"
CONF_MOMS = "moms"
CONF_TILLAEG = "tillaeg"

# En bil hører til et område (subentry).
BIL = "bil"
CONF_NAVN = "navn"
CONF_ENERGI = "energi"
CONF_LADER = "lader"
CONF_STED = "sted"
CONF_FASTPRIS = "fastpris"
# En elmåler og bilens økonomi er også undertyper.
HUSSTAND = "husstand"
OEKONOMI = "oekonomi"
CONF_BIL = "bil"

OMRAADER = ["DK1", "DK2"]
STANDARD_MOMS = True
STANDARD_TILLAEG = 0.0

OPDATER_HVERT = timedelta(minutes=5)
SIGNAL_DATA = f"{DOMAIN}_data"
SIGNAL_BIL = f"{DOMAIN}_bil"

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
