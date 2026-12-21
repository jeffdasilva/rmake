.PHONY: check
check:
	+@status=0; $(MAKE) -rR --no-print-directory -k -p -f rules.mk all > database.txt 2> errors.txt || status=$$?; \
	  printf 'child status=%s\n' "$$status"; awk -f select.awk database.txt; rc=$$?; \
	  cat errors.txt >&2; rm database.txt errors.txt; test "$$rc" = 0 && test "$$status" = 2
	@test "$$(stat -c %Y all)" = 1600000008 && test "$$(cat all)" = 'new owner' && test ! -e tail-seen
