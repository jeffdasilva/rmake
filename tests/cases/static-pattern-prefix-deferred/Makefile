.SECONDEXPANSION:
PATTERN := ././%.out
./seed.out ./tail.out: $(PATTERN): $$(info expanding=[$$@|$$*])$$(addsuffix .src,%) | $$*.h
	@$(info chosen=[$@|$*|$<|$^|$|]):
