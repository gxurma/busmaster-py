"""Main application window: docks, menus, and the RX pump."""
from __future__ import annotations

import logging

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (
    QAction,
    QDockWidget,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
)

from ..config.settings import AppSettings
from ..core.driver_manager import DriverManager, all_driver_names, available_drivers
from ..core.dil import DriverError
from ..core.types import CanFrame
from ..database.dbc import DbcDatabase
from ..database.signal_decode import SignalWatch
from ..logging.logger import TraceLogger
from ..logging.replay import ReplayPlayer, load_log
from .channel_config import ChannelConfigDialog
from .connection_bar import ConnectionBar
from .signal_watch import SignalWatchView
from .signal_graph import SignalGraphView
from .dbc_editor import DbcEditorDialog
from .logging_options import LoggingOptionsDialog
from .trace_view import TraceView
from .transmit_view import TransmitView

log = logging.getLogger(__name__)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("BUSMASTER-Py — CAN / CAN FD Tool")
        self.resize(1200, 780)

        self.settings = AppSettings.load()
        self.manager = DriverManager()
        self.db = DbcDatabase()
        self.watch = SignalWatch(self.db)
        self.logger = TraceLogger()
        self.replay = ReplayPlayer(self.manager.inject)
        self._config = None

        # Views.
        self.trace = TraceView(self.db)
        self.transmit = TransmitView(self._send_frame)
        self.signal_view = SignalWatchView(self.watch)
        self.graph_view = SignalGraphView()

        self.setCentralWidget(self.trace)
        self._add_dock("Transmit", self.transmit, Qt.BottomDockWidgetArea)
        watch_dock = self._add_dock("Signal Watch", self.signal_view, Qt.RightDockWidgetArea)
        graph_dock = self._add_dock("Signal Graph", self.graph_view, Qt.RightDockWidgetArea)
        # Place the graph to the right of the signal watch.
        self.splitDockWidget(watch_dock, graph_dock, Qt.Horizontal)

        # Connection bar.
        drivers = available_drivers() or all_driver_names()
        self.conn_bar = ConnectionBar(
            drivers, self._connect, self._disconnect, self._configure
        )
        top = QDockWidget("Connection", self)
        top.setWidget(self.conn_bar)
        top.setFeatures(QDockWidget.NoDockWidgetFeatures)
        self.addDockWidget(Qt.TopDockWidgetArea, top)
        idx = self.conn_bar.driver_combo.findText(self.settings.driver)
        if idx >= 0:
            self.conn_bar.driver_combo.setCurrentIndex(idx)

        self._build_menu()
        self.statusBar().addPermanentWidget(QLabel("Ready"))

        # Fan-out: trace + signal watch + logger.
        self.manager.add_client(self._on_frame)

        # RX pump (drains buffer into GUI on the main thread).
        self._pump_timer = QTimer(self)
        self._pump_timer.setInterval(40)
        self._pump_timer.timeout.connect(self._pump)
        self._pump_timer.start()

        # Status poll.
        self._status_timer = QTimer(self)
        self._status_timer.setInterval(500)
        self._status_timer.timeout.connect(self._poll_status)
        self._status_timer.start()

        if self.settings.last_dbc:
            try:
                self.db.load(self.settings.last_dbc)
            except Exception:  # noqa: BLE001
                pass

    # -- UI plumbing ---------------------------------------------------
    def _add_dock(self, title: str, widget, area) -> QDockWidget:
        dock = QDockWidget(title, self)
        dock.setWidget(widget)
        dock.setAllowedAreas(Qt.AllDockWidgetAreas)
        self.addDockWidget(area, dock)
        return dock

    def _build_menu(self) -> None:
        m = self.menuBar()
        file_menu = m.addMenu("&File")
        self._act(file_menu, "Load DBC...", self._load_dbc)
        file_menu.addSeparator()

        db_menu = m.addMenu("&Database")
        self._act(db_menu, "New DBC Database", self._new_dbc)
        self._act(db_menu, "Edit DBC Database...", self._edit_dbc)
        self._act(db_menu, "Save DBC", self._save_dbc)
        self._act(db_menu, "Save DBC As...", self._save_dbc_as)

        self._act(file_menu, "Start Logging...", self._start_logging)
        self._act(file_menu, "Stop Logging", self._stop_logging)
        file_menu.addSeparator()
        self._act(file_menu, "Replay Log...", self._replay_log)
        self._act(file_menu, "Stop Replay", self._stop_replay)
        file_menu.addSeparator()
        self._act(file_menu, "Quit", self.close)

        view_menu = m.addMenu("&View")
        self._act(view_menu, "Clear Trace", self.trace.model.clear)
        self._act(view_menu, "Clear Signals", self._clear_signals)

        help_menu = m.addMenu("&Help")
        self._act(help_menu, "About", self._about)

    def _act(self, menu, text, slot) -> None:
        action = QAction(text, self)
        action.triggered.connect(slot)
        menu.addAction(action)

    # -- frame flow ----------------------------------------------------
    def _pump(self) -> None:
        frames = self.manager.pump(limit=5000)
        if frames:
            self.trace.add_frames(frames)

    def _on_frame(self, frame: CanFrame) -> None:
        # Runs on GUI thread via pump(). Feed logger + signal watch.
        if self.logger.active:
            self.logger.log_frame(frame)
        if self.db.loaded:
            samples = self.signal_view.update_from_frame(frame)
            if samples:
                self.graph_view.add_samples(samples)

    def _clear_signals(self) -> None:
        self.signal_view.clear()
        self.graph_view.clear()

    def _send_frame(self, frame: CanFrame) -> None:
        if not (self.manager.driver and self.manager.driver.running):
            self.statusBar().showMessage("Not connected — cannot transmit", 3000)
            return
        try:
            self.manager.send(frame)
        except DriverError as exc:
            self.statusBar().showMessage(f"TX failed: {exc}", 5000)

    # -- connection ----------------------------------------------------
    def _configure(self) -> None:
        driver_name = self.conn_bar.current_driver
        try:
            self.manager.load_driver(driver_name)
        except DriverError as exc:
            QMessageBox.warning(self, "Driver", str(exc))
            return
        interfaces = self.manager.list_interfaces()
        dlg = ChannelConfigDialog(interfaces, self)
        dlg.apply_defaults(
            self.settings.bitrate, self.settings.fd_enabled,
            self.settings.data_bitrate, self.settings.listen_only,
        )
        if dlg.exec_() == dlg.Accepted:
            cfg = dlg.result_config()
            if cfg is None:
                QMessageBox.warning(self, "Configure", "No hardware channel selected.")
                return
            self._config = cfg
            self.settings.driver = driver_name
            self.settings.bitrate = cfg.bitrate
            self.settings.fd_enabled = cfg.fd_enabled
            self.settings.data_bitrate = cfg.data_bitrate
            self.settings.listen_only = cfg.listen_only
            self.settings.save()
            self.statusBar().showMessage(f"Configured {cfg.interface.name}", 3000)

    def _connect(self) -> None:
        if self._config is None:
            self._configure()
        if self._config is None:
            return
        try:
            if not self.manager.driver:
                self.manager.load_driver(self.conn_bar.current_driver)
            self.manager.connect(self._config)
        except DriverError as exc:
            QMessageBox.critical(self, "Connect", str(exc))
            return
        self.conn_bar.set_connected(True)
        self.conn_bar.set_status("Active")

    def _disconnect(self) -> None:
        self.transmit.stop_all()
        self.manager.disconnect()
        self.conn_bar.set_connected(False)
        self.conn_bar.set_status("Offline")

    def _poll_status(self) -> None:
        if self.manager.driver and self.manager.driver.running:
            st = self.manager.status()
            self.conn_bar.set_status(f"{st.state.value}  load {st.bus_load_percent:.0f}%")

    # -- DBC / logging / replay ---------------------------------------
    def _load_dbc(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Load DBC", "", "DBC files (*.dbc)")
        if not path:
            return
        try:
            self.db.load(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "DBC", str(exc))
            return
        self.settings.last_dbc = path
        self.settings.save()
        self.statusBar().showMessage(f"Loaded {path}", 4000)
        self.trace.model.layoutChanged.emit()

    def _new_dbc(self) -> None:
        if not self.db.available:
            QMessageBox.warning(self, "DBC", "cantools is not installed; editing unavailable.")
            return
        self.db.new_database()
        self.watch.clear()
        self.signal_view.clear()
        self.statusBar().showMessage("Started new DBC database", 3000)
        self._edit_dbc()

    def _edit_dbc(self) -> None:
        if not self.db.available:
            QMessageBox.warning(self, "DBC", "cantools is not installed; editing unavailable.")
            return
        dlg = DbcEditorDialog(self.db, self, on_changed=self._on_db_edited)
        dlg.exec_()

    def _on_db_edited(self) -> None:
        # Refresh interpreted trace column + persist path if saved.
        self.trace.model.layoutChanged.emit()
        if self.db.path:
            self.settings.last_dbc = self.db.path
            self.settings.save()

    def _save_dbc(self) -> None:
        if not self.db.loaded:
            QMessageBox.information(self, "DBC", "No database to save.")
            return
        if not self.db.path:
            self._save_dbc_as()
            return
        try:
            self.db.save()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Save DBC", str(exc))
            return
        self.statusBar().showMessage(f"Saved {self.db.path}", 4000)

    def _save_dbc_as(self) -> None:
        if not self.db.loaded:
            QMessageBox.information(self, "DBC", "No database to save.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save DBC", "", "DBC files (*.dbc)")
        if not path:
            return
        if not path.lower().endswith(".dbc"):
            path += ".dbc"
        try:
            self.db.save(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Save DBC", str(exc))
            return
        self.settings.last_dbc = path
        self.settings.save()
        self.statusBar().showMessage(f"Saved {path}", 4000)

    def _start_logging(self) -> None:
        dlg = LoggingOptionsDialog(self)
        if dlg.exec_() != dlg.Accepted:
            return
        path = dlg.result_path()
        if not path:
            return
        try:
            self.logger.start(path, dlg.result_format(), dlg.result_max_size())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Logging", str(exc))
            return
        if dlg.result_max_size() > 0:
            self.statusBar().showMessage(
                f"Logging to {self.logger.current_path} (rotating by size)", 4000
            )
        else:
            self.statusBar().showMessage(f"Logging to {path}", 4000)

    def _stop_logging(self) -> None:
        if self.logger.active:
            n = self.logger.count
            self.logger.stop()
            self.statusBar().showMessage(f"Stopped logging ({n} frames)", 4000)

    def _replay_log(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Replay Log", "",
            "Log files (*.log *.csv *.asc);;All files (*)",
        )
        if not path:
            return
        try:
            frames = load_log(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Replay", str(exc))
            return
        if not frames:
            QMessageBox.information(self, "Replay", "No frames parsed from log.")
            return
        self.replay.play(frames)
        self.statusBar().showMessage(f"Replaying {len(frames)} frames from {path}", 4000)

    def _stop_replay(self) -> None:
        self.replay.stop()
        self.statusBar().showMessage("Replay stopped", 3000)

    def _about(self) -> None:
        QMessageBox.about(
            self,
            "About BUSMASTER-Py",
            "BUSMASTER-Py\n\n"
            "A minimalistic CAN bus logging and replaying tool to conveniently debug complex CAN bus systems.\n\n"
            "Insipred on https://github.com/rbei-etas/busmaster/tree/master and maybe uses parts of that.\n\n"
            "It shall be a cross platform Python 3.14 PyQt5 based program.\n\n"
            "Has and DBC database editor, and a signal plotting system too.\n\n"
            "Filtering is not (yet) supported. Feel free to implement that. But really, nobody needs that right now. \n\n"
            "Generated with lovable.dev on 2026-07-02.\n\n"
            "Ideated and created and debugged by Martin Gyurkó, enGYneer 2026\n\n"
            "Installation:\n\n"
            "\tpip install PyQt5 cantools\n\n"
            "Usage\n\n"
            "\tpython -m busmaster_py",
        )

    # -- lifecycle -----------------------------------------------------
    def closeEvent(self, event):  # noqa: N802
        self.replay.stop()
        self.transmit.stop_all()
        self.logger.stop()
        self.manager.disconnect()
        self.settings.save()
        super().closeEvent(event)
