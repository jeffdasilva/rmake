VPATH := inputs
inputs/scan:
report:
	@report=$$($(MAKE) -rR --no-print-directory -p left right) && printf '%s\n' "$$report" | awk '/^(left|right|untouched):/'
left right: scan ; @:
