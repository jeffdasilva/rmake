all:
	@printf "before\n"
	-+@$(MAKE) -rR --no-print-directory -f child.mk child >/dev/full
	@printf "after\n"; printf "tail\n" >> seen
