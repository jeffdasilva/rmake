.PHONY: check
check:
	+@status=0; $(MAKE) -rR --no-print-directory -p -j2 --jobserver-style=pipe -f rules.mk all > database.txt 2> errors.txt || status=$$?; printf 'child status=%s\n' "$$status"; awk -f select.awk database.txt; rc=$$?; cat errors.txt >&2; rm database.txt errors.txt; test "$$rc" = 0 && test "$$status" = 2
