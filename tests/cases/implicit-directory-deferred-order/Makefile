.SECONDEXPANSION:
%.out: seed | order ./ta% $$(ZERO) ; @:
scan:
	@report=$$($(MAKE) -rR --no-print-directory -p il.out) && printf '%s\n' "$$report" | awk '/^# seed [|] order [.]|^il[.]out:/'
