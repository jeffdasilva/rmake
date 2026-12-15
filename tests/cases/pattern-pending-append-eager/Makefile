saved: X := snapshot
override undefine X
UPDATE = $(eval work.out: X ?= unused)
X = $(eval saved: CHECK := $$(UPDATE))base
%.out: X += $(file >>unexpected,stale)old-$@
work.out:
	@$(eval work.out: RESULT := $$(X))$(info saved=[$(RESULT)] now=[$(X)|$(flavor X)]):
