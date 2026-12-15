.SECONDEXPANSION:
seed.out tail.out: %.out: %.src | %.h $$(ZERO)
	@$(info chosen=[$*|$^|$|]):
all: ; @:
scan:
	@report=$$($(MAKE) -rR --no-print-directory -p seed.out) && printf '%s\n' "$$report" | awk '/^seed[.]out:|^tail[.]out:|^chosen=/'
