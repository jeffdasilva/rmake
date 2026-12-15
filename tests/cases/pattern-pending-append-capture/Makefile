saved: X := snapshot
override undefine X
UPDATE = $(eval work.out: X ?= unused)
X = $(eval saved: CHECK := $$(UPDATE))base
%.out: X += $(file >>unexpected,stale)old-$@
work.out: export ANSWER = $(X)
work.out:
	@$(info capture=[$(shell printf '%s' "$$ANSWER")])$(info now=[$(X)]):
