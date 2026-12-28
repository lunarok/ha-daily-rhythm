"""Fixtures."""

import pytest

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations: None) -> None:
    """Load the integration in every test."""


@pytest.fixture(autouse=True)
async def _time_zone(hass) -> None:
    """Use a time zone with clock changes."""
    await hass.config.async_set_time_zone("Europe/Paris")
