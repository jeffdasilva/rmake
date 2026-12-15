VPATH := inputs
GPATH := inputs
inputs/scan:
report:
	@report=$$($(MAKE) -rR --no-print-directory -p left) && printf '%s\n' "$$report" | awk '/^(left|right|untouched):/'
left right: scan ; @:
untouched: scan | scan
