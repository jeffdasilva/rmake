.SECONDEXPANSION:
%.out: first ./ta% $$(ZERO) ; @:
all: ; @:
scan:
	@report=$$($(MAKE) -rR --no-print-directory -p all) && printf '%s\n' "$$report" | awk '/^# first [.] [(]device / {sub(/[(]device [0-9]+, inode [0-9]+[)]/,"(directory)"); print}'
