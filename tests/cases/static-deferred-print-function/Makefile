.SECONDEXPANSION:
seed.out: %.out: $$(addsuffix .src,%) ; @:
all: ; @:
scan:
	@report=$$($(MAKE) -rR --no-print-directory -p all) && printf '%s\n' "$$report" | awk '/^seed[.]out:|^tail[.]out:|^chosen=/'
