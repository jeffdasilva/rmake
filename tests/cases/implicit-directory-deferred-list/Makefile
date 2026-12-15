.SECONDEXPANSION:
%.out: seed ./.% $$(ZERO) tail ; @:
scan:
	@report=$$($(MAKE) -rR --no-print-directory -p WAIT.out) && printf '%s\n' "$$report" | awk '/^# seed [.]:|^WAIT[.]out:/'
