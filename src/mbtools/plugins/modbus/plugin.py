"""Плагин Modbus: вкладки RTU и TCP."""

from __future__ import annotations

from mbtools.core.plugin import AppContext, PluginTab, ProtocolPlugin

from .ui_rtu import ModbusRtuTab
from .ui_tcp import ModbusTcpTab


class ModbusPlugin(ProtocolPlugin):
    api_version = 1
    id = "modbus"
    title = "Modbus"
    order = 10

    def create_tabs(self, ctx: AppContext) -> list[PluginTab]:
        return [
            PluginTab(title="Modbus RTU (COM)", widget=ModbusRtuTab(ctx)),
            PluginTab(title="Modbus TCP", widget=ModbusTcpTab(ctx)),
        ]
