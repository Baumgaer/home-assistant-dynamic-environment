"""Shared fixtures. The PHCC plugin provides ``hass`` for HA-backed tests;
pure engine tests never request it."""

pytest_plugins = ["pytest_homeassistant_custom_component"]
