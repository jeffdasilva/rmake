all:
	@printf "before\n"
	+@$(MAKE) -rR --no-print-directory -f child.mk child 1<read-only
	@printf "after\n"; printf "tail\n" >> seen
