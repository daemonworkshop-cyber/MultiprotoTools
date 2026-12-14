"""Плагин MQTT: вкладка подключения и обмена сообщениями."""

from __future__ import annotations

from mbtools.core.plugin import AppContext, PluginTab, ProtocolPlugin

from .ui_mqtt import MqttTab


class MqttPlugin(ProtocolPlugin):
    api_version = 1
    id = "mqtt"
    title = "MQTT"
    order = 20

    def create_tabs(self, ctx: AppContext) -> list[PluginTab]:
        return [PluginTab(title="MQTT", widget=MqttTab(ctx))]
