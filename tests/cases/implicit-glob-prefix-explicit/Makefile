.SECONDEXPANSION:
assets/%.out: assets/%.? $$(ZERO)
	@$(file >selected,primary $^ | $|)$(info primary=[$@|$*|$<|$^|$+|$?|$|]):
assets/%.out: fallback
	@$(file >selected,alternate $^ | $|)$(info alternate=[$@|$*|$<|$^|$+|$?|$|]):
