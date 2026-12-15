saved: X := snapshot
override undefine X
UPDATE = $(eval work.out: X ?= unused)
X = $(eval saved: CHECK := $$(UPDATE))base
%.out: X += $(file >>unexpected,stale)old-$@
work.out:
	@$(info first=[$(X)|$(value X)|$(origin X)]):
	@$(info next=[$(X)]):
