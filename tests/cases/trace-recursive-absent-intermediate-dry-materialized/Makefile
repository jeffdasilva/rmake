# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Jeff DaSilva
seed := $(shell touch -d @1600000002 out; touch -d @1600000008 newer)
.INTERMEDIATE: dep
out: dep ; @printf '%s|%s|%s\n' '$@' '$?' '$|' > recipe-seen
dep: newer ; +@printf updated > dep; touch -d @1600000000 dep
