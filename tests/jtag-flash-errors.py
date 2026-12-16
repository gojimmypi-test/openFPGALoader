"""Exercise the real CLI dispatch blocks with a fake flash device."""
import os
from pathlib import Path
import subprocess
import tempfile

source = (Path(__file__).resolve().parents[1] / 'src/main.cpp').read_text()
start = source.index('if (args.bulk_erase_flash && args.bit_file.empty())')
end = source.index('/* protect SPI flash */', start)
dump = source.index('if (args.prg_type == Device::RD_FLASH)', end)
stop = source.index('if (args.reset)', dump)
unit = r'''
#include <cassert>
#include <cstdlib>
#include <stdexcept>
#include <string>
struct Device {
    enum Mode { NONE, RD_FLASH };
    bool ok;
    int calls = 0;
    bool bulk_erase_flash() { ++calls; return ok; }
    bool dumpFlash(int, int) { ++calls; return ok; }
};
struct Args {
    bool bulk_erase_flash;
    std::string bit_file;
    Device::Mode prg_type;
    int file_size, offset = 0;
};
void printError(const std::string &) {}
int dispatch(Args args, Device *fpga) try {
''' + source[start:end] + source[dump:stop] + r'''
    return EXIT_SUCCESS;
} catch (const std::exception &) { return EXIT_FAILURE; }
int main() {
    for (bool ok : {true, false}) {
        Device d{ok};
        assert(dispatch({true, "", Device::NONE, 0}, &d) == (ok ? EXIT_SUCCESS : EXIT_FAILURE));
        assert(d.calls == 1);
        assert(dispatch({false, "", Device::RD_FLASH, 1}, &d) == (ok ? EXIT_SUCCESS : EXIT_FAILURE));
        assert(d.calls == 2);
        assert(dispatch({false, "", Device::RD_FLASH, 0}, &d) == EXIT_FAILURE);
        assert(d.calls == 2);
        assert(dispatch({true, "input", Device::NONE, 0}, &d) == EXIT_SUCCESS);
        assert(d.calls == 2);
    }
}
'''
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'check.cpp'
    path.write_text(unit)
    exe = path.with_suffix('.exe')
    subprocess.run([os.environ.get('CXX', 'c++'), '-std=c++14', str(path), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True, cwd=directory)
