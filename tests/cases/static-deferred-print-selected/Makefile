.SECONDEXPANSION:
seed.out: %.out: $$(addsuffix .src,%)
	@$(info chosen=[$*|$^|$|]):
all: ; @:
scan:
	@report=$$($(MAKE) -rR --no-print-directory -p seed.out) && printf '%s\n' "$$report" | awk '/^seed[.]out:|^tail[.]out:|^chosen=/'
