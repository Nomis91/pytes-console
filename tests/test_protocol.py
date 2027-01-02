"""Verify the documented Pytes console formats with an in-memory stream."""

import asyncio
import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

SOURCE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "pytes_protocol_under_test",
    SOURCE / "custom_components" / "pytes_console" / "protocol.py",
)
protocol = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = protocol
SPEC.loader.exec_module(protocol)

DONE = b"\r\nCommand completed successfully\r\n$$\r\nPYTES>"
SHORT = (
    b"Power Volt Curr Tempr Tlow Thigh Vlow Vhigh Temp.St Coulomb Time\r\n"
    b"1 52760 -1500 26000 23000 25000 3290 3310 Dischg 75% 2026-01-02 12:00:00"
)


class ConsoleStream:
    """Provide one fragmented response for each expected request."""

    def __init__(self, replies):
        self.reader = asyncio.StreamReader()
        self.replies = list(replies)
        self.requests = []
        self.closed = False

    def write(self, request):
        if request == b"\n":
            self.reader.feed_data(b"PYTES>")
            return
        self.requests.append(request)
        reply = self.replies.pop(0)
        if reply is not None:
            for start in range(0, len(reply), 13):
                asyncio.get_running_loop().call_later(
                    start / 100_000, self.reader.feed_data, reply[start : start + 13]
                )

    async def drain(self):
        pass

    def close(self):
        self.closed = True

    async def wait_closed(self):
        pass


