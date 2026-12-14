"""Вкладка MQTT: подключение, подписка, публикация, журнал сообщений."""

from __future__ import annotations

import csv
import queue
import time

from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from mbtools.core.plugin import AppContext
from mbtools.core.tasks import TaskHandle

from .worker import MqttCommand, MqttEvent, run_mqtt_session


class MqttTab(QWidget):
    """Вкладка плагина MQTT."""

    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx
        self._handle: TaskHandle | None = None
        self._commands: "queue.Queue[MqttCommand]" = queue.Queue()
        self._connected = False
        self._messages: list[tuple[str, str, int, str]] = []

        # --- Подключение ---
        self.host_edit = QLineEdit("127.0.0.1", self)
        self.port_spin = QSpinBox(self)
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(1883)

        self.client_id_edit = QLineEdit("mbtools_client", self)

        self.username_edit = QLineEdit(self)
        self.username_edit.setPlaceholderText("Необязательно")
        self.password_edit = QLineEdit(self)
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setPlaceholderText("Необязательно")

        self.keepalive_spin = QSpinBox(self)
        self.keepalive_spin.setRange(5, 3600)
        self.keepalive_spin.setValue(60)
        self.keepalive_spin.setSuffix(" с")

        self.connect_button = QPushButton("Подключиться", self)
        self.disconnect_button = QPushButton("Отключиться", self)
        self.disconnect_button.setEnabled(False)

        self._conn_widgets = [
            self.host_edit,
            self.port_spin,
            self.client_id_edit,
            self.username_edit,
            self.password_edit,
            self.keepalive_spin,
        ]

        conn_form = QFormLayout()
        conn_form.addRow("Брокер:", self.host_edit)
        conn_form.addRow("Порт:", self.port_spin)
        conn_form.addRow("Client ID:", self.client_id_edit)
        conn_form.addRow("Пользователь:", self.username_edit)
        conn_form.addRow("Пароль:", self.password_edit)
        conn_form.addRow("Keepalive:", self.keepalive_spin)
        conn_buttons = QHBoxLayout()
        conn_buttons.addWidget(self.connect_button)
        conn_buttons.addWidget(self.disconnect_button)
        conn_buttons.addStretch(1)
        conn_form.addRow(conn_buttons)
        conn_group = QGroupBox("Подключение", self)
        conn_group.setLayout(conn_form)

        # --- Подписка ---
        self.subscribe_topic_edit = QLineEdit("#", self)
        self.subscribe_qos_combo = QComboBox(self)
        self.subscribe_qos_combo.addItems(["0", "1", "2"])
        self.subscribe_button = QPushButton("Подписаться", self)
        self.subscribe_button.setEnabled(False)

        subscribe_form = QFormLayout()
        subscribe_form.addRow("Тема (фильтр):", self.subscribe_topic_edit)
        subscribe_form.addRow("QoS:", self.subscribe_qos_combo)
        subscribe_form.addRow(self.subscribe_button)
        subscribe_group = QGroupBox("Подписка", self)
        subscribe_group.setLayout(subscribe_form)

        # --- Публикация ---
        self.publish_topic_edit = QLineEdit(self)
        self.publish_payload_edit = QLineEdit(self)
        self.publish_qos_combo = QComboBox(self)
        self.publish_qos_combo.addItems(["0", "1", "2"])
        self.publish_retain_check = QCheckBox("Retain", self)
        self.publish_button = QPushButton("Опубликовать", self)
        self.publish_button.setEnabled(False)

        publish_form = QFormLayout()
        publish_form.addRow("Тема:", self.publish_topic_edit)
        publish_form.addRow("Сообщение:", self.publish_payload_edit)
        publish_form.addRow("QoS:", self.publish_qos_combo)
        publish_form.addRow(self.publish_retain_check)
        publish_form.addRow(self.publish_button)
        publish_group = QGroupBox("Публикация", self)
        publish_group.setLayout(publish_form)

        # --- Сообщения ---
        self.messages_table = QTableWidget(0, 4, self)
        self.messages_table.setHorizontalHeaderLabels(
            ["Время", "Тема", "QoS", "Сообщение"]
        )
        header = self.messages_table.horizontalHeader()
        for column in range(3):
            header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.messages_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.messages_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )

        self.clear_button = QPushButton("Очистить", self)
        self.export_button = QPushButton("Экспорт CSV", self)
        self.export_button.setEnabled(False)
        messages_buttons = QHBoxLayout()
        messages_buttons.addWidget(self.clear_button)
        messages_buttons.addWidget(self.export_button)
        messages_buttons.addStretch(1)

        messages_group = QGroupBox("Полученные сообщения", self)
        messages_layout = QVBoxLayout()
        messages_layout.addLayout(messages_buttons)
        messages_layout.addWidget(self.messages_table)
        messages_group.setLayout(messages_layout)

        self.status = QLabel("Не подключено", self)

        layout = QVBoxLayout(self)
        top_row = QHBoxLayout()
        top_row.addWidget(conn_group, 1)
        right_column = QVBoxLayout()
        right_column.addWidget(subscribe_group)
        right_column.addWidget(publish_group)
        top_row.addLayout(right_column, 1)
        layout.addLayout(top_row)
        layout.addWidget(messages_group, 1)
        layout.addWidget(self.status)

        self.connect_button.clicked.connect(self._connect)
        self.disconnect_button.clicked.connect(self._disconnect)
        self.subscribe_button.clicked.connect(self._subscribe)
        self.publish_button.clicked.connect(self._publish)
        self.clear_button.clicked.connect(self._clear_messages)
        self.export_button.clicked.connect(self._export_csv)

    # --- Подключение ---
    def _connect(self) -> None:
        if self._handle is not None:
            return
        host = self.host_edit.text().strip()
        if not host:
            self._set_status("Ошибка: не указан адрес брокера")
            return
        client_id = self.client_id_edit.text().strip() or "mbtools_client"
        port = int(self.port_spin.value())
        self._commands = queue.Queue()
        self._messages.clear()
        self.messages_table.setRowCount(0)
        self.export_button.setEnabled(False)
        self._connected = False

        handle = self.ctx.tasks.create(
            lambda tctx: run_mqtt_session(
                tctx,
                host=host,
                port=port,
                client_id=client_id,
                username=self.username_edit.text().strip(),
                password=self.password_edit.text(),
                keepalive=int(self.keepalive_spin.value()),
                commands=self._commands,
            ),
            name="mqtt-session",
        )
        self._handle = handle
        handle.data.connect(self._on_event)
        handle.error.connect(self._on_task_error)
        handle.finished.connect(self._on_finished)

        self.connect_button.setEnabled(False)
        self.disconnect_button.setEnabled(True)
        for widget in self._conn_widgets:
            widget.setEnabled(False)
        self._set_status("Подключение…")
        self.ctx.logger.info("MQTT: подключение к %s:%d", host, port)
        handle.start()

    def _disconnect(self) -> None:
        if self._handle is None:
            return
        self._handle.cancel()
        self.disconnect_button.setEnabled(False)
        self._set_status("Отключение…")

    def _on_event(self, event: MqttEvent) -> None:
        if event.kind == "connected":
            self._connected = True
            self.subscribe_button.setEnabled(True)
            self.publish_button.setEnabled(True)
            self._set_status(event.text)
            self.ctx.logger.info("MQTT: %s", event.text)
        elif event.kind == "message":
            self._append_message(event)
        elif event.kind == "error":
            self._set_status(f"Ошибка: {event.text}")
            self.ctx.logger.error("MQTT: %s", event.text)
        elif event.kind == "disconnected":
            self._connected = False
            self.subscribe_button.setEnabled(False)
            self.publish_button.setEnabled(False)
            self._set_status(event.text)
            self.ctx.logger.info("MQTT: %s", event.text)
        else:
            self._set_status(event.text)
            self.ctx.logger.info("MQTT: %s", event.text)

    def _on_task_error(self, message: str, exc: object) -> None:
        self._set_status(f"Ошибка: {message}")
        self.ctx.logger.error("MQTT: %s", message)

    def _on_finished(self) -> None:
        self._handle = None
        self._connected = False
        self.connect_button.setEnabled(True)
        self.disconnect_button.setEnabled(False)
        self.subscribe_button.setEnabled(False)
        self.publish_button.setEnabled(False)
        for widget in self._conn_widgets:
            widget.setEnabled(True)
        if self.status.text() in ("Подключение…", "Отключение…"):
            self._set_status("Не подключено")

    # --- Подписка и публикация ---
    def _subscribe(self) -> None:
        if not self._connected:
            return
        topic = self.subscribe_topic_edit.text().strip()
        if not topic:
            self._set_status("Ошибка: не указана тема подписки")
            return
        self._commands.put(
            MqttCommand(
                kind="subscribe",
                topic=topic,
                qos=int(self.subscribe_qos_combo.currentText()),
            )
        )
        self._set_status(f"Подписка: {topic}")

    def _publish(self) -> None:
        if not self._connected:
            return
        topic = self.publish_topic_edit.text().strip()
        if not topic:
            self._set_status("Ошибка: не указана тема публикации")
            return
        self._commands.put(
            MqttCommand(
                kind="publish",
                topic=topic,
                qos=int(self.publish_qos_combo.currentText()),
                payload=self.publish_payload_edit.text(),
                retain=self.publish_retain_check.isChecked(),
            )
        )
        self._set_status(f"Публикация в {topic}…")

    # --- Сообщения ---
    def _append_message(self, event: MqttEvent) -> None:
        timestamp = event.timestamp or time.time()
        stamp_short = time.strftime("%H:%M:%S", time.localtime(timestamp))
        stamp_full = time.strftime(
            "%Y-%m-%d %H:%M:%S", time.localtime(timestamp)
        )
        row = self.messages_table.rowCount()
        if row >= 5000:
            self.messages_table.removeRow(0)
            row = self.messages_table.rowCount()
        self.messages_table.insertRow(row)
        cells = [stamp_short, event.topic, str(event.qos), event.payload]
        for column, text in enumerate(cells):
            self.messages_table.setItem(
                row, column, QTableWidgetItem(text)
            )
        self._messages.append(
            (stamp_full, event.topic, event.qos, event.payload)
        )
        if len(self._messages) > 10_000:
            del self._messages[:2_000]
        self.export_button.setEnabled(True)

    def _clear_messages(self) -> None:
        self.messages_table.setRowCount(0)
        self._messages.clear()
        self.export_button.setEnabled(False)

    def _export_csv(self) -> None:
        if not self._messages:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Экспорт сообщений MQTT",
            "mqtt_messages.csv",
            "CSV (*.csv)",
        )
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as file:
                writer = csv.writer(file, delimiter=";")
                writer.writerow(["Время", "Тема", "QoS", "Сообщение"])
                for row in self._messages:
                    writer.writerow(row)
        except OSError as exc:
            self._set_status(f"Ошибка экспорта: {exc}")
            self.ctx.logger.error("MQTT: не удалось сохранить CSV: %s", exc)
            return
        self.ctx.logger.info(
            "MQTT: сообщения сохранены: %s (%d строк)",
            path,
            len(self._messages),
        )
        self._set_status(f"Сохранено строк: {len(self._messages)}")

    def _set_status(self, text: str) -> None:
        self.status.setText(text)
