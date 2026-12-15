VPATH := inputs
inputs/scan:
report:
	@report=$$($(MAKE) -rR --no-print-directory -p right) && printf '%s\n' "$$report" | awk '/^(left|right|untouched):/'
left right &: scan ; @:
untouched: scan | scan
