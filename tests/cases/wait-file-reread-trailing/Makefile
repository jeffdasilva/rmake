scan:
	@report=$$($(MAKE) -rR --no-print-directory -p WAIT.out) && printf '%s\n' "$$report" | awk '/^%[.]out:|^WAIT[.]out:/'
%.out: seed ./.WAIT .WAIT tail ; @:
