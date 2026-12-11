import logging
import json
from time import time
from datetime import datetime
from typing import Any, Self

from homeassistant.components.image import DOMAIN, ImageEntity, ImageEntityDescription
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .config_flow import XiaomiCloudMapExtractorConfigEntry
from .const import CONTENT_TYPE
from .connector.vacuums.base.model import VacuumApi
from .connector.vacuums.vacuum_viomi import viomi_floor_identity_matches
from .coordinator import XiaomiCloudMapExtractorDataUpdateCoordinator
from .entity import XiaomiCloudMapExtractorEntity

_LOGGER = logging.getLogger(__name__)
KEY = "live_map"
# Local floor-control binding, not a generic upstream feature.
# The owner installation has exactly one Viomi cloud image entity.
_VIOMI_FLOOR_STATUS = "input_text.viomi_floor_status"


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: XiaomiCloudMapExtractorConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = config_entry.runtime_data.coordinator
    async_add_entities(
        [XiaomiCloudMapExtractorImageEntity(hass, coordinator, config_entry)]
    )


class XiaomiCloudMapExtractorImageEntity(XiaomiCloudMapExtractorEntity, ImageEntity):
    def __init__(
        self: Self,
        hass: HomeAssistant,
        coordinator: XiaomiCloudMapExtractorDataUpdateCoordinator,
        config_entry: XiaomiCloudMapExtractorConfigEntry,
    ) -> None:
        XiaomiCloudMapExtractorEntity.__init__(
            self, coordinator, config_entry, DOMAIN, KEY
        )
        ImageEntity.__init__(self, hass)
        self.content_type = CONTENT_TYPE
        self.entity_description = ImageEntityDescription(key=KEY, translation_key=KEY)


    def _viomi_floor_bound(self) -> bool:
        return self._used_map_api == VacuumApi.VIOMI

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self._viomi_floor_bound():
            self.async_on_remove(async_track_state_change_event(
                self.hass, [_VIOMI_FLOOR_STATUS], self._floor_status_changed
            ))

    @callback
    def _floor_status_changed(self, event) -> None:
        self.async_write_ha_state()

    def _data(self):
        # Gate the cached bytes as well as current availability/attributes:
        # a floor change must not leak the old raster or its calibration.
        data = super()._data()
        if not self._viomi_floor_bound():
            return data
        if data is None or data.map_data is None:
            return None
        status = self.hass.states.get(_VIOMI_FLOOR_STATUS)
        if status is None:
            return None
        try:
            floor = json.loads(status.state)
        except (ValueError, TypeError):
            return None
        if not viomi_floor_identity_matches(
            getattr(data.map_data, "_viomi_cloud_map_id", None), floor, time()
        ):
            return None
        return data

    @property
    def available(self) -> bool:
        return super().available and (
            not self._viomi_floor_bound() or self._data() is not None
        )

    def image(self: Self) -> bytes | None:
        data = self._data()
        if data is None:
            return None
        return data.map_image

    @property
    def image_last_updated(self: Self) -> datetime | None:
        # The frontend fetches the image again only when this moves, so it
        # follows the image, which moves with the robot, rather than the map.
        data = self._data()
        if data is None:
            return None
        return data.last_image_update_timestamp

    @property
    def extra_state_attributes(self: Self) -> dict[str, Any]:
        attrs = super().extra_state_attributes
        if (map_data := self._map_data()) is not None:
            attrs["calibration_points"] = map_data.calibration()
            attrs["rooms"] = {k: v.as_dict() for k, v in (map_data.rooms or {}).items()}
        return attrs
