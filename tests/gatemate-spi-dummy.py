"""Exercise GateMate SPI transmit bytes with a recording JTAG stub."""

from pathlib import Path
import subprocess
import tempfile

source = (Path(__file__).resolve().parents[1] / "src/colognechip.cpp").read_text()
start = source.index("int CologneChip::spi_put(")
end = source.index("int CologneChip::spi_wait(", start)
harness = r"""
#include <algorithm>
#include <cassert>
#include <cstdint>
#include <vector>

struct ConfigBitstreamParser {
    static uint8_t reverseByte(uint8_t value) {
        uint8_t result = 0;
        for (int bit = 0; bit < 8; ++bit)
            result = (result << 1) | ((value >> bit) & 1);
        return result;
    }
};
struct Jtag {
    enum { SHIFT_DR, SELECT_DR_SCAN };
    std::vector<uint8_t> sent;
    void shiftIR(int, int, int) {}
    std::vector<int> get_devices_list() { return {0}; }
    void read_write(const uint8_t *tx, uint8_t *rx, int bits, bool) {
        sent.assign(tx, tx + (bits + 7) / 8);
        if (rx)
            std::fill(rx, rx + sent.size(), 0);
    }
    void shiftDR(const uint8_t *tx, uint8_t *rx, int bits, int) {
        read_write(tx, rx, bits, false);
    }
};
struct CologneChip {
    Jtag *_jtag;
    enum { JTAG_SPI_BYPASS };
    std::vector<uint8_t> _spi_tx_buf;
    std::vector<uint8_t> _spi_rx_buf;
    void resize_spi_buffers(unsigned size) {
        if (_spi_tx_buf.size() < size) {
            _spi_tx_buf.resize(size);
            _spi_rx_buf.resize(size);
        }
    }
    int spi_put(uint8_t, const uint8_t *, uint8_t *, uint32_t);
    int spi_put(const uint8_t *, uint8_t *, uint32_t);
};
"""
checks = r"""
int main() {
    Jtag jtag;
    CologneChip chip{&jtag, {}, {}};
    const uint8_t payload[] = {0xff, 0x01, 0xff, 0xff};
    uint8_t rx[4]{};
    chip.spi_put(0x01, payload, rx, 4);
    assert((jtag.sent == std::vector<uint8_t>{0x80, 0xff, 0x80, 0xff, 0xff, 0}));
    chip.spi_put(0x01, nullptr, rx, 2);
    assert((jtag.sent == std::vector<uint8_t>{0x80, 0, 0, 0}));
    chip.spi_put(payload, nullptr, 2);
    assert((jtag.sent == std::vector<uint8_t>{0xff, 0x80, 0}));
    chip.spi_put(nullptr, rx, 2);
    assert((jtag.sent == std::vector<uint8_t>{0, 0, 0}));
}
"""
with tempfile.TemporaryDirectory() as temp:
    unit = Path(temp) / "dummy.cpp"
    executable = Path(temp) / "dummy.exe"
    unit.write_text(harness + source[start:end] + checks)
    subprocess.run(["c++", "-std=c++17", str(unit), "-o", str(executable)], check=True)
    subprocess.run([str(executable)], cwd=temp, check=True)
