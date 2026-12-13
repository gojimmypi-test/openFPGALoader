"""Exercise the production SPI dump with a fake flash and real files."""

from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "src/spiFlash.cpp").read_text()
start = source.index("bool SPIFlash::dump(")
end = source.index("\n}", start) + 2
harness = r"""
#include <algorithm>
#include <cassert>
#include <climits>
#include <cstdint>
#include <fstream>
#include <iterator>
#include <string>
#include <vector>
#include "flashDumpFile.hpp"

void printInfo(const char *, bool = true) {}
void printSuccess(const char *) {}
void printError(const char *) {}

struct ProgressBar {
    ProgressBar(const char *, int, int, bool) {}
    void display(int) {}
    void done() {}
    void fail() {}
};

struct SPIFlash {
    int _verbose = 0;
    bool _addr_4b_mode = true;
    bool fail_restore = false;
    int fail_at = -1, restored = 0;
    bool exit_4Byte_addr_mode() { return true; }
    bool enter_4Byte_addr_mode() { ++restored; return !fail_restore; }
    int read(int address, uint8_t *data, int length) {
        if (address == fail_at)
            return -1;
        for (int i = 0; i < length; ++i)
            data[i] = static_cast<uint8_t>(address + i);
        return 0;
    }
    bool dump(const std::string &, const int &, const int &, int);
};
"""
checks = r"""
std::string read_file() {
    std::ifstream input("dump.bin", std::ios::binary);
    return {std::istreambuf_iterator<char>(input), {}};
}

int main() {
    SPIFlash flash;
    flash.fail_at = 7;
    std::ofstream("dump.bin") << "previous";
    assert(!flash.dump("dump.bin", 4, 7, 3));
    assert(read_file() == "previous");
    assert(!flash.dump("missing.bin", 4, 7, 3));
    assert(!std::filesystem::exists("missing.bin"));
    assert(flash.restored == 2);

    flash.fail_at = -1;
    flash.fail_restore = true;
    assert(!flash.dump("dump.bin", 4, 7, 3));
    assert(read_file() == "previous");

    flash.fail_restore = false;
    assert(flash.dump("dump.bin", 4, 7, 3));
    assert(read_file() == std::string("\x04\x05\x06\x07\x08\x09\x0a", 7));

    std::filesystem::create_directory("cannot-replace");
    assert(!flash.dump("cannot-replace", 4, 7, 3));
    assert(std::filesystem::is_directory("cannot-replace"));
    assert(!flash.dump("dump.bin", INT_MAX, 2, 3));
    for (const auto &entry : std::filesystem::directory_iterator("."))
        assert(entry.path().filename().string().find(".openfpgaloader-dump-") != 0);
}
"""
with tempfile.TemporaryDirectory() as temp:
    unit = Path(temp) / "flash-dump.cpp"
    executable = Path(temp) / "flash-dump.exe"
    unit.write_text(harness + source[start:end] + checks)
    subprocess.run(
        ["c++", "-std=c++17", "-I", str(root / "src"), str(unit), "-o", str(executable)],
        check=True,
    )
    subprocess.run([str(executable)], cwd=temp, check=True)
