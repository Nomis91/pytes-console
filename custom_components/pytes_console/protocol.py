"""Read battery telemetry over a transparent Pytes RS232 console connection."""

import asyncio
import re
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from time import perf_counter
from typing import Literal

Reading = int | float | str
Snapshot = dict[int, dict[str, Reading]]
MAX_MODULES = 16
MAX_REPLY = 32_768
TIMEOUT_LIMITS = {
    "connect_timeout": 15,
    "overview_timeout": 30,
    "command_timeout": 15,
    "detail_timeout": 120,
}
STABLE_POLLS = 10
_timings: ContextVar[dict[str, float] | None] = ContextVar("pytes_times", default=None)


@dataclass(frozen=True)
class ReadOptions:
    """Timing and detail settings for one console poll, in seconds."""

    connect_timeout: float = 3
    overview_timeout: float = 7
    command_timeout: float = 3
    detail_timeout: float = 30
    read_details: bool = True


@dataclass(frozen=True)
class BatterySnapshot:
    """Current module readings and whether any detail queries failed."""

    modules: Snapshot
    details_incomplete: bool
    timeout: str | None = field(default=None, compare=False)


DEFAULT_READ_OPTIONS = ReadOptions()


class ReadTimeout(TimeoutError):
    """A timeout in one specific stage of a console poll."""

    def __init__(self, setting: str) -> None:
        super().__init__(f"Timed out during {setting.removesuffix('_timeout').replace('_', ' ')}")
        self.setting = setting


@asynccontextmanager
async def _read_timeout(seconds: float, setting: str) -> AsyncIterator[None]:
    started = perf_counter()
    try:
        async with asyncio.timeout(seconds):
            yield
        times = _timings.get()
        if times is not None:
            times[setting] = max(times.get(setting, 0), perf_counter() - started)
    except TimeoutError as err:
        if isinstance(err, ReadTimeout):
            raise
        raise ReadTimeout(setting) from err


class ConsoleSession:
    """Keep at most one clean, idle connection per entry."""

    def __init__(self) -> None:
        self.stream: tuple[asyncio.StreamReader, asyncio.StreamWriter] | None = None
        self.cooldown = 0
        self.reused = False

    def close(self) -> None:
        if self.stream:
            self.stream[1].close()
            self.stream = None
        self.reused = False

    def reset(self) -> None:
        self.close()
        self.cooldown = STABLE_POLLS


class AdaptiveReader:
    """Adjust timeouts for one console, starting from the configured values."""

    def __init__(self, host: str, port: int, options: ReadOptions, *, keep_alive: bool = False) -> None:
        self.host = host
        self.port = port
        self.baseline = options
        self.options = options
        self.stable_polls = 0
        self.session = ConsoleSession() if keep_alive else None
        self.timings: dict[str, float] = {}
        self._peaks: dict[str, float] = {}

    def reset(self) -> None:
        if self.session:
            self.session.reset()

    def restore(self, learned: dict) -> None:
        """Only restore bounded values above the user's configured minimum."""
        self.options = replace(self.baseline, **{
            key: learned[key] for key, limit in TIMEOUT_LIMITS.items()
            if type(learned.get(key)) in (int, float)
            and getattr(self.baseline, key) <= learned[key] <= limit
        })

    def _increase_timeout(self, setting: str) -> None:
        current = getattr(self.options, setting)
        if current < TIMEOUT_LIMITS[setting]:
            self.options = replace(
                self.options, **{setting: min(current * 2, TIMEOUT_LIMITS[setting])}
            )

    async def read(
        self, overview: Callable[[Snapshot], None] | None = None, *, basic: bool = False,
    ) -> BatterySnapshot:
        """Poll once, applying learned timeouts to the next connection."""
        options = replace(self.options, read_details=False) if basic else self.options
        self.timings = {}
        token = _timings.set(self.timings)
        try:
            snapshot = await read_battery(
                self.host, self.port, options=options, session=self.session, on_overview=overview,
            )
        except (OSError, ValueError) as err:
            self.reset()
            self.stable_polls = 0
            if isinstance(err, ReadTimeout):
                self._increase_timeout(err.setting)
            raise
        finally:
            _timings.reset(token)

        if snapshot.details_incomplete:
            self.reset()
            self.stable_polls = 0
            if snapshot.timeout is not None:
                self._increase_timeout(snapshot.timeout)
        elif not basic:
            for key, elapsed in self.timings.items():
                self._peaks[key] = max(elapsed, self._peaks.get(key, 0))
            self.stable_polls += 1
            if self.stable_polls == STABLE_POLLS:
                timeouts = {
                    setting: min(TIMEOUT_LIMITS[setting], max(
                        getattr(self.baseline, setting), getattr(self.options, setting) / 1.25,
                        round(self._peaks.get(setting, 0) * 1.5, 2),
                    ))
                    for setting in TIMEOUT_LIMITS
                }
                self.options = replace(self.options, **timeouts)
                self._peaks.clear()
                self.stable_polls = 0
        return snapshot

