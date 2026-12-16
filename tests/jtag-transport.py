"""Run production JTAG and FTDI error paths with offline transport stubs."""

import argparse
from pathlib import Path
import socket
import subprocess
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]

HARNESS = r"""
#include <cassert>
#include <chrono>
#include <thread>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <stdexcept>
#include <string>
#include <vector>

#define display(...) ((void)0)
constexpr int SEND_IMMEDIATE = 0x87;
void printError(const std::string &) {}
const char *ftdi_get_error_string(void *) { return "injected transport error"; }

int write_result = -1;
std::vector<int> reads;
int ftdi_write_data(void *, const uint8_t *, int length) {
    return write_result == -2 ? length : write_result;
}
int ftdi_read_data(void *, uint8_t *, int) {
    if (reads.empty()) {
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
        return 0;
    }
    int result = reads.front();
    reads.erase(reads.begin());
    return result;
}
struct FTDIpp_MPSSE {
    struct Context { int usb_read_timeout = 50; } context;
    Context *_ftdi = &context;
    uint8_t _buffer[8]{};
    int _num = 4;
    int mpsse_store(int) { ++_num; return 0; }
    int mpsse_write();
    int mpsse_read(uint8_t *, int);
};

struct Backend {
    int tms = 0, tdi = 0, clocks = 0, drain = 0;
    int tdi_calls = 0;
    int writeTMS(const uint8_t *, int, bool, uint8_t) { return tms; }
    int writeTDI(const uint8_t *, uint8_t *, int, bool) { ++tdi_calls; return tdi; }
    int toggleClk(uint8_t, uint8_t, int) { return clocks; }
    int flush() { return drain; }
    int finish() { return drain; }
};

struct Jtag {
    enum { TEST_LOGIC_RESET, SHIFT_DR, EXIT1_DR, EXIT1_IR };
    Backend *_jtag;
    uint8_t _tms_buffer[4]{};
    size_t _tms_buffer_size = sizeof(_tms_buffer);
    int _num_tms = 0;
    uint8_t _curr_tdi = 0;
    int _state = SHIFT_DR;
    void setTMS(int) {}
    int flushTMS(bool = false);
    void flush();
    void finish();
    void go_test_logic_reset();
    int read_write(const uint8_t *, uint8_t *, int, char);
    void toggleClk(int, uint8_t);
};

template <typename F>
void fails(F callback) {
    try {
        callback();
    } catch (const std::runtime_error &) {
        return;
    }
    assert(false && "expected a transport failure");
}
"""

CHECKS = r"""
int main() {
    FTDIpp_MPSSE ftdi;
    write_result = 2;
    assert(ftdi.mpsse_write() < 0);
    assert(ftdi._num == 0 && ftdi.mpsse_write() == 0);
    uint8_t rx[4]{};
    write_result = -2;
    reads = {0, 2, 0, 2};
    assert(ftdi.mpsse_read(rx, 4) == 4);
    reads = {0, 0, 0, 0, 0, 0, 0, 4};
    assert(ftdi.mpsse_read(rx, 4) == 4);
    reads = {2, 0, 0, 0};
    assert(ftdi.mpsse_read(rx, 4) < 0);
    reads = {};
    assert(ftdi.mpsse_read(rx, 4) < 0);
    reads = {-1};
    assert(ftdi.mpsse_read(rx, 4) < 0);

    Backend backend;
    Jtag jtag{&backend};
    jtag._num_tms = 4;
    backend.tms = 2;
    fails([&] { jtag.read_write(nullptr, rx, 8, true); });
    assert(backend.tdi_calls == 0);
    backend.tdi = -1;
    fails([&] { jtag.read_write(nullptr, rx, 8, true); });
    assert(jtag._state == Jtag::SHIFT_DR);
    backend.tdi = 4;
    fails([&] { jtag.read_write(nullptr, rx, 8, true); });
    backend.tdi = 8;
    assert(jtag.read_write(nullptr, rx, 8, true) == 0);
    assert(jtag._state == Jtag::EXIT1_DR);
    backend.clocks = -1;
    fails([&] { jtag.toggleClk(10, 0); });
    backend.drain = -1;
    fails([&] { jtag.flush(); });
    fails([&] { jtag.finish(); });
}
"""


def check_cli(binary, disconnect):
    """Use a loopback socket as a fake cable. No probe or FPGA is involved."""
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(5)

        def serve():
            with listener.accept()[0] as peer:
                peer.settimeout(5)
                while chunk := peer.recv(4096):
                    if b"R" in chunk:
                        if disconnect:
                            peer.shutdown(socket.SHUT_WR)
                            return
                        peer.sendall(b"1" * chunk.count(b"R"))
                    if b"Q" in chunk:
                        return

        worker = threading.Thread(target=serve, daemon=True)
        worker.start()
        result = subprocess.run(
            [str(binary.resolve()), "--cable", "remote-bitbang", "--ip", "127.0.0.1",
             "--port", str(listener.getsockname()[1]), "--detect"],
            capture_output=True, text=True, timeout=10,
        )
        worker.join(5)
        assert result.returncode == (1 if disconnect else 0), result
        if disconnect:
            assert "JTAG TDI transfer failed" in result.stdout + result.stderr, result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", type=Path)
    args = parser.parse_args()
    jtag = (ROOT / "src/jtag.cpp").read_text()
    mpsse = (ROOT / "src/ftdipp_mpsse.cpp").read_text()
    jtag = jtag[jtag.index("int Jtag::flushTMS("):jtag.index("int Jtag::shiftDR(")]
    mpsse_start = mpsse.index("int FTDIpp_MPSSE::mpsse_write(")
    mpsse_end = mpsse.index("\n}\n", mpsse.index("int FTDIpp_MPSSE::mpsse_read(")) + 2
    with tempfile.TemporaryDirectory() as temp:
        unit = Path(temp) / "transport.cpp"
        executable = Path(temp) / "transport.exe"
        unit.write_text(HARNESS + jtag + mpsse[mpsse_start:mpsse_end] + CHECKS)
        subprocess.run(["c++", "-std=c++17", str(unit), "-o", str(executable)], check=True)
        subprocess.run([str(executable)], cwd=temp, check=True, timeout=10)
    if args.binary:
        check_cli(args.binary, disconnect=False)
        check_cli(args.binary, disconnect=True)


if __name__ == "__main__":
    main()
