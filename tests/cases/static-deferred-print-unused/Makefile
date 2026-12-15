.SECONDEXPANSION:
seed.out: %.out: %.src $$*.h $$(ZERO) ; @:
all: ; @:
scan:
	@report=$$($(MAKE) -rR --no-print-directory -p all) && printf '%s\n' "$$report" | awk '/^seed[.]out:|^tail[.]out:|^chosen=/'
