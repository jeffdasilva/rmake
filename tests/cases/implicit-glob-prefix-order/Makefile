.SECONDEXPANSION:
%.out: seed | %.[ch] $$(ZERO)
	@$(file >selected,primary $^ | $|)$(info primary=[$@|$*|$<|$^|$+|$?|$|]):
%.out: fallback
	@$(file >selected,alternate $^ | $|)$(info alternate=[$@|$*|$<|$^|$+|$?|$|]):
