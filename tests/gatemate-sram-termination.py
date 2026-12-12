"""Compile the production SRAM method with an offline recording JTAG stub."""

import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent

HARNESS = r"""
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <vector>

struct Jtag {
    enum tapState_t { RUN_TEST_IDLE, SELECT_DR_SCAN, SHIFT_DR };
    struct Transfer {
        std::vector<uint8_t> bytes;
        tapState_t end;
    };
    std::vector<Transfer> transfers;
    std::array<int, 1> get_devices_list() { return {}; }
    int get_device_index() { return 0; }
    void set_state(tapState_t, int = 0) {}
    void toggleClk(int, int) {}
    void shiftIR(int, int, tapState_t) {}
    void shiftDR(const uint8_t *data, uint8_t *rx, int bits, tapState_t end) {
        assert(rx == nullptr && bits > 0 && bits % 8 == 0);
        transfers.push_back({{data, data + bits / 8}, end});
    }
};

struct ProgressBar {
    ProgressBar(const char *, int, int, bool) {}
    void display(int) {}
    void done() {}
};

struct CologneChip {
    Jtag *_jtag;
    struct Gpio { void gpio_set(int) {} };
    Gpio *_ftdi_jtag = nullptr;
    int _oen_pin = 0;
    bool _quiet = true;
    static constexpr int JTAG_CONFIGURE = 6;
    void reset() {}
    void waitCfgDone() {}
    void programJTAG_sram(const uint8_t *, int);
};
"""

CHECKS = r"""
int main() {
    for (int length : {0, 1, 1023, 1025, 2047, 2049, 1024, 2048, 3072}) {
        Jtag jtag;
        CologneChip chip{&jtag};
        std::vector<uint8_t> payload(length);
        for (int i = 0; i < length; ++i)
            payload[i] = (i + i / 1024) % 251;

        chip.programJTAG_sram(payload.data(), length);

        assert(jtag.transfers.size() == static_cast<size_t>((length + 1023) / 1024));
        std::vector<uint8_t> transmitted;
        for (size_t i = 0; i < jtag.transfers.size(); ++i) {
            const auto &transfer = jtag.transfers[i];
            const bool last = i + 1 == jtag.transfers.size();
            assert(transfer.end == (last ? Jtag::RUN_TEST_IDLE : Jtag::SHIFT_DR));
            assert(transfer.bytes.size() ==
                   static_cast<size_t>(last ? (length - 1) % 1024 + 1 : 1024));
            transmitted.insert(transmitted.end(), transfer.bytes.begin(), transfer.bytes.end());
        }
        assert(transmitted == payload);
    }
}
"""


def main():
    source = (ROOT / "src" / "colognechip.cpp").read_text()
    start = source.index("void CologneChip::programJTAG_sram(")
    end = source.index("\n}", start) + len("\n}")
    with tempfile.TemporaryDirectory() as directory:
        unit = Path(directory) / "gatemate-sram.cpp"
        executable = Path(directory) / ("gatemate-sram.exe" if os.name == "nt" else "gatemate-sram")
        unit.write_text(HARNESS + source[start:end] + "\n" + CHECKS)
        subprocess.run(
            [os.environ.get("CXX", "c++"), "-std=c++14", str(unit), "-o", str(executable)],
            check=True,
        )
        subprocess.run([str(executable)], check=True, cwd=directory)


if __name__ == "__main__":
    main()
