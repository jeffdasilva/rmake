.SECONDEXPANSION:
seed.out: seed
define rule
seed.out: ./%.out: $$(info expanding=[$$*|$$<|$$^])%.src
	@$(info chosen=[$@|$*|$<|$^|$|]):
endef
$(eval $(value rule))
