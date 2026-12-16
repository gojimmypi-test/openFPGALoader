"""Compile both production programming paths with failure-injecting flash stubs."""
import os
from pathlib import Path
import subprocess
import tempfile

source = (Path(__file__).resolve().parents[1] / 'src/colognechip.cpp').read_text()
unit = r'''
#include <cassert>
#include <cstdint>
#include <stdexcept>
#include <string>
struct FlashInterface {
    void gpio_clear(int) {}
    void gpio_set(int) {}
};
struct CologneChip {
    FlashInterface stub, *_spi = &stub;
    int _rstn_pin = 0, _oen_pin = 0, _verbose = 0, cleaned = 0;
    bool _verify = true;
    void reset() {}
    void waitCfgDone() {}
    bool post_flash_access() { ++cleaned; return true; }
    void programSPI_flash(unsigned, const uint8_t *, int, bool);
    void programJTAG_flash(unsigned, const uint8_t *, int, bool);
};
void usleep(int) {}
constexpr int SLEEP_US = 0;
int error, checks;
struct SPIFlash {
    template<class T> SPIFlash(T *, bool, int) {}
    int erase_and_prog(unsigned, const uint8_t *, int) { return error == 1 ? -62 : 0; }
    bool verify(unsigned, const uint8_t *, int) { ++checks; return error != 2; }
};
'''
for mode in ('SPI', 'JTAG'):
    start = source.index('void CologneChip::program' + mode + '_flash(')
    unit += source[start:source.index('\n}', start) + 2] + '\n'
unit += r'''
int main() {
    for (bool jtag : {false, true}) for (bool verify : {false, true})
    for (error = 0; error <= 2; ++error) {
        CologneChip chip;
        chip._verify = verify;
        checks = 0;
        bool failed = false;
        try {
            auto program = jtag ? &CologneChip::programJTAG_flash : &CologneChip::programSPI_flash;
            (chip.*program)(0, nullptr, 1, false);
        } catch (const std::runtime_error &) { failed = true; }
        assert(failed == (error == 1 || (verify && error == 2)));
        assert(checks == (verify && error != 1));
        assert(chip.cleaned == jtag);
    }
}
'''
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / 'test.cpp'
    path.write_text(unit)
    exe = path.with_suffix('.exe')
    subprocess.run([os.environ.get('CXX', 'c++'), '-std=c++14', str(path), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True, cwd=tmp)
