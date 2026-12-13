# Gaposa for Home Assistant

A Home Assistant custom integration for [Gaposa](https://www.gaposa.com/) motorized window shades, controlled through the Gaposa RollApp cloud service.

Originally developed as a Home Assistant Core integration ([home-assistant/core#161442](https://github.com/home-assistant/core/pull/161442)); published here following Home Assistant's move of new integrations to the [Marketplace](https://contributors.home-assistant.io/marketplace/).

## Features

- Cover entities for each Gaposa motor (open / close / stop)
- Cloud polling via the [pygaposa](https://github.com/mwatson2/pygaposa) library
- Config flow: set up entirely from the Home Assistant UI with your RollApp credentials

## Installation

### Via the Home Assistant Marketplace / HACS

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=mwatson2&repository=ha-gaposa&category=integration)

Click the badge above, or add this repository (`mwatson2/ha-gaposa`) as an integration manually, install it, then restart Home Assistant if prompted.

### Manual

Copy `custom_components/gaposa/` into the `custom_components/` folder of your Home Assistant configuration directory and restart Home Assistant.

## Setup

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=gaposa)

Add the **Gaposa** integration and enter the email address and password of your Gaposa RollApp account.

## Issues

Report problems at [issues](https://github.com/mwatson2/ha-gaposa/issues).