_COMPLETE = re.compile(rb"(?im)^[ \t]*Command completed successfully[ \t]*\r?$")
_REJECTED = re.compile(
    rb"(?im)^[ \t]*(?:Invalid command|Unknown command|Command failed).*\r?$"
)
_PROMPT = re.compile(rb"(?im)^\s*PYTES(?:_debug)?\s*>[ \t]*$")
_LEADING_FRAME = re.compile(
    rb"(?i)\A(?:[ \t\r\n]+|\$\$(?=\r|\n)|PYTES(?:_debug)?[ \t]*>)*"
)
_VOLT = (1 / 1000, "mV")
_AMP = (1 / 1000, "mA")
_TEMP = (1 / 1000, "mC")
_PERCENT = (1, "%")
_SECONDS = (1, "s")
_COUNT = (1, "")
_STATUS = {"charge", "dischg", "discharge", "idle", "syserror", "sleep", "standby"}
_MISSING = {"-", "--", "n/a", "na", "null", "unknown", "absent"}

_TABLE_FIELDS = {
    "volt": ("voltage", _VOLT),
    "curr": ("current", _AMP),
    "tempr": ("temperature", _TEMP),
    "tlow": ("temperature_min", _TEMP),
    "thigh": ("temperature_max", _TEMP),
    "vlow": ("cell_voltage_min", _VOLT),
    "vhigh": ("cell_voltage_max", _VOLT),
    "base.st": ("status", None),
    "volt.st": ("voltage_status", None),
    "curr.st": ("current_status", None),
    "temp.st": ("temperature_status", None),
    "b.v.st": ("battery_voltage_status", None),
    "b.t.st": ("battery_temperature_status", None),
    "soh": ("soh", _PERCENT),
    "barcode": ("serial_number", None),
    "devtype": ("model", None),
}

_DETAIL_FIELDS = {
    "voltage": ("voltage", _VOLT),
    "soc voltage": ("voltage_soc", _VOLT),
    "current": ("current", _AMP),
    "temperature": ("temperature", _TEMP),
    "coulomb": ("soc", _PERCENT),
    "soh": ("soh", _PERCENT),
    "state of health": ("soh", _PERCENT),
    "total coulomb": ("capacity_nominal", None),
    "real coulomb": ("capacity_actual", None),
    "total power in": ("charge_total", (1 / 3600, "AS")),
    "total power out": ("discharge_total", (1 / 3600, "AS")),
    "max voltage": ("voltage_limit", _VOLT),
    "charge times": ("charge_count", _COUNT),
    "discharge sec.": ("discharge_duration", _SECONDS),
    "basic status": ("status", None),
    "volt status": ("voltage_status", None),
    "current status": ("current_status", None),
    "tmpr. status": ("temperature_status", None),
    "coul. status": ("charge_status", None),
    "bat status": ("battery_status", None),
    "cmos status": ("charge_mos_status", None),
    "dmos status": ("discharge_mos_status", None),
    "heater status": ("heater_status", None),
    "bat events": ("battery_events", None),
    "power events": ("power_events", None),
    "system fault": ("system_fault", None),
    "ex status": ("extended_status", None),
    "work status": ("work_status_code", _COUNT),
    "firm version": ("firmware_version", None),
    "barcode": ("serial_number", None),
    "devtype": ("model", None),
}


class ProtocolError(ValueError):
    """A console reply was missing, incomplete, or not recognized."""


def _number(raw: str, scale: float, unit: str) -> float | int | None:
    # Table rows imply the units for millivolt, milliamp and millicelsius columns.
    decimal = r"(?:\.\d{1,6})?" if unit == "%" else ""
    match = re.fullmatch(rf"([+-]?\d{{1,16}}{decimal})\s*([a-zA-Z%]*)", raw)
    if not match or (match[2] and match[2].casefold() != unit.casefold()):
        return None
    value = float(match[1]) if "." in match[1] else int(match[1])
    if unit == "%" and not 0 <= value <= 100:
        return None
    if unit == "mV" and value <= 0:
        return None
    if unit == "mC" and not -100_000 <= value <= 200_000:
        return None
    return value if scale == 1 else round(value * scale, 6)


