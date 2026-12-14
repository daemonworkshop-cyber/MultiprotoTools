"""Фоновая сессия MQTT на базе paho-mqtt."""

from __future__ import annotations

import queue
import time
from dataclasses import dataclass

import paho.mqtt.client as mqtt

from mbtools.core.tasks import TaskContext


@dataclass(frozen=True)
class MqttEvent:
    kind: str
    text: str = ""
    topic: str = ""
    payload: str = ""
    qos: int = 0
    timestamp: float = 0.0


@dataclass(frozen=True)
class MqttCommand:
    kind: str
    topic: str
    qos: int = 0
    payload: str = ""
    retain: bool = False


def _reason_code(value: object) -> int:
    raw = getattr(value, "value", value)
    try:
        return int(raw)
    except (TypeError, ValueError):
        return 0


def _create_client(client_id: str):
    if hasattr(mqtt, "CallbackAPIVersion"):
        return mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, client_id=client_id
        )
    return mqtt.Client(client_id=client_id)


def run_mqtt_session(
    tctx: TaskContext,
    *,
    host: str,
    port: int,
    client_id: str,
    username: str,
    password: str,
    keepalive: int,
    commands: "queue.Queue[MqttCommand]",
) -> None:
    """Сессия MQTT до отмены задачи; события уходят в UI через tctx.data."""
    client = _create_client(client_id)
    if username:
        client.username_pw_set(username, password or None)

    state = {"connected": False, "disconnected": False, "cancelled": False}

    def on_connect(_client, _userdata, _flags, reason_code, properties=None):
        code = _reason_code(reason_code)
        if code == 0:
            state["connected"] = True
            tctx.data(MqttEvent(kind="connected", text="Подключено к брокеру"))
        else:
            tctx.data(
                MqttEvent(
                    kind="error",
                    text=f"Брокер отклонил подключение, код {code}",
                )
            )

    def on_disconnect(_client, _userdata, *args):
        code = 0
        if len(args) == 1:
            code = _reason_code(args[0])
        elif len(args) >= 2:
            code = _reason_code(args[1])
        state["connected"] = False
        state["disconnected"] = True
        if not state["cancelled"]:
            text = "Отключено от брокера"
            if code:
                text += f" (код {code})"
            tctx.data(MqttEvent(kind="disconnected", text=text))

    def on_message(_client, _userdata, message):
        try:
            payload = message.payload.decode("utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            payload = repr(message.payload)
        tctx.data(
            MqttEvent(
                kind="message",
                topic=message.topic,
                payload=payload,
                qos=int(message.qos),
                timestamp=time.time(),
            )
        )

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message

    try:
        client.connect(host, port, keepalive)
    except Exception as exc:  # noqa: BLE001
        tctx.data(
            MqttEvent(kind="error", text=f"Не удалось подключиться: {exc}")
        )
        return

    try:
        while not tctx.is_cancelled and not state["disconnected"]:
            client.loop(timeout=0.1)
            if not state["connected"]:
                continue
            while True:
                try:
                    command = commands.get_nowait()
                except queue.Empty:
                    break
                if command.kind == "subscribe":
                    result, _mid = client.subscribe(
                        command.topic, qos=command.qos
                    )
                    if result == mqtt.MQTT_ERR_SUCCESS:
                        tctx.data(
                            MqttEvent(
                                kind="subscribed",
                                text=f"Подписка: {command.topic}",
                                topic=command.topic,
                            )
                        )
                    else:
                        tctx.data(
                            MqttEvent(
                                kind="error",
                                text=f"Ошибка подписки на {command.topic}: "
                                f"код {result}",
                            )
                        )
                elif command.kind == "publish":
                    info = client.publish(
                        command.topic,
                        command.payload,
                        qos=command.qos,
                        retain=command.retain,
                    )
                    if info.rc == mqtt.MQTT_ERR_SUCCESS:
                        tctx.data(
                            MqttEvent(
                                kind="published",
                                text=f"Опубликовано в {command.topic}",
                                topic=command.topic,
                            )
                        )
                    else:
                        tctx.data(
                            MqttEvent(
                                kind="error",
                                text=f"Ошибка публикации в {command.topic}: "
                                f"код {info.rc}",
                            )
                        )
    finally:
        state["cancelled"] = True
        try:
            client.disconnect()
            client.loop(timeout=0.1)
        except Exception:  # noqa: BLE001
            pass
        tctx.data(MqttEvent(kind="disconnected", text="Сеанс MQTT завершён"))
