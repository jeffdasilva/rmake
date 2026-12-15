saved: X := snapshot
override undefine X
UPDATE = $(eval work.out: X ?= unused)
X = $(eval saved: CHECK := $$(UPDATE))base
%.out: X += $(file >>unexpected,stale)old-$@
work.out: leaf ; @$(info parent=[$(X)]):
leaf: ; @$(info child=[$(call X,argument)]):
