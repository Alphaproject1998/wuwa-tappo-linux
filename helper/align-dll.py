#!/usr/bin/env python3
import struct
import sys

ALIGNMENT = 0x10000
PT_LOAD = 1


def main():
	if len(sys.argv) != 2:
		sys.exit('usage: align-dll.py LIBRARY')
	with open(sys.argv[1], 'r+b') as library:
		data = bytearray(library.read())
		if data[:4] != b'\x7fELF' or data[4] != 2:
			sys.exit(f'{sys.argv[1]} isn\'t a 64-bit ELF file')
		header_offset, = struct.unpack_from('<Q', data, 0x20)
		entry_size, entry_count = struct.unpack_from('<HH', data, 0x36)
		# Wine rounds a .so library's module handle up to 64 KB from where glibc loaded it, and a hook passes its procedure as an offset from that handle.
		# Loaded on a 64 KB boundary, the offset is the same in every process.
		# winegcc's own 4 KB page flag wins over any given to it, but glibc aligns a library to its largest segment alignment.
		aligned = 0
		for index in range(entry_count):
			entry = header_offset + index * entry_size
			kind, = struct.unpack_from('<I', data, entry)
			offset, address = struct.unpack_from('<QQ', data, entry + 8)
			if kind == PT_LOAD and (address - offset) % ALIGNMENT == 0:
				struct.pack_into('<Q', data, entry + 0x30, ALIGNMENT)
				aligned += 1
		if not aligned:
			sys.exit(f'{sys.argv[1]} has no segment that can load on a 64 KB boundary')
		library.seek(0)
		library.write(data)


main()
