"""Fælles for testene. Ingen test går på nettet."""

from datetime import UTC, datetime, timedelta

import pytest

NU = datetime(2026, 12, 22, 20, 10, tzinfo=UTC)  # 21.10 dansk tid


@pytest.fixture(autouse=True)
def egne_integrationer(enable_custom_integrations):
    """Lad Home Assistant finde custom_components."""


def _raekker(start, antal, minutter, felt, tidsfelt, vaerdi):
    return [
        {tidsfelt: (start + timedelta(minutes=minutter * i)).strftime("%Y-%m-%dT%H:%M:%S"), felt: vaerdi(i)}
        for i in range(antal)
    ]


START = datetime(2026, 12, 21, 23, tzinfo=UTC)  # dansk midnat


@pytest.fixture
def raa():
    """Rækker som Energinet sender dem: pris hvert kvarter i 48 timer, CO2 hvert 5. minut."""
    return {
        # Dyrest nu og faldende i morgen; den billigste time i dag er gået (time 0).
        "priser": _raekker(
            START, 48 * 4, 15, "DayAheadPriceDKK", "TimeUTC",
            lambda i: 100.0 if i < 4 else 300.0 if i // 4 == 30 else 800.0,
        ),
        "co2": _raekker(START, 21 * 12 + 2, 5, "CO2Emission", "Minutes5UTC", lambda i: 150.0),
        "prognose": _raekker(
            START, 48 * 12, 5, "CO2Emission", "Minutes5UTC",
            lambda i: 60.0 if i // 12 == 40 else 120.0,
        ),
        "mix": {
            "TimeUTC": "2026-12-22T18:00:00", "OffshoreWindPower": 200, "OnshoreWindPower": 100,
            "SolarPower": 0, "Biomass": 300, "Biogas": 100, "HydroPower": 0, "Waste": 100,
            "FossilGas": 150, "FossilOil": 0, "FossilHardCoal": 50,
        },
        "snit": {"dkkPrMwh": 1000.0, "co2": 100.0},
    }
