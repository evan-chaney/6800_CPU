# Common tasks. Run `make help` for the list.
# CI runs the same commands (.github/workflows/tests.yml).

PYTHON ?= python3

.PHONY: help setup deps test test-sim test-web test-fpga test-bridge rom web clean

help:
	@echo "make setup       build the reference emulator and assembler (needs git, a C compiler, network)"
	@echo "make deps        pip install -r requirements-dev.txt"
	@echo "make test        simulator tests (what most changes need)"
	@echo "make test-web    web page unit tests (needs node)"
	@echo "make test-fpga   FPGA RTL tests (needs iverilog, verilator, cocotb)"
	@echo "make test-bridge ESP32 bridge protocol tests on the PC (needs a C compiler)"
	@echo "make rom         regenerate the microcode and boot ROM images in 6800_microcode_bootrom/u6800/out"
	@echo "make web         build the browser simulator into web/dist"
	@echo "make clean       remove build output (tools/build, web/dist)"

setup:
	tools/setup.sh

deps:
	$(PYTHON) -m pip install -r requirements-dev.txt

test: test-sim

test-sim:
	cd sim && $(PYTHON) -m pytest -o addopts="" -q

test-web:
	node web/term_test.js

test-fpga:
	cd fpga/sim && $(PYTHON) -m pytest -o addopts="" -q

test-bridge:
	$(MAKE) -C cpu6800-bridge/tools/host_test test

rom:
	cd 6800_microcode_bootrom/u6800 && $(PYTHON) ucode_gen.py && $(PYTHON) build_rom.py

web:
	$(PYTHON) web/build.py

clean:
	rm -rf tools/build web/dist
