VPATH := inputs
inputs/scan:
.SECONDEXPANSION:
KEY := scan
report:
	@report=$$($(MAKE) -rR --no-print-directory -p first next) && printf '%s\n' "$$report" | awk '/^(first|next|untouched|scan|inputs\/scan):/'
first: scan ; @:
next: $$(KEY) ; @:
untouched: scan | scan
