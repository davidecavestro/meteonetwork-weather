"""Coordinator for consuming REST api endpoints on MeteoNetwork Weather component."""
import asyncio
import json
import logging

import aiohttp
import pytz

from custom_components.meteonetwork_weather.thresholds import DayThresholds
from . import const
from .const import API_BASE, CARDINAL_DIRECTIONS, DOMAIN


from homeassistant.core import callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.helpers.update_coordinator import UpdateFailed
from homeassistant.util import dt as homeassistant_dt

from datetime import datetime
from time import monotonic
from re import sub
from astral import LocationInfo
from astral.sun import sun, elevation
from math import radians, sin

_LOGGER = logging.getLogger(__name__)

# Maximum age of the last successful refresh during a temporary failure.
MAX_CACHED_DATA_AGE = 15 * 60

def _diagnostic_preview(payload, token):
    """Return a bounded preview of JSON error details, excluding other fields."""
    allowed = {"error", "errors", "message", "detail", "description",
               "code", "status", "title", "type", "error_description"}

    def sanitize(value, depth=0):
        """Filter nested error details."""
        if depth >= 5:
            return "[depth limit]"
        if isinstance(value, dict):
            return {
                key: sanitize(item, depth + 1)
                for key, item in value.items()
                if key.lower() in allowed
            }
        if isinstance(value, list):
            return [sanitize(item, depth + 1) for item in value[:10]]
        if isinstance(value, str):
            if token:
                value = value.replace(token, "[redacted]")
            value = sub(
                r"(?i)\b(?:bearer|basic)\s+[^\s,;]+",
                "[redacted]", value,
            )
            value = sub(
                r"(?i)\b(?:access[_-]?token|refresh[_-]?token|token|password|"
                r"secret|api[_-]?key|authorization|credential)s?\b"
                r"\s*[:=]\s*[^\s,;]+",
                "[redacted]", value,
            )
            return value[:2048]
        return value

    # Never include arbitrary scalar response bodies in logs.
    if not isinstance(payload, (dict, list)):
        return type(payload).__name__
    preview = json.dumps(sanitize(payload), ensure_ascii=True)
    return preview[:2048]

class MeteoNetworkDataUpdateCoordinator(DataUpdateCoordinator):
    """Data update coordinator for MeteoNetwork."""

    def __init__(self, hass, config_entry, update_interval, rate_limiter):
        """Initialize the data update coordinator."""
        self.rate_limiter = rate_limiter
        self.station_type = config_entry.data.get("station_type")
        self.latitude = config_entry.data.get("latitude")
        self.longitude = config_entry.data.get("longitude")
        self.station_name = config_entry.data.get("station_name")
        self.station_id = config_entry.data.get("station_id")
        self.token = config_entry.data.get("token")
        self.is_virtual = self.station_type == "virtual"
        self.infer_condition = config_entry.options.get(const.CONF_INFER_CONDITION)
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{_slugify(self.station_name) if self.is_virtual else self.station_id}",
            update_method=self._async_update_data,
            update_interval=update_interval,
        )
        self._lock = asyncio.Lock()  # To throttle manual updates
        self._last_successful_refresh = None
        self._temporary_fetch_failure = False
        self._cache_expiry = None
        self._cached_data_visible = False
        config_entry.async_on_unload(self._cancel_cache_expiry)

    @callback
    def _cancel_cache_expiry(self):
        """Cancel the cached data expiry notification."""
        if self._cache_expiry is not None:
            self._cache_expiry.cancel()
            self._cache_expiry = None

    @callback
    def _expire_cached_data(self):
        """Notify entities when cached data is no longer available."""
        self._cache_expiry = None
        if self.has_recent_cached_data:
            # The event loop may invoke a timer slightly before its deadline.
            remaining = MAX_CACHED_DATA_AGE - (
                monotonic() - self._last_successful_refresh
            )
            self._cache_expiry = self.hass.loop.call_later(
                max(0, remaining), self._expire_cached_data
            )
            return
        self._cached_data_visible = False
        if not self.last_update_success:
            self.async_update_listeners()

    @callback
    def _async_refresh_finished(self):
        """Schedule cache expiry even if subsequent refreshes keep failing."""
        super()._async_refresh_finished()
        self._cancel_cache_expiry()
        cached = not self.last_update_success and self.has_recent_cached_data
        if cached:
            remaining = MAX_CACHED_DATA_AGE - (
                monotonic() - self._last_successful_refresh
            )
            self._cache_expiry = self.hass.loop.call_later(
                max(0, remaining), self._expire_cached_data
            )
        elif self._cached_data_visible and not self.last_update_success:
            # Home Assistant skips listener notifications on repeated failures.
            self.async_update_listeners()
        self._cached_data_visible = cached

    @property
    def has_recent_cached_data(self):
        """Return whether cached data can be used after a fetch failure."""
        return (
            self._temporary_fetch_failure
            and self.data is not None
            and self._last_successful_refresh is not None
            and monotonic() - self._last_successful_refresh < MAX_CACHED_DATA_AGE
        )

    async def _async_update_data(self):
        """Fetch the latest data from the API."""
        self._temporary_fetch_failure = False
        try:
            sensor_data = await self.fetch_station_data()
        except (UpdateFailed, aiohttp.ClientError, TimeoutError):
            self._temporary_fetch_failure = True
            raise
        day_cfg = DayThresholds()
        latitude = sensor_data.get('latitude')
        longitude = sensor_data.get('longitude')

        # Determine the current condition based on configuration
        match self.infer_condition:
            case const.CONF_INFER_CONDITION_FROM_SENSORS:
                sensor_data["condition"] = await self._compute_condition_from_sensors(latitude, longitude, sensor_data)
            case const.CONF_INFER_CONDITION_FROM_SENSORS_WITH_CUSTOM_THRESHOLDS:
                opts = self.config_entry.options
                if opts.get("override_thresholds"):
                    day_cfg = DayThresholds(
                        clear_ratio=opts.get(
                            "day_clear_ratio", const.CONF_INFER_CONDITION_DAY_CLEAR_THRESHOLD_DEFAULT),
                        partly_ratio=opts.get(
                            "day_partly_ratio", const.CONF_INFER_CONDITION_DAY_PARTLY_THRESHOLD_DEFAULT),
                    )

                sensor_data["condition"] = await self._compute_condition_from_sensors(latitude, longitude, sensor_data, day_cfg)
            case _:  # CONF_INFER_CONDITION_DISABLED or any other value
                pass  # Do not compute condition

        self._last_successful_refresh = monotonic()
        return {
            "sensors": sensor_data,  # Include sensor data like temperature
        }

    async def async_throttled_update(self):
        """Manually trigger an update with throttling."""
        async with self._lock:  # Ensures only one update happens at a time
            return await self.async_request_refresh()

    def _store_float(self, source, source_key, target, target_key):
        if (value := source.get(source_key)) is not None:
            try:
                target[target_key] = float(value)
            except ValueError:
                target[target_key] = None

    def _log_invalid_response(self, response, reason, payload=None):
        """Log bounded diagnostic information about an unexpected response."""
        if not _LOGGER.isEnabledFor(logging.DEBUG):
            return

        # Do not log request headers, URLs, or arbitrary response fields.
        # Error details can contain credentials, so redact known sensitive
        # fields and the configured token before formatting the preview.
        preview = _diagnostic_preview(payload, self.token)
        _LOGGER.debug(
            "Unexpected MeteoNetwork API response: station=%s HTTP=%s "
            "reason=%s payload=%s",
            self.station_id if not self.is_virtual else "virtual",
            response.status,
            reason,
            preview,
        )

    async def fetch_station_data(self):
        """Fetch data from the station."""
        headers = {"Authorization": f"Bearer {self.token}"}
        _station_id = self.station_id
        async with aiohttp.ClientSession(headers=headers) as session:
            async def fetch_data():
                params = {}
                if self.is_virtual:
                    url = f"{API_BASE}/interpolated-realtime"
                    params["lat"] = self.latitude
                    params["lon"] = self.longitude
                else:
                    url = f"{API_BASE}/data-realtime/{_station_id}"

                return await session.get(url=url, params=params)

            response = await self.rate_limiter.throttle(lambda: fetch_data())
            if response.status != 200:
                if _LOGGER.isEnabledFor(logging.DEBUG):
                    try:
                        error_payload = await response.json()
                    except (ValueError, aiohttp.ClientError, TimeoutError):
                        error_payload = None
                    self._log_invalid_response(response, "HTTP error", error_payload)
                raise UpdateFailed(f"Error fetching data: {response.status}")

            try:
                payload = await response.json()
            except (ValueError, aiohttp.ContentTypeError):
                self._log_invalid_response(response, "Invalid JSON")
                raise UpdateFailed("Invalid JSON response from MeteoNetwork") from None

        extracted_data = {}
        if self.is_virtual:
            if not isinstance(payload, dict) or not payload:
                self._log_invalid_response(response, "Expected an object", payload)
                raise UpdateFailed("Invalid virtual station response from MeteoNetwork")
            data = payload
            extracted_data["station_name"] = self.station_name
        else:
            if not isinstance(payload, list) or not payload:
                self._log_invalid_response(response, "Expected a non-empty list", payload)
                raise UpdateFailed(
                    f"Unexpected API response for station {_station_id}: "
                    f"expected a non-empty list, got {type(payload).__name__}"
                )
            data = payload[0]
            if not isinstance(data, dict) or "name" not in data:
                self._log_invalid_response(response, "Invalid station object", payload)
                raise UpdateFailed(
                    f"Invalid station data for {_station_id}: "
                    "expected an object containing a name"
                )
            extracted_data["station_name"] = data["name"]

        extracted_data["raw"] = data

        # Extract temperature, humidity, and other data
        for key, value in data.items():
            if isinstance(value, str) and value.replace('.', '', 1).isdigit():
                self._store_float(data, key, extracted_data, key)
            else:
                extracted_data[key] = value
        self._store_float(data, "temperature", extracted_data, "temperature")
        self._store_float(data, "rh", extracted_data, "humidity")
        self._store_float(data, "wind_direction", extracted_data, "wind_bearing")
        self._store_float(data, "smlp", extracted_data, "pressure")
        self._store_float(data, "wind_speed", extracted_data, "wind_speed")
        self._store_float(data, "wind_gust", extracted_data, "wind_gust")
        self._store_float(data, "daily_rain", extracted_data, "daily_rain")
        self._store_float(data, "uv", extracted_data, "uv_index")
        self._store_float(data, "dew_point", extracted_data, "dew_point")
        self._store_float(data, "smlp", extracted_data, "pressure")
        self._store_float(data, "rain_rate", extracted_data, "rain_rate")

        if (extracted_data.get("wind_bearing")) is None:
            if (value := data.get("wind_direction_degree")) is not None:
                extracted_data["wind_bearing"] = CARDINAL_DIRECTIONS[int(
                    (float(value) + 11.25)/22.5)]

        if (extracted_data.get("uv_index")) is None:
            if (value := data.get("rad")) is not None:
                # Assuming UV Fraction = 6% => 0.06
                # For W/m², the scaling factor is 0.04 because it represents instantaneous power
                extracted_data["uv_index"] = round(float(value) * 0.06 * 0.04)

        extracted_data["last_update"] = datetime.now().isoformat()
        extracted_data["altitude"] = data.get("altitude")
        extracted_data["latitude"] = data.get("latitude")
        extracted_data["longitude"] = data.get("longitude")

        return extracted_data

    async def _compute_condition_from_sensors(self, lat, long, sensor_data, day_cfg=DayThresholds()):
        """Compute the current condition based on sensor data."""

        dt_str = sensor_data.get("observation_time_utc")
        if dt_str is None:
            return "unknown"
        dt = await self._local_dt(dt_str)
        return await self.classify_sky(lat, long, dt, sensor_data, day_cfg)

    async def _local_dt(self, dt_str):
        """Convert a datetime string to a localized datetime object."""

        # tz = await self.hass.states.get('timezone').state
        # Step 1: naive datetime
        dt = datetime.strptime(dt_str, "%Y-%m-%d %H:%M:%S")

        # Step 2: Make it timezone-aware (UTC)
        dt_utc = dt.replace(tzinfo=pytz.UTC)

        # Step 3: Convert to local timezone
        dt_local = homeassistant_dt.as_local(dt_utc)

        # Step 4: Convert to specific timezone
        # dt_hass = dt_utc.astimezone(pytz.timezone(tz))

        return dt_local

    async def classify_sky(self, lat, lon, dt, sensor_data, day_cfg: DayThresholds):
        """Classifies the sky condition.

        Based on:
        - Day: incident solar radiation (normalized to solar elevation)
        - Night: return always Unknows, as we miss the sky brightness (mag/arcsec²) corrected for Moon phase

        :param lat: latitude (float)
        :param lon: longitude (float)
        :param dt: datetime with tzinfo
        :param sensor_data: sensor data containing "ghi" [W/m²]
        :param day_cfg: the day thresholds configuration
        :return: string ["clear", "partlycloudy", "cloudy", "unknown"]
        """

        temperature = sensor_data.get("temperature")
        humidity = sensor_data.get("rh")
        dew_point = sensor_data.get("dew_point")
        wind_speed = sensor_data.get("wind_speed")
        precipitation = sensor_data.get("rain_rate")

        ghi = sensor_data.get("rad")  # solar radiation in W/m²

        # Precipitation overrides everything
        if precipitation is not None and precipitation > 0:
            if temperature is not None:
                if temperature <= 5:
                    return "snow"
                elif temperature <= 0:
                    return "snowy-rainy"
                if precipitation > 20:
                    return "pouring"
            return "rainy"

        # fog overrides wind
        if dew_point is not None and temperature is not None:
            temp_dp_diff = abs(temperature - dew_point)
            if temp_dp_diff <= 1.0:  # Temperature within 1°C of dew point
                return "fog"
            if humidity is not None and humidity > 97 and temp_dp_diff <= 2.0:
                return "fog"

        if wind_speed and wind_speed > 30:
            return "windy"

        city = LocationInfo(latitude=lat, longitude=lon)
        s = sun(city.observer, date=dt.date(), tzinfo=dt.tzinfo)

        is_day = s["sunrise"] <= dt <= s["sunset"]

        if is_day:
            if ghi is None:
                return "unknown"

            # Sun elevation in degrees
            h_sun = elevation(city.observer, dt)

            if h_sun <= 0:
                return "unknown"  # Sun below horizon (transitions)

            # Theoretical maximum irradiance (approximated)
            ghi_clear = 1000 * sin(radians(h_sun))

            # Normalization
            ghi_ratio = ghi / ghi_clear if ghi_clear > 0 else 0

            # Empirical thresholds (to be calibrated on local data)
            if ghi_ratio > day_cfg.clear:
                return "sunny"
            elif ghi_ratio > day_cfg.partly_cloudy:
                return "partlycloudy"
            else:
                if wind_speed and wind_speed > 30:
                    return "windy-variant"
                return "cloudy"

        else:  # if we had data about night sky brightness, we could classify night conditions here
            return "unknown"


def _slugify(s):
    s = s.lower().strip()
    s = sub(r'[^\w\s-]', '', s)
    s = sub(r'[\s_-]+', '-', s)
    s = sub(r'^-+|-+$', '', s)
    return s
