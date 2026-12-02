all: export A = $(info A)$(eval export)a
all: export B = $(info B)b
all: C = $(info C)$(file >>journal,C)c
all: ; @$(info shell=[$(shell printf '%s' "$$C")]):