def _capacity(raw: str) -> float | int | None:
    """Pytes reports capacity as either mAh or milliampere-seconds."""
    for scale, unit in ((0.001, "mAH"), (1 / 3_600_000, "mAS")):
        if raw.lower().endswith(unit.lower()):
            return _number(raw, scale, unit)
    return None


def _store(
    fields: dict[str, Reading],
    key: str,
    raw: str,
    numeric: tuple[float, str] | None,
) -> None:
    if raw.lower() in _MISSING:
        return
    value = _number(raw, *numeric) if numeric else raw
    if value is not None and (
        not isinstance(value, str) or (len(value) <= 255 and value.isprintable())
    ):
        fields[key] = value


def _read_row(columns: list[str], raw: list[str]) -> dict[str, Reading]:
    fields: dict[str, Reading] = {}
    tokens = iter(raw)
    for column in columns:
        value = next(tokens, "")
        if not value:
            break
        if column == "time":
            # Timestamp spans two values on active rows, and one dash on absent rows.
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                next(tokens, None)
            continue
        if column == "coulomb":
            _store(fields, "soc", value, _PERCENT)
            if re.fullmatch(r"\d+", raw[-2]) and raw[-1].lower() == "mah":
                _store(fields, "charge_remaining", raw[-2], (0.001, "mAH"))
            continue
        if column in _TABLE_FIELDS:
            key, numeric = _TABLE_FIELDS[column]
            # The short pwr header labels the basic operating-state column Temp.St.
            if column == "temp.st" and "base.st" not in columns and value.lower() in _STATUS:
                key = "status"
            _store(fields, key, value, numeric)
    return fields


def _parse_table(reply: str, heading: str) -> Snapshot:
    columns: list[str] = []
    result: Snapshot = {}
    for line in reply.splitlines():
        line = line.strip()
        if re.match(rf"^{heading}\s+Volt\s", line, re.IGNORECASE):
            line = re.sub(r"\b(Base|Volt\.|Curr\.|Temp\.)\s+State\b",
                          lambda part: part[1].rstrip(".") + ".St", line, flags=re.IGNORECASE)
            columns = line.lower().split()[1:]
            continue
        if not columns:
            continue
        match = re.match(r"^(\d{1,2})\s+(.+)$", line)
        if not match:
            continue
        index = int(match[1])
        first = 1 if heading == "Power" else 0
        if not first <= index < first + MAX_MODULES:
            continue
        fields = _read_row(columns, match[2].split())
        if "voltage" in fields:
            result[index] = fields
        elif heading == "Power" and "serial_number" in fields:
            # The master can list a registered module before it has any live data.
            result[index] = {
                key: fields[key] for key in ("serial_number", "model") if key in fields
            }
    return result


def _parse_detail(reply: str, module: int) -> dict[str, Reading]:
    if not re.search(rf"(?im)^\s*Power\s+{module}\s*$", reply):
        return {}
    fields: dict[str, Reading] = {}
    for line in reply.splitlines():
        label, separator, raw = line.strip().partition(":")
        entry = _DETAIL_FIELDS.get(label.strip().lower())
        raw = raw.strip()
        if not separator or entry is None or not raw:
            continue
        key, numeric = entry
        if key in {"capacity_nominal", "capacity_actual"}:
            capacity = _capacity(raw)
            if capacity is not None:
                fields[key] = capacity
            continue
        _store(fields, key, raw, numeric)
    return fields


async def _query(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    operation: Literal["pwr", "bat"],
    module: int | None = None,
    *,
    timeout: float = DEFAULT_READ_OPTIONS.command_timeout,
) -> str:
    """Send only documented, read-only commands prepared by this client."""
    if operation not in {"pwr", "bat"} or (
        module is None and operation != "pwr"
    ) or (module is not None and not 1 <= module <= MAX_MODULES):
        raise ValueError("Invalid Pytes read operation")
    command = operation if module is None else f"{operation} {module}"
    reply = bytearray()
    setting = "overview_timeout" if module is None else "command_timeout"
    async with _read_timeout(timeout, setting):
        writer.write(command.encode("ascii") + b"\n")
        await writer.drain()
        while chunk := await reader.read(4096):
            reply.extend(chunk)
            if len(reply) > MAX_REPLY:
                raise ProtocolError("Pytes response exceeded the size limit")
            # A previous command may have returned before its prompt arrived.
            body = reply[_LEADING_FRAME.match(reply).end():]
            if _REJECTED.search(body):
                return ""
            if _COMPLETE.search(body):
                return body.decode("ascii", errors="replace")
            # Some firmware ends table output at the next console prompt.
            prompt = _PROMPT.search(body)
            if prompt:
                table = body[:prompt.start()]
                if b"\n" in table.strip() and re.search(
                    rb"(?im)^\s*(?:Power|Battery)\s+(?:Volt|\d)", table
                ):
                    return table.decode("ascii", errors="replace")
    raise ProtocolError("Pytes closed the connection before completing its reply")


async def read_battery(
    host: str, port: int, *, options: ReadOptions = DEFAULT_READ_OPTIONS,
    session: ConsoleSession | None = None,
    on_overview: Callable[[Snapshot], None] | None = None,
) -> BatterySnapshot:
    """Poll one battery stack, retaining only readings from completed replies."""
    if session and session.stream and session.stream[0].at_eof():
        session.reset()
    if session and session.stream:
        reader, writer = session.stream
        session.stream = None
        session.reused = True
    else:
        if session:
            session.reused = False
        async with _read_timeout(options.connect_timeout, "connect_timeout"):
            reader, writer = await asyncio.open_connection(host, port)
    keep = False
    try:
        # A TCP reconnect leaves the physical console's input buffer intact.
        # Flush its line and discard the resulting prompt before starting a poll.
        async with _read_timeout(options.command_timeout, "command_timeout"):
            writer.write(b"\n")
            await writer.drain()
        with suppress(TimeoutError):
            async with asyncio.timeout(0.5):
                greeting = bytearray()
                while chunk := await reader.read(4096):
                    greeting.extend(chunk)
                    if len(greeting) > MAX_REPLY:
                        raise ProtocolError("Pytes greeting exceeded the size limit")
                    if _PROMPT.search(greeting):
                        break
        if session and session.reused and not _PROMPT.search(greeting):
            raise ProtocolError("No console prompt on retained connection")
        overview = await _query(reader, writer, "pwr", timeout=options.overview_timeout)
        modules = _parse_table(overview, "Power")
        if not any("voltage" in fields for fields in modules.values()):
            raise ProtocolError("The Pytes console returned no valid module readings")
        if on_overview:
            early = {index: fields.copy() for index, fields in modules.items()}
            _add_power(early)
            on_overview(early)
        details_incomplete = False
        timeout = None
        if options.read_details:
            try:
                details_incomplete = await _read_details(reader, writer, modules, options, overview)
            except ReadTimeout as err:
                details_incomplete = True
                timeout = err.setting
            except (OSError, ProtocolError):
                details_incomplete = True
        _add_power(modules)
        if session and not details_incomplete:
            if session.cooldown:
                session.cooldown -= 1
            else:
                session.stream = (reader, writer)
                keep = True
        return BatterySnapshot(modules, details_incomplete, timeout)
    finally:
        if not keep:
            writer.close()
            with suppress(OSError):
                async with asyncio.timeout(DEFAULT_READ_OPTIONS.connect_timeout):
                    await writer.wait_closed()


def _add_power(modules: Snapshot) -> None:
    for fields in modules.values():
        if "voltage" in fields and "current" in fields:
            fields["power"] = round(fields["voltage"] * fields["current"], 3)


async def _read_details(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    modules: Snapshot,
    options: ReadOptions,
    previous_reply: str,
) -> bool:
    """Add detail readings and report whether any detail queries failed."""
    incomplete = False
    # On a timeout let the caller close the connection before another command.
    async with _read_timeout(options.detail_timeout, "detail_timeout"):
        for module, fields in modules.items():
            if "voltage" not in fields:
                continue
            if not _PROMPT.search(previous_reply.encode("ascii", errors="replace")):
                await asyncio.sleep(0.1)
            reply = await _query(
                reader, writer, "bat", module, timeout=options.command_timeout
            )
            cells = _parse_table(reply, "Battery")
            for cell, values in cells.items():
                fields.update({
                    f"cell_{cell + 1:02}_{key}": value
                    for key, value in values.items()
                })
            if not _PROMPT.search(reply.encode("ascii", errors="replace")):
                await asyncio.sleep(0.1)
            reply = await _query(
                reader, writer, "pwr", module, timeout=options.command_timeout
            )
            detail = _parse_detail(reply, module)
            previous_reply = reply
            # Keep the stack-wide overview coherent across sequential detail reads.
            for key, value in detail.items():
                fields.setdefault(key, value)
            if not cells or not detail:
                incomplete = True
    return incomplete
