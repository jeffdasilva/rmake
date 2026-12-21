# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
load ./sdk_probe.so
SDK_PREFIX := installed-sdk:
$(info SDK=[$(sdk_echo module)])
$(info LOADED=[$(.LOADED)])

.PHONY: all
all:
	@:
