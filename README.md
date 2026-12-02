# MeteoNetwork Weather integration for Home Assistant
Home Assistant unofficial integration for MeteoNetwork Weather current conditions

[![GitHub Release][releases-shield]][releases]
[![GitHub Activity][commits-shield]][commits]
[![License][license-shield]](LICENSE)
[![hacs][hacsbadge]][hacs]
[![Community Forum][forum-shield]][forum]


This integration adds support for retrieving the current conditions from
[MeteoNetwork realtime weather data of specific weather stations](https://api.meteonetwork.it/documentation.html#tag/Realtime-Data/paths/~1data-realtime~1%7Bstation_code%7D/get).

A valid Auth token for MeteoNetwork API is required.
You can configure multiple MeteoNetwork weather stations to get observed weather conditions.

> [!TIP]
If the MeteoNetwork station you want to add is _not under a **CC-BY 4.0** license_, most certainly
its data will not be available through the API, so this integration will not work.
However you can still use [Mauro Giacomelli’s integration](https://github.com/mgiako/MeteoNetwork-HTML-Scraper),
which reads values directly from the station’s webpage via scraping.

> [!NOTE]
If you are interested in a station operated by ARPA Veneto that doesn't work with this Meteonetwork integration,
you can also try the [arpa-veneto-weather](https://github.com/davidecavestro/arpa-veneto-weather) integration
which incidentally provides better recognition of the current weather state.

#### This integration will set up the following platforms.

Platform | Description
-- | --
`weather` | A Home Assistant `weather` entity, with current data.
`sensor` | A Home Assistant `sensor` entity, with all available sensor from the API.

## Temporary API failures

When a fetch fails after a successful refresh, weather and sensor entities retain their
last valid data for up to 15 minutes from that refresh. The `data_stale` state attribute indicates a failed refresh, and errors remain
visible in the Home Assistant logs. After the grace period the entities become
unavailable until the next successful refresh. Cached data is not persisted across
integration restarts. Automations requiring fresh observations should check
`data_stale` and the observation timestamp.

## Diagnosing unexpected API responses

Enable debug logging for the coordinator in Home Assistant:

```yaml
logger:
  logs:
    custom_components.meteonetwork_weather.coordinator: debug
```

Unexpected HTTP responses and invalid JSON or station response structures produce
a diagnostic message with the station identifier, HTTP status, reason and a
bounded preview of recognized JSON error fields (up to 2048 characters).
Successful responses, request headers and raw non-JSON bodies are not logged.
Sensitive fields are omitted and the configured token and common credential
patterns are redacted on a best-effort basis. Review debug logs for sensitive
information before sharing them, and disable debug logging when finished.

## Installation through HACS (Recommended Method)

If you are not familiar with HACS, or haven't installed it, I would recommend to
[look through the HACS documentation](https://hacs.xyz/), before continuing.

Register `davidecavestro/meteonetwork-weather` as an
[HACS custom repository](https://www.hacs.xyz/docs/faq/custom_repositories/).

## Manual installation

1. Create a new folder in your configuration folder (where the `configuration.yaml` lives) called `custom_components`
2. Download the [latest version](https://github.com/davidecavestro/meteonetwork-weather/releases) into the `custom_components` folder so that the full path from your config folder is `custom_components/meteonetwork_weather/`
3. Restart Home Assistant.
4. Once Home Assistant is started, from the UI go to Configuration > Integrations > Add Integrations. Search for "MeteoNetwork Weather". After selecting, it could take up to a minute.

## Configuration

To add MeteoNetwork Weather to your installation, do the following:

- Go to _Settings_ then _Devices % services_.
- From the _Integrations_ tab click the ⊕ _Add Integration_ button on the lower right corner.
- Search for *MeteoNetwork Weather* and click the integration.
- When loaded, there will be a configuration wizard, where you must enter:

  | Parameter | Required | Default Value | Description |
  | --------- | -------- | ------------- | ----------- |
  | `Auth Token`   | Yes      | None          | The token provided by MeteoNetwork. You can generate it from the [MeteoNetwork API documentation](https://api.meteonetwork.it/documentation.html#tag/User-Login/paths/~1login/post). |
  | `Station Type` | Yes | Real | Choose the type of Weather Station. Choose a real one near your home, or
  a virtual one based on latitude and longitude to get interpolated data from nearest real stations. |
  | `Station ID` (for real stations) | Yes | None | Choose the Weather Station for getting current conditions among the available ones. Check [the live map](https://www.meteonetwork.it/rete/livemap/) or [the stations list](https://www.meteonetwork.eu/it/stations-list). |
  | `Latitude` (for virtual stations) | Yes | None | Virtual station latitude. |
  | `Longitude` (for virtual stations) | Yes | None | Virtual station longitude. |
  | `Station name` (for virtual stations) | Yes | None | Virtual station name. |

- Complete the wizard to save your data. If all goes well you should now have a new Weather entity with data from MeteoNetwork Forecast
- **Please Note**: You can configure multiple instances of the Integration.

### Preferences

Once you have configured a station, you can control some options from ⚙ (its _Configure_ action):

- **Expose extended sensors**: Expose additional sensors, covering daily high/avg/low temperature and so on
- **Expose station attributes as sensors**: Expose as sensors some station attributes such as longitude, latitude, altitude, etc
- **Expose JSON extra attributes for raw data**: Expose JSON extra attributes for raw data
- **Compute the current condition**: Expose the weather state as computed from available metrics

## Compute the current weather condition

Since the stations don't provide data for current sky condition, the weather
state has been historically left to _Unknown_.

Since v0.7 this integration optionally computes the current sky condition
with a best-effort approach based on available sensors:
<dl>
<dt>
day - sun above the horizon
</dt>
<dd>
it compares the actual sunlight (Global Horizontal Irradiance) with the maximum expected
for the current sun position, as its elevation over the horizon and the azimuth actually reflects
the <i>latitude</i>, the <i>season</i> and the <i>time</i> of the day.<br>
Based on the realtime data available for solar radiation.

When available, it also uses data such as <i>precipitation</i>, <i>humidity</i>, <i>dew point</i> and <i>wind speed</i> to make
the best possible estimate of the actual sky conditions.
</dd>
<dt>
night - sun below the horizon
</dt>
<dd>
we miss data about the actual night sky brightness, so we can just detect precipitation or wind.
</dd>
</dl>

> [!NOTE]
This feature is still under test, so it is disabled by default.<br>
In order to enable it, go to <i>Configuration > Integrations > Meteonetwork Weather</i>.<br>
Click on the gear on the station you are interested in.<br>
Then choose <i>Compute the current condition: &gt; <b>From sensors</b></i>.

> [!TIP]
If you want to experiment - choose  <i>Compute the current condition</i>: <i>From sensors
using custom thresholds</b></i> to set custom thresholds
for separately switching between <i>clear</i>, <i>partly cloudy</i> and <i>cloudy</i> based
on solar radiance during day.

## Enable Debug Logging

If logs are needed for debugging or reporting an issue, use the following configuration.yaml:

```yaml
logger:
  default: error
  logs:
    custom_components.meteonetwork-weather: debug
```

## Disclaimer

This project is not affiliated with, endorsed by, or sponsored by MeteoNetwork (Associazione MeteoNetwork OdV).

The data and information provided through this integration are sourced from the MeteoNetwork API, which is publicly available and licensed under the Creative Commons Attribution 4.0 INternational (CC BY 4.0) license unless otherwise specified.

### Terms of Use

All trademarks, logos, and distinctive signs visible on MeteoNetwork's website are the property of MeteoNetwork and cannot be used without prior authorization.

Any reproduction, distribution, modification, or use of MeteoNetwork's content must attribute the source by citing "MeteoNetwork" and providing the URL: https://meteonetwork.it.

This project utilizes MeteoNetwork's data strictly within the terms of the [Creative Commons Attribution 4.0 INternational license](https://creativecommons.org/licenses/by/4.0/deed).

### Limitations of Liability

MeteoNetwork disclaims all responsibility for the accuracy, completeness, and timeliness of the data provided via their API, and for any issues arising from its use. Users should refer to MeteoNetwork's official site for authoritative information.

For more details about MeteoNetwork's copyright and licensing terms, visit their [website](https://www.meteonetwork.eu/).



***

[commits-shield]: https://img.shields.io/github/commit-activity/y/davidecavestro/meteonetwork-weather.svg?style=flat-square
[commits]: https://github.com/davidecavestro/meteonetwork-weather/commits/main
[hacs]: https://www.hacs.xyz/docs/faq/custom_repositories/
[hacsbadge]: https://img.shields.io/badge/HACS-Default-orange.svg?style=flat-square
[forum-shield]: https://img.shields.io/badge/community-forum-brightgreen.svg?style=flat-square
[forum]: https://community.home-assistant.io/
[license-shield]: https://img.shields.io/github/license/davidecavestro/meteonetwork-weather.svg?style=flat-square
[releases-shield]: https://img.shields.io/github/release/davidecavestro/meteonetwork-weather.svg?style=flat-square
[releases]: https://github.com/davidecavestro/meteonetwork-weather/releases
