"""Inject transfer failures and -ETIME in the real SPIFlash code, offline."""
import os
from pathlib import Path
import subprocess
import tempfile

src = Path(__file__).resolve().parents[1] / 'src'
unit = r'''
#include <cassert>
#include <cstring>
#include <stdexcept>
#include "flashInterface.hpp"
#include "spiFlash.hpp"

struct Bus : FlashInterface {
    int fail = -1, timeout = -1, last = -1, pages = 0;
    bool ones = false;
    int spi_put(uint8_t cmd, const uint8_t *, uint8_t *rx, uint32_t len) override {
        last = cmd;
        pages += cmd == 2;
        if (cmd == fail) return -5;
        if (cmd == 0x9f) {
            assert(len == 4);
            const uint8_t id[] = {0x1f, 0x42, 0x16, 0};
            memcpy(rx, id, 4);
            if (ones) memset(rx, 0xff, 4);
        } else if (rx) memset(rx, 0, len);
        return 0;
    }
    int spi_wait(uint8_t, uint8_t, uint8_t, uint32_t, bool) override {
        return last == timeout ? -62 : 0;
    }
};
int main() {
    uint8_t data[512] = {};
    for (int fault : {0x9f, 0xff00, 5, 6, 0x20, 2, -1}) {
        Bus bus;
        bus.ones = fault == 0xff00;
        bus.fail = fault;
        bool failed = false;
        try {
            SPIFlash flash(&bus, false, -1);
            failed = flash.erase_and_prog(0, data, sizeof(data)) != 0;
        } catch (const std::runtime_error &) { failed = true; }
        assert(failed == (fault != -1));
        assert(bus.pages == (fault == -1 ? 2 : fault == 2 ? 1 : 0));
    }
    for (int fault : {6, 0x20, 2}) {
        Bus bus;
        bus.timeout = fault;
        SPIFlash flash(&bus, false, -1);
        assert(flash.erase_and_prog(0, data, sizeof(data)) != 0);
        assert(bus.pages == (fault == 2 ? 1 : 0));
    }
    Bus bus;
    SPIFlash flash(&bus, false, -1);
    bus.fail = 0xd8;
    assert(flash.sectors_erase(0, 65536) != 0);
}
'''
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / 'check.cpp'
    path.write_text(unit)
    exe = path.with_suffix('.exe')
    sources = [src / (name + '.cpp') for name in ('spiFlash', 'flashInterface', 'progressBar', 'display')]
    subprocess.run([os.environ.get('CXX', 'c++'), '-std=c++17', '-I', str(src),
                    str(path), *map(str, sources), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], cwd=tmp, check=True)
