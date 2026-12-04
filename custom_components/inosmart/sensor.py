"""Sensor platform for Inotherm Inosmart BLE."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Optional

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import DOMAIN
from .coordinator import InosmartDoorManager, InosmartSnapshot
from .entity import InosmartEntity


@dataclass(frozen=True, kw_only=True)
class InosmartSensorDescription(SensorEntityDescription):
    value_fn: Callable[[InosmartDoorManager, InosmartSnapshot], Any]


SENSORS: tuple[InosmartSensorDescription, ...] = (
    InosmartSensorDescription(
        key="firmware_version",
        translation_key="firmware_version",
        icon="mdi:chip",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda _m, s: s.device_info.main_fw_version if s.device_info else None,
    ),
    InosmartSensorDescription(
        key="temperature",
        translation_key="temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda _m, s: s.sys_clock.temperature_c if s.sys_clock else None,
    ),
    InosmartSensorDescription(
        key="last_status",
        translation_key="last_status",
        icon="mdi:information-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda _m, s: s.last_task_status,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    manager: InosmartDoorManager = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = [InosmartSensor(manager, desc) for desc in SENSORS]
    entities.append(InosmartOpenCounterSensor(manager))
    async_add_entities(entities)


class InosmartSensor(InosmartEntity, SensorEntity):
    entity_description: InosmartSensorDescription

    def __init__(
        self, manager: InosmartDoorManager, description: InosmartSensorDescription
    ) -> None:
        super().__init__(manager, f"sensor_{description.key}")
        self.entity_description = description

    @property
    def native_value(self) -> Optional[Any]:
        return self.entity_description.value_fn(self._manager, self._manager.snapshot)


class InosmartOpenCounterSensor(InosmartEntity, RestoreEntity, SensorEntity):
    """Main lock open counter, counted from the moment of installation (starts at 0).

    The door reports a lifetime counter. The first value seen is stored as
    baseline and subtracted, so the sensor starts at 0.
    """

    _attr_translation_key = "main_lock_counter"
    _attr_icon = "mdi:counter"
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, manager: InosmartDoorManager) -> None:
        super().__init__(manager, "sensor_main_lock_counter")
        self._baseline: Optional[int] = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            try:
                self._baseline = int(last.attributes["door_counter_baseline"])
            except (KeyError, TypeError, ValueError):
                self._baseline = None

    @property
    def _raw(self) -> Optional[int]:
        info = self._manager.snapshot.system_info
        return info.mainlock_counter if info else None

    @property
    def native_value(self) -> Optional[int]:
        raw = self._raw
        if raw is None:
            return None
        if self._baseline is None:
            self._baseline = raw
        return max(raw - self._baseline, 0)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"door_counter_baseline": self._baseline}
