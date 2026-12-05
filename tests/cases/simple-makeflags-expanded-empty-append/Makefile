override MAKEFLAGS := -s -- X=from-flags
override MAKEFLAGS += $(info append sees=[$(value MAKEFLAGS)])
include witness.mk
all: ; @:
