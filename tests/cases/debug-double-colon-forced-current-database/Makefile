.PHONY: check
check:
	+@$(MAKE) -rR --no-print-directory -f rules.mk -Bp all > database.txt
	@awk -f select.awk database.txt
	@rm database.txt
