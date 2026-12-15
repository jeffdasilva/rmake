saved: X := snapshot
override undefine X
UPDATE = $(eval work.out: X ?= unused)
X = $(eval saved: CHECK := $$(UPDATE))base
%.out: X += $(file >>unexpected,stale)old-$@
export X
work.out: ; @printf 'child=[%s]\n' "$$X"
