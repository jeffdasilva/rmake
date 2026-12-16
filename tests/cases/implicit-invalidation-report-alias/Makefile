report:
	@report=$$($(MAKE) -rR --no-print-directory -p all) && printf '%s\n' "$$report" | awk '/^# (inputs|inputs\/\.) \(device/ {print $$2, $$(NF-1), $$NF}'
%.one: inputs/copy.none ; @:
a.one:
first: a.one ; @true
all: first ; @$(info $(wildcard inputs/./*)):
