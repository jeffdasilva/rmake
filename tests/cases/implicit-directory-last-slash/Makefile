.SECONDEXPANSION:
%.out: before/% after/fixed $$(ZERO) ; @:
all: ; @:
scan:
	@report=$$($(MAKE) -rR --no-print-directory -p all) && printf '%s\n' "$$report" | awk '/^# before|^%[.]out:/'
