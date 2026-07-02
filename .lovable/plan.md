# BUSMASTER‑Py — Cross-platform CAN tool (Python3 / PyQt5)

A modernized rewrite of BUSMASTER's core, keeping its proven concepts (Driver Interface Layer, trace window, transmit, DBC decoding, logging/replay) but as a clean PyQt5 desktop app that runs anywhere Python3 + PyQt5 exist.

> Note: this is a standalone Python desktop project, not the web preview in this workspace. The Lovable live preview won't render it; it runs via `python -m busmaster_py`. I'll keep it in its own top-level folder.

## Phase 1 scope (agreed)
- Live CAN / CAN FD trace (monitor) window — raw + interpreted views
- Transmit window — manual + cyclic frames
- DBC database load + signal decoding + signal watch
- Logging (to file) + replay of logged traffic
- Drivers: **Kvaser** and **IXXAT**, direct vendor-SDK wrappers, CAN + CAN FD only

## Architecture (mirrors BUSMASTER's layering)

```text
busmaster_py/
  core/         bus-agnostic domain model + engine
    types.py          CanFrame, ChannelConfig, BusType, enums (mirrors Struct_CAN_.h)
    dil.py            BaseCanDriver abstract class (the DIL contract)
    driver_manager.py enumerate/select/load drivers, client registry, RX fan-out
    ringbuffer.py     thread-safe RX buffer + Qt signal bridge
  drivers/
    kvaser/           canlib ctypes wrapper -> KvaserCanDriver(BaseCanDriver)
    ixxat/            VCI V4 ctypes wrapper -> IxxatCanDriver(BaseCanDriver)
    stub/             simulated driver (dev/test without hardware; = CAN_STUB)
  database/
    dbc.py            DBC parse/decode/encode (via cantools)
    signal_decode.py  frame -> signal values, watch model
  logging/
    logger.py         write .asc/.blf/.csv + BUSMASTER-style .log
    replay.py         timed re-transmit / re-inject from a log file
  ui/
    main_window.py    QMainWindow, docking, menus, toolbar
    trace_view.py     virtual-model table (raw + interpreted, overwrite/append)
    transmit_view.py  TX list, cyclic timers
    signal_watch.py   live decoded signals
    channel_config.py hardware select + bitrate/CAN FD dialog
    connection_bar.py connect/disconnect, driver picker
  config/settings.py  persisted app + channel config (JSON, replaces .cfx)
  app.py / __main__.py
```

### Driver Interface Layer (`core/dil.py`)
`BaseCanDriver` abstracts what BUSMASTER's DIL C API did (`CAN_ListHwInterfaces`, `SelectHwInterface`, `StartHardware`, `SendMsg`, `RegisterClient`, `ManageMsgBuf`, etc.), condensed to a Pythonic interface:

```python
class BaseCanDriver(ABC):
    def list_interfaces() -> list[HwInterface]
    def select_interface(ids) / deselect()
    def configure_channel(cfg: ChannelConfig)   # bitrate, FD data rate, mode
    def start() / stop()
    def send(frame: CanFrame)
    def register_rx_callback(cb)                 # driver thread -> ringbuffer
    def get_status() -> BusStatus
```
Each vendor driver is a self-contained subclass, discovered via a registry so new drivers drop in like BUSMASTER's DLLs — cleanly extensible later (Vector, PEAK, etc.).

## Driver implementation details

### Kvaser (`drivers/kvaser`)
- ctypes bindings to **canlib** (`canlib32.dll` on Windows, `libcanlib.so` on Linux).
- Enumerate via `canGetNumberOfChannels` / `canGetChannelData`; open with `canOpenChannel` (`canOPEN_CAN_FD` flag for FD).
- Bitrate via `canSetBusParams` / `canSetBusParamsFd`; RX loop on a dedicated thread using `canReadWait`; TX via `canWrite`/`canWriteWait`.

### IXXAT (`drivers/ixxat`)
- ctypes bindings to **VCI V4** (`vcinpl.dll` / `vcinpl2.dll` for FD on Windows; ECI/Linux SDK where available).
- Enumerate via device-manager APIs; open controller, set bit timing (arbitration + data phase for FD), attach a message channel; RX via message reader, TX via message writer.
- Note: IXXAT's SDK is strongest on Windows; on Linux availability depends on IXXAT's Linux ECI. I'll build the wrapper against the documented V4 API and gate Linux behind runtime library detection with a clear error if absent.

### Cross-platform strategy
- Library path resolution per-OS; graceful "driver/SDK not found" messaging (like BUSMASTER's "Driver selection failed").
- **Stub driver** always available so the full UI, DBC decoding, logging, and replay are usable and testable without any hardware.

## Data model & DBC
- `cantools` for DBC parsing/encode/decode (mature, pure-Python). Signal watch and interpreted trace built on it. `.dbf` (BUSMASTER's own format) import can come in a later phase; DBC first.

## UI (modernized, PyQt5)
- `QMainWindow` with dockable panels (trace, transmit, signal watch, statistics) — modern equivalent of the MDI layout.
- Trace: `QAbstractTableModel` + `QTableView` for high-throughput virtualized rendering; toggle raw/interpreted, overwrite vs. time-scroll mode, hex/dec, colouring by ID/error.
- Transmit: editable frame list, per-row cyclic interval timers, FD flag/BRS.
- Connection bar: driver dropdown, channel config dialog, connect/disconnect, live bus load/status.
- Threading: driver RX threads push to a thread-safe ring buffer; a Qt signal marshals batches to the GUI thread to keep it responsive at high frame rates.

## Logging & replay
- Logger: ASC / CSV / BLF (via `python-can`/`cantools` where useful) plus a BUSMASTER-style text log for familiarity.
- Replay: read a log, re-emit frames on original relative timing (adjustable speed), either injected into the trace or transmitted on a selected channel.

## Runtime & dependencies
- **Python 3.14** (target/dev version).
- `PyQt5`, `cantools` (DBC), optionally `python-can` (log formats/BLF only — hardware access stays in our own ctypes wrappers per your choice). Vendor SDKs (canlib, VCI) are user-installed system libraries loaded at runtime.
- Compatibility note: on Python 3.14 I'll pin current PyQt5 wheels; if a 3.14 wheel is unavailable on a given platform at build time, I'll document the fallback (build from source or nearest supported interpreter) rather than silently changing the target.

## Build order
1. Scaffold package, `core/types.py`, `BaseCanDriver`, driver registry, stub driver.
2. Main window + trace view + connection bar wired to the stub driver (end-to-end live frames).
3. DBC load + signal decoding + interpreted trace + signal watch.
4. Transmit window (manual + cyclic).
5. Logging + replay.
6. Kvaser driver (canlib ctypes) — verify against stub-equivalent flow.
7. IXXAT driver (VCI ctypes).
8. Packaging notes (`requirements.txt`, run instructions, PyInstaller spec for optional standalone builds).

## Testing
- Unit tests for DBC decode/encode, log round-trip, replay timing, and the driver-manager fan-out using the stub driver (hardware-independent CI).
- Manual hardware validation checklists for Kvaser and IXXAT (loopback + two-node).

## Open assumptions (tell me if any is wrong)
- Target **Python 3.14**; PyQt5 (not PyQt6/PySide6).
- Vendor SDKs are installed on the user's machine; we load them dynamically, we do not bundle them.
- DBC is the priority database format for phase 1 (BUSMASTER `.dbf` import deferred).
