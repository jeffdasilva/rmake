saved: X := snapshot
override undefine X
UPDATE = $(let X,shadow,$(eval work.out: X ?= unused))
X = $(eval saved: CHECK := $$(UPDATE))base
%.out: X += $(info selected=[$@])old-$@
work.out: ; @$(info first=[$(X)|$(origin X)]):