class PytesProtocolTest(unittest.IsolatedAsyncioTestCase):
    async def test_retained_stream_reuses_only_complete_replies(self):
        stream = ConsoleStream([SHORT + DONE, SHORT + DONE, b"broken" + DONE])
        connect = AsyncMock(return_value=(stream.reader, stream))
        reader = protocol.AdaptiveReader(
            "gateway", 4196, protocol.ReadOptions(read_details=False), keep_alive=True
        )
        early = []
        with patch.object(protocol.asyncio, "open_connection", connect):
            snapshot = await reader.read(early.append)
            self.assertEqual(early[0][1]["power"], -79.14)
            self.assertIsNot(early[0][1], snapshot.modules[1])
            await reader.read()
            self.assertTrue(reader.session.reused)
            with self.assertRaises(protocol.ProtocolError):
                await reader.read()
        connect.assert_awaited_once()
        self.assertTrue(stream.closed)
        self.assertIsNone(reader.session.stream)
        self.assertGreater(reader.session.cooldown, 0)

    async def test_learned_limits_and_temporary_basic_read(self):
        reader = protocol.AdaptiveReader("gateway", 4196, protocol.ReadOptions())
        reader.restore({"connect_timeout": 6, "overview_timeout": 0, "detail_timeout": 121})
        self.assertEqual(reader.options.connect_timeout, 6)
        self.assertEqual(reader.options.overview_timeout, 7)
        self.assertEqual(reader.options.detail_timeout, 30)
        stream = ConsoleStream([SHORT + DONE])
        connect = AsyncMock(return_value=(stream.reader, stream))
        with patch.object(protocol.asyncio, "open_connection", connect):
            await reader.read(basic=True)
        self.assertEqual(stream.requests, [b"pwr\n"])
        self.assertTrue(reader.options.read_details)
        self.assertIn("overview_timeout", reader.timings)

    async def read(self, stream, **options):
        connect = AsyncMock(return_value=(stream.reader, stream))
        with patch.object(protocol.asyncio, "open_connection", connect):
            return await protocol.read_battery(
                "gateway", 4196, options=protocol.ReadOptions(**options)
            )

    async def test_short_table_cells_and_detailed_power(self):
        cells = (
            b"Battery Volt Curr Tempr Base State Volt. State Temp. State Coulomb\r\n"
            b"0 3300 -1500 24000 Dischg Normal Normal 77% 76000 mAH\r\n"
            b"15 3301 -1500 25000 Dischg Normal Normal 79% 78000 mAH"
        )
        detail = (
            b"Power 1\r\nVoltage : 52800 mV\r\nSOC Voltage : 0 mV\r\n"
            b"Real Coulomb : 99000 mAH\r\nTotal Coulomb : 360000000 mAS\r\nSOH : 99.5%\r\n"
            b"Total Power In : 3600 AS\r\nDischarge Sec. : 3 s\r\n"
            b"System Fault : 0x200 COMM\r\nDevType : E-BOX-48100R-C"
        )
        stream = ConsoleStream([SHORT + DONE, cells + DONE, detail + DONE])
        with patch.object(protocol.asyncio, "sleep", AsyncMock()) as pause:
            snapshot = await self.read(stream)
        pause.assert_not_awaited()
        values = snapshot.modules[1]
        self.assertFalse(snapshot.details_incomplete)
        self.assertEqual(stream.requests, [b"pwr\n", b"bat 1\n", b"pwr 1\n"])
        self.assertTrue(stream.closed)
        self.assertEqual(values["status"], "Dischg")
        # The later detail reply reports 52.800 V. Keep the common overview
        # timestamp for module comparisons and derived power.
        self.assertEqual(values["voltage"], 52.76)
        self.assertEqual(values["power"], -79.14)
        self.assertEqual(values["temperature"], 26)
        self.assertEqual(values["capacity_nominal"], 100)
        self.assertEqual(values["capacity_actual"], 99)
        self.assertEqual(values["soh"], 99.5)
        self.assertEqual(values["charge_total"], 1)
        self.assertEqual(values["discharge_duration"], 3)
        self.assertNotIn("voltage_soc", values)
        self.assertEqual(values["system_fault"], "0x200 COMM")
        self.assertEqual(values["cell_01_voltage"], 3.3)
        self.assertEqual(values["cell_01_current"], -1.5)
        self.assertEqual(values["cell_01_temperature_status"], "Normal")
        self.assertEqual(values["cell_16_charge_remaining"], 78)

    async def test_extended_table_omits_absent_and_ignores_wrong_module_details(self):
        overview = (
            b"Power Volt Curr Tempr Tlow Thigh Vlow Vhigh Base.St Volt.St Curr.St "
            b"Temp.St Coulomb Time B.V.St B.T.St Barcode DevType\r\n"
            b"1 - - - - - - - Absent - - - - - - - - -\r\n"
            b"2 53120 1000 30000 28000 29000 3311 3320 Charge Normal Normal Normal "
            b"61% 2026-08-01 11:52:31 Normal Normal TEST123 E-BOX-48100R-C"
        )
        rejected = b"Invalid command or fail to execute.\r\n$$\r\nPYTES>"
        stream = ConsoleStream([
            overview + DONE,
            b"\r\n$$\r\nPYTES>" + rejected,
            b"Power 1\r\nVoltage : 53000 mV" + DONE,
        ])
        snapshot = await self.read(stream)
        values = snapshot.modules
        self.assertTrue(snapshot.details_incomplete)
        self.assertEqual(set(values), {2})
        self.assertEqual(values[2]["voltage"], 53.12)
        self.assertEqual(values[2]["serial_number"], "TEST123")
        self.assertEqual(values[2]["battery_voltage_status"], "Normal")
        self.assertEqual(stream.requests, [b"pwr\n", b"bat 2\n", b"pwr 2\n"])

    async def test_timeout_does_not_publish_truncated_overview(self):
        stream = ConsoleStream([SHORT])
        with self.assertRaises(TimeoutError):
            await self.read(stream, overview_timeout=0.05)
        self.assertTrue(stream.closed)

    async def test_registered_module_without_voltage_only_reports_identity(self):
        overview = (
            b"Power Volt Curr Tempr Tlow Thigh Vlow Vhigh Base.St Volt.St Curr.St "
            b"Temp.St Coulomb Time B.V.St B.T.St Barcode DevType\r\n"
            b"1 52815 -2432 20000 17000 18000 3300 3302 Dischg Normal Normal Normal "
            b"30% 2026-12-22 23:08:29 Normal Normal TEST1 E-BOX-48100R-C\r\n"
            b"2 0 0 0 0 0 0 0 Unkown Unkown Unkown Unkown 0% 2000-00-00 00:00:00 "
            b"Normal Normal TEST2 E-BOX-48100R-C"
        )
        stream = ConsoleStream([overview + DONE, DONE, DONE])
        result = (await self.read(stream)).modules
        self.assertEqual(result[1]["voltage"], 52.815)
        self.assertEqual(result[2], {"serial_number": "TEST2", "model": "E-BOX-48100R-C"})
        self.assertEqual(stream.requests, [b"pwr\n", b"bat 1\n", b"pwr 1\n"])

    async def test_optional_timeout_keeps_current_overview_and_stops_queries(self):
        stream = ConsoleStream([SHORT + DONE, None])
        snapshot = await self.read(stream, command_timeout=0.05)
        values = snapshot.modules
        self.assertTrue(snapshot.details_incomplete)
        self.assertEqual(snapshot.timeout, "command_timeout")
        self.assertEqual(values[1]["voltage"], 52.76)
        self.assertNotIn("cell_01_voltage", values[1])
        self.assertEqual(stream.requests, [b"pwr\n", b"bat 1\n"])
        self.assertTrue(stream.closed)

    async def test_disabled_details_keep_the_overview_and_skip_detail_queries(self):
        stream = ConsoleStream([SHORT + DONE])
        snapshot = await self.read(stream, read_details=False)
        self.assertFalse(snapshot.details_incomplete)
        self.assertEqual(snapshot.modules[1]["voltage"], 52.76)
        self.assertEqual(snapshot.modules[1]["power"], -79.14)
        self.assertEqual(stream.requests, [b"pwr\n"])

    async def test_total_detail_budget_keeps_the_overview(self):
        stream = ConsoleStream([SHORT + DONE, None])
        snapshot = await self.read(stream, detail_timeout=0.05)
        self.assertTrue(snapshot.details_incomplete)
        self.assertEqual(snapshot.timeout, "detail_timeout")
        self.assertEqual(snapshot.modules[1]["voltage"], 52.76)
        self.assertEqual(stream.requests, [b"pwr\n", b"bat 1\n"])
        self.assertTrue(stream.closed)

    async def test_adaptive_reader_uses_a_fresh_connection_after_an_overview_timeout(self):
        first = ConsoleStream([None])
        second = ConsoleStream([SHORT + DONE])
        connect = AsyncMock(side_effect=[(first.reader, first), (second.reader, second)])
        options = protocol.ReadOptions(overview_timeout=0.05, read_details=False)
        reader = protocol.AdaptiveReader("gateway", 4196, options)

        with patch.object(protocol.asyncio, "open_connection", connect):
            with self.assertRaises(protocol.ReadTimeout):
                await reader.read()
            self.assertTrue(first.closed)
            self.assertEqual(reader.options.overview_timeout, 0.1)
            self.assertEqual(reader.options.connect_timeout, options.connect_timeout)
            snapshot = await reader.read()

        self.assertEqual(snapshot.modules[1]["voltage"], 52.76)
        self.assertEqual(first.requests, [b"pwr\n"])
        self.assertEqual(second.requests, [b"pwr\n"])

    async def test_adaptive_reader_caps_timeouts_and_reduces_them_after_stable_polls(self):
        options = protocol.ReadOptions(command_timeout=10)
        reader = protocol.AdaptiveReader("gateway", 4196, options)
        partial = protocol.BatterySnapshot({1: {"voltage": 52.76}}, True, "command_timeout")
        complete = protocol.BatterySnapshot(partial.modules, False)
        polls = [partial, *([complete] * protocol.STABLE_POLLS)]

        with patch.object(protocol, "read_battery", AsyncMock(side_effect=polls)):
            self.assertIs(await reader.read(), partial)
            self.assertEqual(reader.options.command_timeout, 15)
            for _ in range(protocol.STABLE_POLLS):
                await reader.read()

        self.assertEqual(reader.options.command_timeout, 12)
        self.assertEqual(reader.options.detail_timeout, options.detail_timeout)

    async def test_no_supported_module_data_is_not_a_valid_connection(self):
        stream = ConsoleStream([b"Other device" + DONE])
        with self.assertRaises(protocol.ProtocolError):
            await self.read(stream)
        self.assertTrue(stream.closed)

    async def test_read_only_command_allowlist(self):
        stream = ConsoleStream([])
        with self.assertRaises(ValueError):
            await protocol._query(stream.reader, stream, "shut")
        with self.assertRaises(ValueError):
            await protocol._query(stream.reader, stream, "pwr", 0)
        self.assertEqual(stream.requests, [])
