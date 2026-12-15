saved: X := snapshot
override undefine X
UPDATE = $(eval work.out: X ?= unused)
X = $(eval saved: CHECK := $$(UPDATE))base
%.out: X += $(file >>unexpected,stale)old-$@
work.out: leaf ; @$(info parent=[$(X)]):
l%: X += inner-$@
leaf: ; @$(info first=[$(X)] next=[$(X)]):
