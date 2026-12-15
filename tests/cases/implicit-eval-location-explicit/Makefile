.SECONDEXPANSION:
LEAF = $(eval X := generated)
OUTER = $(LEAF)
caller: $$(OUTER)
	@:
scan:
	@report=$$($(MAKE) -rR --no-print-directory -p caller) && printf '%s\n' "$$report" | awk '/^X := / { print previous; print "[" $$0 "]" } { previous = $$0 }'
