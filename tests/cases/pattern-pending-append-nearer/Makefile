saved: X := snapshot
override undefine X
UPDATE = $(eval work.out: X ?= unused)
X = $(eval work.out: X = closer)$(eval saved: CHECK := $$(UPDATE))base
%.out: X += $(info selected=[$@])old-$@
work.out: ; @$(info first=[$(X)] next=[$(X)]):
