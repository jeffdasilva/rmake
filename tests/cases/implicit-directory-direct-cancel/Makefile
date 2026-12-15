%.out: archive/%.src
all: ; @:
scan:
	@report=$$($(MAKE) -rR --no-print-directory -p all) && printf '%s\n' "$$report" | awk '/^# archive:|^%[.]out:/'
