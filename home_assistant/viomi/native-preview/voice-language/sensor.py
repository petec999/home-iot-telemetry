"""Shared coordinator sensors."""
from datetime import datetime, timedelta, timezone
from functools import partial
import re
import time
from miio import DeviceException
from homeassistant.components.sensor import SensorEntity,SensorDeviceClass
from homeassistant.const import EntityCategory
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.helpers.event import async_track_time_interval
from .const import DOMAIN

SCAN_INTERVAL = timedelta(minutes=5)

SENSORS=[
    ("battery_level","Battery","%",False),
    ("cleaning_time","Cleaning time","min",False),
    ("cleaned_area","Cleaned area","m²",False),
    ("water_grade","Water grade",None,False),
    ("bin_type","Bin type",None,False),
    ("cleaning_mode","Cleaning mode",None,False),
    ("mop_attached","Mop attached",None,False),
    ("mop_route","Mop route",None,False),
    ("repeat_cleaning","Repeat cleaning",None,False),
    ("voice_volume","Voice volume","%",False),
    ("charging","Charging",None,False),
    ("map_id","Current map ID",None,True),
    ("map_count","Saved maps",None,True),
    ("has_map","Has map",None,True),
    ("remember_map","Remember map",None,True),
    ("position_x","Map position X",None,True),
    ("position_y","Map position Y",None,True),
    ("position_heading","Map heading",None,True),
    ("error_code","Error code",None,True),
    ("error_message","Opis błędu",None,True),
    ("do_not_disturb","Do not disturb",None,False),
]
for key,name in (("main_brush","Main brush"),("side_brush","Side brush"),("filter","Filter"),("mop","Mop")):
    SENSORS.extend([(key+"_used",name+" used","h",True),
                    (key+"_left",name+" remaining","h",True),
                    (key+"_remaining_pct",name+" remaining percentage","%",True)])

async def async_setup_entry(hass,entry,async_add_entities):
    coordinator=hass.data[DOMAIN][entry.entry_id]
    async_add_entities([ViomiSensor(coordinator,*spec) for spec in SENSORS])
    async_add_entities([ViomiVoiceLanguageSensor(coordinator)], update_before_add=True)

class ViomiSensor(CoordinatorEntity,SensorEntity):
    _attr_has_entity_name=True
    def __init__(self,coordinator,key,name,unit,diagnostic):
        super().__init__(coordinator)
        self.key=key
        self._attr_name=name
        self._attr_unique_id=coordinator.uid+"_"+key
        self._attr_device_info=coordinator.device_info
        self._attr_native_unit_of_measurement=unit
        self._attr_entity_category=EntityCategory.DIAGNOSTIC if diagnostic else None
        if key=="battery_level":
            self._attr_device_class=SensorDeviceClass.BATTERY

    @property
    def native_value(self):
        return self.coordinator.data.get(self.key)


# VIOMI_VOICE_LANGUAGE_READBACK_V1
# Protocol reference: Hypfer/Valetudo, ViomiVoicePackManagementCapability.
# get_downloadstatus is a read operation; curVoice is the applied pack.
# Never infer the current language from targetVoice or a requested setter.
# VIOMI_VOICE_OPERATION_READBACK_V2
# Operation classification follows Valetudo's Viomi capability, with
# explicit unknown for absent or malformed optional telemetry.
def _voice_code(value):
    return value if type(value) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", value) else None


def voice_status(raw):
    if type(raw) is list and len(raw) == 1:
        raw = raw[0]
    if type(raw) is not dict:
        return None
    current = _voice_code(raw.get("curVoice"))
    if current is None:
        return None
    value = raw.get("targetVoice")
    target = _voice_code(value)
    progress = raw.get("progress")
    if type(progress) is not int or not 0 <= progress <= 100:
        progress = None
    if type(value) is str and value == "":
        operation = "idle"
    elif target is None:
        operation = "unknown"
    elif target in ("en", "zh") or progress == 100:
        operation = "installing"
    elif progress is not None:
        operation = "downloading"
    else:
        operation = "unknown"
    # Do not let a previous progress value imply an active operation.
    return {"current": current, "target": target,
            "progress": progress if target is not None else None,
            "operation": operation}


def voice_language(raw):
    status = voice_status(raw)
    return status["current"] if status is not None else None


# VIOMI_VOICE_FAST_READBACK_V3
VOICE_NORMAL_SECONDS = 300
VOICE_ACTIVE_MIN_SECONDS = 25
VOICE_ACTIVE_TICK_SECONDS = 30
VOICE_ACTIVE_MAX_AGE = 540

def voice_fast_active(states, now):
    """Only accelerate during the existing, owner-initiated HA script."""
    if states is None:
        return False
    script = states.get("script.viomi_voice_language_change")
    robot = states.get("vacuum.viomi_v8_local")
    if (script is None or robot is None or script.state != "on"
            or script.attributes.get("current") != 1
            or robot.state != "docked" or robot.attributes.get("charging") != "on"):
        return False
    started = script.attributes.get("last_triggered")
    if not isinstance(started, datetime) or started.tzinfo is None:
        return False
    age = (now - started).total_seconds()
    return 0 <= age <= VOICE_ACTIVE_MAX_AGE


class ViomiVoiceLanguageSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_name = "Voice language"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_should_poll = True
    _attr_native_value = None
    _attr_available = False

    def __init__(self, coordinator):
        self.coordinator = coordinator
        self._attr_unique_id = coordinator.uid + "_voice_language"
        self._attr_device_info = coordinator.device_info
        self._last_attempt = float("-inf")
        self._attr_extra_state_attributes = {}
        self._fast_refresh_pending = False

    def _fast_read_active(self):
        return voice_fast_active(
            getattr(self.coordinator.hass, "states", None),
            datetime.now(timezone.utc),
        )

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(async_track_time_interval(
            self.hass, self._active_refresh,
            timedelta(seconds=VOICE_ACTIVE_TICK_SECONDS),
        ))

    async def _active_refresh(self, _now):
        if (self._fast_refresh_pending or not self._fast_read_active()
                or not self.coordinator.last_update_success):
            return
        self._fast_refresh_pending = True
        try:
            await self.async_update_ha_state(force_refresh=True)
        finally:
            self._fast_refresh_pending = False

    async def async_update(self):
        # Share the installed coordinator's serial MIIO channel. Throttle
        # even manual update requests; never introduce a second connection.
        async with self.coordinator.io_lock:
            now = time.monotonic()
            interval = (VOICE_ACTIVE_MIN_SECONDS if self._fast_read_active()
                        else VOICE_NORMAL_SECONDS)
            if now - self._last_attempt < interval:
                return
            self._last_attempt = now
            self._attr_native_value = None
            self._attr_available = False
            self._attr_extra_state_attributes = {}
            if not self.coordinator.last_update_success:
                return
            try:
                raw = await self.coordinator.hass.async_add_executor_job(
                    partial(self.coordinator.device.send, "get_downloadstatus", [], retry_count=1)
                )
                status = voice_status(raw)
            except (DeviceException, OSError, ValueError, TypeError, IndexError, KeyError):
                return
            if status is None:
                return
            self._attr_native_value = status["current"]
            self._attr_extra_state_attributes = {
                "target_language": status["target"],
                "download_progress": status["progress"],
                "voice_operation": status["operation"],
                "voice_sampled_at": datetime.now(timezone.utc).isoformat(),
            }
            self._attr_available = True
