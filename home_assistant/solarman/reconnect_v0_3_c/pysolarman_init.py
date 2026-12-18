import time
import types
import struct
import logging
import asyncio

from functools import wraps
from random import randrange
from logging import getLogger
from multiprocessing import Event

from .umodbus.functions import FUNCTION_CODES
from .umodbus.exceptions import error_code_to_exception_map
from .umodbus.client.serial.redundancy_check import get_crc
from .umodbus.client.serial import rtu
from .umodbus.client import tcp

from ..common import retry, throttle, create_task, format

_LOGGER = getLogger(__name__)
_RECONNECT_LOGGER = getLogger(__name__ + ".reconnect")

PROTOCOL = types.SimpleNamespace()
PROTOCOL.CONTROL_CODE = types.SimpleNamespace()
PROTOCOL.CONTROL_CODE.HANDSHAKE = 0x41
PROTOCOL.CONTROL_CODE.DATA = 0x42
PROTOCOL.CONTROL_CODE.INFO = 0x43
PROTOCOL.CONTROL_CODE.REQUEST = 0x45
PROTOCOL.CONTROL_CODE.HEARTBEAT = 0x47
PROTOCOL.CONTROL_CODE.REPORT = 0x48
PROTOCOL.CONTROL_CODE_SUFFIX = bytes.fromhex("10")
PROTOCOL.CONTROL_CODES = PROTOCOL.CONTROL_CODE.__dict__.values()
PROTOCOL.FRAME_TYPE = bytes.fromhex("02")
PROTOCOL.STATUS = bytes.fromhex("01")
PROTOCOL.PLACEHOLDER1 = bytes.fromhex("00")
PROTOCOL.PLACEHOLDER2 = bytes.fromhex("0000") # sensor type and double crc
PROTOCOL.PLACEHOLDER3 = bytes.fromhex("00000000") # offset time
PROTOCOL.PLACEHOLDER4 = bytes.fromhex("000000000000000000000000") # delivery|poweron|offset time
PROTOCOL.START = bytes.fromhex("A5")
PROTOCOL.END = bytes.fromhex("15")

def log_call(prefix: str):
    def decorator(f):
        @wraps(f)
        async def wrapper(*args, **kwargs):
            _LOGGER.debug(f"[{args[0].host}] {prefix}{f': {format(args[1])}' if len(args) > 1 else ''}")
            return await f(*args, **kwargs)
        return wrapper
    return decorator

def log_return(prefix: str):
    def decorator(f):
        @wraps(f)
        async def wrapper(*args, **kwargs):
            r = await f(*args, **kwargs)
            _LOGGER.debug(f"[{args[0].host}] {prefix}: {format(r)}")
            return r
        return wrapper
    return decorator

class FrameError(Exception):
    """Frame Validation Error"""

class BackoffError(TimeoutError):
    """Cooldown: no network request was attempted."""

class Solarman:
    # SOLARMAN_RECONNECT_V03_C: monotonic per-instance failure cooldown.
    BACKOFF_BASE = 10.0
    BACKOFF_CAP = 60.0
    def __init__(self, host: str, port: int | str, transport: str, serial: int, slave: int, timeout: int):
        self.host = host
        self.port = port
        self.transport = transport
        self.serial = serial
        self.slave = slave
        self.timeout = timeout

        self._keeper: asyncio.Task | None = None
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._semaphore = asyncio.Semaphore(1)
        self._data_queue = asyncio.Queue(maxsize = 1)
        self._data_event = Event()
        self._failure_count = 0
        self._cooldown_until = 0.0

    @staticmethod
    def _get_response_code(code: int) -> int:
        return code - 0x30

    @staticmethod
    def _calculate_checksum(frame: bytes) -> int:
        checksum = 0
        for d in frame:
            checksum += d & 0xFF
        return int(checksum & 0xFF)

    @property
    def serial(self) -> int:
        return self._serial

    @serial.setter
    def serial(self, value: int | bytes) -> None:
        if isinstance(value, int):
            self._serial = value
            self.serial_bytes = struct.pack("<I", value) if value > 0 else PROTOCOL.PLACEHOLDER3
        else:
            self._serial = int.from_bytes(value, "little")
            self.serial_bytes = value

    @property
    def transport(self) -> str:
        return self._transport

    @transport.setter
    def transport(self, value: str) -> None:
        self._transport = value
        if value == "tcp":
            self._get_response = self._parse_adu_from_sol_response
            self._handle_frame = self._handle_protocol_frame
        else:
            self._get_response = self._parse_adu_from_tcp_response if not value.endswith("rtu") else self._parse_adu_from_rtu_response
            self._handle_frame = None

    @property
    def connected(self):
        return self._keeper and not self._keeper.done()

    @property
    def sequence_number(self) -> int:
        self._sequence_number = ((self._sequence_number + 1) & 0xFF) if hasattr(self, "_sequence_number") else randrange(0x01, 0xFF)
        return self._sequence_number

    def _protocol_header(self, length: int, control: int, seq: bytes) -> bytearray:
        return bytearray(PROTOCOL.START
            + struct.pack("<H", length)
            + PROTOCOL.CONTROL_CODE_SUFFIX
            + struct.pack("<B", control)
            + seq
            + self.serial_bytes)

    def _protocol_trailer(self, frame: bytes) -> bytearray:
        return bytearray(struct.pack("<B", self._calculate_checksum(frame[1:])) + PROTOCOL.END)

    def _received_frame_is_valid(self, frame: bytes) -> bool:
        if len(frame) < 6 or not frame.startswith(PROTOCOL.START):
            _LOGGER.debug(f"[{self.host}] PROTOCOL_MISMATCH: {frame.hex(" ")}")
            return False
        if frame[5] != getattr(self, "_sequence_number", None):
            if self._legacy_tcp_candidate(frame):
                _LOGGER.debug(f"[{self.host}] TCP_DETECTED: {frame.hex(" ")}")
                self.transport = "modbus_tcp"
                return True
            _LOGGER.debug(f"[{self.host}] SEQ_MISMATCH: {frame.hex(" ")}")
            return False
        if not frame.endswith(PROTOCOL.END):
            _LOGGER.debug(f"[{self.host}] PROTOCOL_MISMATCH: {frame.hex(" ")}")
            return False
        return True

    def _received_frame_response(self, frame: bytes) -> tuple[bool, bytearray]:
        do_continue = True
        response_frame = None
        if frame[4] != PROTOCOL.CONTROL_CODE.REQUEST and frame[4] in PROTOCOL.CONTROL_CODES:
            do_continue = False
            # Maybe do_continue = True for CONTROL_CODE.DATA|INFO|REPORT and thus process packets in the future?
            control_name = [i for i in PROTOCOL.CONTROL_CODE.__dict__ if PROTOCOL.CONTROL_CODE.__dict__[i] == frame[4]][0]
            _LOGGER.debug(f"[{self.host}] PROTOCOL_{control_name} RECV: {frame.hex(" ")}")
            response_frame = self._protocol_header(10, self._get_response_code(frame[4]), frame[5:7]) + bytearray(PROTOCOL.PLACEHOLDER1 # Frame Type
                + PROTOCOL.STATUS
                + struct.pack("<I", int(time.time()))
                + PROTOCOL.PLACEHOLDER3) # Offset?
            response_frame[5] = (response_frame[5] + 1) & 0xFF
            response_frame += self._protocol_trailer(response_frame)
            _LOGGER.debug(f"[{self.host}] PROTOCOL_{control_name} SENT: {response_frame.hex(" ")}")
        return do_continue, response_frame

    async def _write(self, data: bytes) -> None:
        try:
            self._writer.write(data)
            await self._writer.drain()
        except AttributeError as e:
            raise ConnectionError("Connection is closed") from e
        except OSError as e:
            raise TimeoutError("Peer is unreachable") from e
        except Exception as e:
            raise e

    async def _handle_protocol_frame(self, frame):
        if (do_continue := self._received_frame_is_valid(frame)):
            do_continue, response_frame = self._received_frame_response(frame)
            if response_frame is not None:
                await self._write(response_frame)
        return do_continue

    def _legacy_tcp_candidate(self, frame: bytes) -> bool:
        """Keep the original complete-chunk autodetection signature."""
        if len(frame) <= 6 or not frame.startswith(PROTOCOL.START):
            return False
        if frame[4] != PROTOCOL.CONTROL_CODE.REQUEST or frame[5] == getattr(self, "_sequence_number", None):
            return False
        if frame[5] != len(frame[6:]) or (len(frame) > 9 and frame[8] != len(frame[9:])):
            return False
        v5_length = 13 + int.from_bytes(frame[1:3], "little")
        if (len(frame) >= v5_length and frame[3] == PROTOCOL.CONTROL_CODE_SUFFIX[0]
                and frame[v5_length-1] == PROTOCOL.END[0]
                and frame[v5_length-2] == self._calculate_checksum(frame[1:v5_length-2])):
            return False
        return True

    # SOLARMAN_V5_BUFFER_V01: TCP reads are not message boundaries.
    def _split_v5_frames(self, pending: bytearray):
        """Yield complete frames, keeping incomplete bytes for this connection."""
        while pending:
            if self.transport != "tcp":
                # Preserve native Modbus mode after upstream autodetection.
                frame = bytes(pending)
                pending.clear()
                yield frame
                return
            start = pending.find(PROTOCOL.START)
            if start < 0:
                pending.clear()
                return
            if start:
                del pending[:start]
            if len(pending) < 4:
                return
            if pending[3] != PROTOCOL.CONTROL_CODE_SUFFIX[0]:
                del pending[0]
                continue
            length = int.from_bytes(pending[1:3], "little")
            if length > 4096:
                _LOGGER.debug(f"[{self.host}] V5_BUFFER_INVALID_LENGTH: {length}")
                del pending[0]
                continue
            size = 13 + length
            if len(pending) < size:
                return
            frame = bytes(pending[:size])
            if not frame.endswith(PROTOCOL.END) or frame[-2] != self._calculate_checksum(frame[1:-2]):
                _LOGGER.debug(f"[{self.host}] V5_BUFFER_INVALID_FRAME: length={size}")
                del pending[0]
                continue
            del pending[:size]
            yield frame

    async def _keeper_loop(self) -> None:
        pending = bytearray()
        reader = self._reader
        try:
            while True:
                try:
                    data = await reader.read(1024)
                except ConnectionResetError:
                    _LOGGER.debug(f"[{self.host}] Connection is reset by the peer. Next request will reconnect")
                    break
                if data == b"":
                    _LOGGER.debug(f"[{self.host}] Connection closed. Next request will reconnect")
                    break
                if self.transport == "tcp":
                    # Preserve the upstream special autodetection on an isolated
                    # complete chunk, but prefer a checksum-valid V5 frame.
                    if not pending and self._legacy_tcp_candidate(data):
                        frames = (data,)
                    else:
                        pending.extend(data)
                        frames = self._split_v5_frames(pending)
                else:
                    frames = (data,)
                for frame in frames:
                    if self._handle_frame is not None and not await self._handle_frame(frame):
                        continue
                    if not self._data_event.is_set():
                        _LOGGER.debug(f"[{self.host}] Data received too late")
                        continue
                    if not self._data_queue.empty():
                        _ = self._data_queue.get_nowait()
                    self._data_queue.put_nowait(frame)
                    self._data_event.clear()
        except OSError as exc:
            _RECONNECT_LOGGER.debug("SOLARMAN_RECONNECT keeper error: %s", type(exc).__name__)
        finally:
            # One request owns the semaphore. Keep an already queued valid
            # response; wake it with EOF only if no response was received.
            if self._data_event.is_set() and self._data_queue.empty():
                self._data_queue.put_nowait(None)
                self._data_event.clear()

    # SOLARMAN_RECONNECT_V02: connection lifetime owned by request path.
    @throttle(0.2)
    async def _open_connection(self) -> None:
        started = asyncio.get_running_loop().time()
        try:
            self._reader, self._writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.port), self.timeout)
        except (OSError, TimeoutError) as exc:
            _RECONNECT_LOGGER.debug("SOLARMAN_RECONNECT connect failure %s elapsed=%.3fs",
                          type(exc).__name__, asyncio.get_running_loop().time() - started)
            raise
        self._keeper = create_task(self._keeper_loop())
        _RECONNECT_LOGGER.debug("SOLARMAN_RECONNECT connected elapsed=%.3fs",
                      asyncio.get_running_loop().time() - started)

    async def _close(self) -> None:
        # Detach first. A cancelled old keeper cannot reopen a socket or
        # put a stale response into a new request.
        self._data_event.clear()
        keeper, writer = self._keeper, self._writer
        self._keeper = self._reader = self._writer = None
        if not self._data_queue.empty():
            self._data_queue.get_nowait()
        if keeper is not None:
            keeper.cancel()
        try:
            if writer is not None:
                writer.close()
            if keeper is not None:
                await asyncio.gather(keeper, return_exceptions=True)
            if writer is not None:
                await asyncio.wait_for(writer.wait_closed(), min(1.0, self.timeout))
        except (OSError, TimeoutError):
            if writer is not None:
                writer.transport.abort()
        except asyncio.CancelledError:
            if writer is not None:
                writer.transport.abort()
            raise

    @throttle(0.1)
    @log_call("SENT")
    @log_return("RECV")
    async def _send_receive_frame(self, frame: bytes) -> bytes:
        started = asyncio.get_running_loop().time()
        success = False
        try:
            if not self._writer or not self.connected or self._writer.is_closing():
                await self._close()
                await self._open_connection()
            if not self._data_queue.empty():
                self._data_queue.get_nowait()
            self._data_event.set()
            await self._write(frame)
            response = await asyncio.wait_for(self._data_queue.get(), self.timeout * 3 - 1)
            if response is None:
                raise ConnectionError("Peer closed before response")
            success = True
            return response
        except (OSError, TimeoutError) as exc:
            _RECONNECT_LOGGER.debug("SOLARMAN_RECONNECT request error: %s", type(exc).__name__)
            raise
        finally:
            self._data_event.clear()
            if not success:
                _RECONNECT_LOGGER.debug("SOLARMAN_RECONNECT request failed elapsed=%.3fs",
                              asyncio.get_running_loop().time() - started)
                await self._close()

    async def _parse_adu_from_sol_response(self, code: int, address: int, **kwargs) -> list[int]:
        async def _get_sol_response(frame: bytes) -> bytes:
            request_frame = self._protocol_header(15 + len(frame),
                PROTOCOL.CONTROL_CODE.REQUEST,
                struct.pack("<H", self.sequence_number)
            ) + bytearray(PROTOCOL.FRAME_TYPE
                + PROTOCOL.PLACEHOLDER2 # sensor type
                + PROTOCOL.PLACEHOLDER4 # delivery|poweron|offset time
                + frame)
            return await self._send_receive_frame(request_frame + self._protocol_trailer(request_frame))
        if self.serial_bytes == PROTOCOL.PLACEHOLDER3 and code not in (1, 2, 3, 4):
            raise FrameError("Serial unknown; refusing write until a read identifies the logger")
        req = rtu.function_code_to_function_map[code](self.slave, address, **kwargs)
        res = await _get_sol_response(req)
        if self.serial_bytes == PROTOCOL.PLACEHOLDER3:
            self.serial = res[7:11]
            _LOGGER.debug(f"[{self.host}] SERIAL_SET: {self.serial}")
            res = await _get_sol_response(req)
        if res[4] != self._get_response_code(PROTOCOL.CONTROL_CODE.REQUEST):
            raise FrameError("Invalid control code")
        if res[5] != self._sequence_number:
            raise FrameError("Invalid sequence number")
        if res[11:12] != PROTOCOL.FRAME_TYPE:
            _LOGGER.debug(f"[{self.host}] UNEXPECTED_FRAME_TYPE: {int.from_bytes(res[11:12])}")
        if res[-2] != self._calculate_checksum(res[1:-2]):
            raise FrameError("Invalid checksum")
        res = res[25:-2]
        if len(res) < 5: # Short version of modbus exception (undocumented)
            if len (res) > 0 and (modbusError := error_code_to_exception_map.get(res[0])):
                raise modbusError()
            raise FrameError("Invalid modbus frame")
        if res.endswith(PROTOCOL.PLACEHOLDER2) and get_crc(res[:-4]) == res[-4:-2]: # Double CRC (XXXX0000) correction
            res = res[:-2]
        return rtu.parse_response_adu(res, req)

    async def _parse_adu_from_rtu_response(self, code: int, address: int, **kwargs) -> list[int]:
        req = rtu.function_code_to_function_map[code](self.slave, address, **kwargs)
        return rtu.parse_response_adu(await self._send_receive_frame(req), req)

    async def _parse_adu_from_tcp_response(self, code: int, address: int, **kwargs) -> list[int]:
        req = tcp.function_code_to_function_map[code](self.slave, address, **kwargs)
        res = await self._send_receive_frame(req)
        if 8 <= len(res) <= 10: # Incomplete response correction
            res = res[:5] + b'\x06' + res[6:] + (req[len(res):10] if len(req) > 12 else (b'\x00' * (10 - len(res)))) + b'\x00\x01'
        return tcp.parse_response_adu(res, req)

    async def get_response(self, code: int, address: int, **kwargs) -> list[int]:
        try:
            return await self._get_response(code, address, **kwargs)
        except tuple(error_code_to_exception_map.values()):
            # A Modbus exception is a valid reply, not transport failure.
            raise
        except TimeoutError:
            # Silence is not a malformed frame. Do not retry immediately;
            # the request path has already closed the session.
            raise
        except Exception:
            # Existing retry count (two attempts) for reads only. A write
            # whose response was lost may already have reached the inverter.
            # Do not silently repeat a possibly applied write.
            await self._close()
            if code not in (1, 2, 3, 4):
                raise
            return await self._get_response(code, address, **kwargs)

    @log_return("DATA")
    async def execute(self, code: int, address: int, **kwargs) -> list[int]:
        if code not in FUNCTION_CODES:
            raise Exception(f"Invalid modbus function code {code:02}")

        # Do not mark an operation that merely expires waiting for the lock
        # as a logger failure. Cancellation by the caller is not a failure.
        loop = asyncio.get_running_loop()
        owned = False
        try:
            async with asyncio.timeout(self.timeout * 6):
                async with self._semaphore:
                    owned = True
                    remaining = self._cooldown_until - loop.time()
                    if remaining > 0:
                        raise BackoffError(f"Logger cooldown: {remaining:.1f}s")
                    try:
                        result = await self.get_response(code, address, **kwargs)
                    except tuple(error_code_to_exception_map.values()):
                        self._failure_count = 0
                        self._cooldown_until = 0.0
                        raise
                    self._failure_count = 0
                    self._cooldown_until = 0.0
                    return result
        except BackoffError:
            raise
        except (OSError, TimeoutError):
            if owned:
                self._failure_count = min(self._failure_count + 1, 16)
                delay = min(self.BACKOFF_CAP,
                            self.BACKOFF_BASE * 2 ** (self._failure_count - 1))
                self._cooldown_until = loop.time() + delay
                _RECONNECT_LOGGER.debug("SOLARMAN_RECONNECT cooldown failures=%s delay=%.1fs",
                                        self._failure_count, delay)
            raise

    @log_call("Closing connection")
    async def close(self) -> None:
        async with self._semaphore:
            await self._close()
