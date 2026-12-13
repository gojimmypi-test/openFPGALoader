// SPDX-License-Identifier: Apache-2.0
#pragma once

#include <cstdio>
#include <filesystem>
#include <random>
#include <stdexcept>
#include <string>

class FlashDumpFile {
public:
	explicit FlashDumpFile(const std::string &filename) : _destination(filename)
	{
		std::random_device random;
		// Keep the temporary output on the destination filesystem.
		auto directory = _destination.parent_path() /
			(".openfpgaloader-dump-" + std::to_string(random()) + "-" +
			 std::to_string(random()));
		if (!std::filesystem::create_directory(directory))
			throw std::runtime_error("Cannot reserve temporary flash dump directory");
		_directory = std::move(directory);
		try {
#ifndef _WIN32
			std::filesystem::permissions(_directory, std::filesystem::perms::owner_all);
#endif
			_temporary = _directory / "dump";
#ifdef _WIN32
			_file = _wfopen(_temporary.c_str(), L"wb");
#else
			_file = std::fopen(_temporary.c_str(), "wb");
#endif
			if (!_file)
				throw std::runtime_error("Cannot open temporary flash dump");
		} catch (...) {
			cleanup();
			throw;
		}
	}

	FlashDumpFile(const FlashDumpFile &) = delete;
	FlashDumpFile &operator=(const FlashDumpFile &) = delete;

	~FlashDumpFile()
	{
		if (_file)
			std::fclose(_file);
		cleanup();
	}

	bool write(const void *data, size_t length)
	{
		return std::fwrite(data, 1, length, _file) == length;
	}

	bool publish()
	{
		const int result = std::fclose(_file);
		_file = nullptr;
		if (result != 0)
			return false;
		std::error_code error;
		std::filesystem::rename(_temporary, _destination, error);
		return !error;
	}

private:
	void cleanup() noexcept
	{
		std::error_code error;
		if (!_temporary.empty())
			std::filesystem::remove(_temporary, error);
		std::filesystem::remove(_directory, error);
	}

	std::filesystem::path _destination, _directory, _temporary;
	FILE *_file = nullptr;
};
