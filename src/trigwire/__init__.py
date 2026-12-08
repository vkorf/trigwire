"""Full control of Elektron devices (Syntakt first) over USB MIDI."""
from .config import DeviceConfig
from .params import Parameter, ParameterTable, Trigger, TriggerMap
from .device import SyntaktConnection

__all__ = ["DeviceConfig", "Parameter", "ParameterTable", "Trigger", "TriggerMap", "SyntaktConnection"]
