# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva

# The recursive recipe must forward the path as a command-line override.
# The child reads the repository's own build rule before this prerequisite.
.PHONY: probe-wire
probe-wire:
	+@python3 ../mixed-wire.py

ifeq ($(MAKELEVEL),0)
unexport RMAKE_INCLUDEDIR
.PHONY: build
build: probe-wire
	+@$(MAKE) -f Makefile -f ../mixed-build.mk build
else
ifneq ($(origin RMAKE_INCLUDEDIR),command line)
$(error child lost the command-line include directory)
endif
build: probe-wire
endif
