# busmaster-py
Python 3.14 and PyQt5 based Busmaster for CAN-bus debugging and logging

A cross-platform reimplementation of the core of
[BUSMASTER](https://github.com/rbei-etas/busmaster) in **Python 3 + PyQt5**.
It runs anywhere Python 3 and PyQt5 are available (Windows, Linux, macOS).

> Target interpreter: **Python 3.14**. The code is compatible with 3.11+.

## Features (Phase 1)

- **Live trace** of CAN / CAN FD traffic — raw and DBC-interpreted views,
  append (time-scroll) and overwrite modes, colouring for Tx / errors.
- **Transmit** window — manual send plus per-row cyclic timers, FD/BRS flags.
- **DBC** database load with live **signal decoding** and a **signal watch**.
- **Logging** to CSV, BUSMASTER text log, Vector ASC (and BLF with
  `python-can`), plus **replay** of recorded logs with original timing.
- **Drivers**: `Simulator` (always available), **Kvaser** (CANlib) and
  **IXXAT** (VCI V4). Vendor drivers are loaded dynamically at runtime.

## Architecture

```text
busmaster_py/
  core/       domain model (CanFrame, ChannelConfig), Driver Interface Layer,
              driver manager + RX ring buffer
  drivers/    kvaser/ (CANlib ctypes), ixxat/ (VCI V4 ctypes), stub/ (simulator)
  database/   DBC parsing + signal decode (cantools)
  logging/    file logger + replay
  ui/         PyQt5 main window, trace, transmit, signal watch, dialogs
  config/     JSON settings (replaces BUSMASTER's .cfx)
```

The **Driver Interface Layer** (`core/dil.py`) mirrors BUSMASTER's DIL C API
(`CAN_ListHwInterfaces`, `CAN_StartHardware`, `CAN_SendMsg`, ...) as a small
Python ABC. New vendor drivers register with the driver manager and drop in the
way BUSMASTER loaded driver DLLs.

## Install & run

```bash
pip install -r requirements.txt
python -m busmaster_py
```

The **Simulator** driver is selected by default so you can explore the whole UI,
DBC decoding, logging and replay with no hardware.

## Hardware drivers

- **Kvaser**: install the Kvaser CANlib SDK/driver. The wrapper loads
  `canlib32.dll` (Windows) or `libcanlib.so` (Linux) at runtime.
- **IXXAT**: install the IXXAT VCI V4 driver package. The wrapper loads
  `vcinpl.dll` / `vcinpl2.dll` (CAN FD) on Windows; Linux support depends on
  IXXAT's ECI package. Drivers whose SDK is absent are hidden automatically.

## Tests

```bash
pip install pytest
pytest
```

Tests cover the frame model, DBC decode, log round-trip, replay timing and the
driver-manager fan-out using the simulator — all hardware-independent.
