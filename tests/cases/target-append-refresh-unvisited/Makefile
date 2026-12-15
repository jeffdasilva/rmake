F = base-$(1)$(eval later: F = replaced-$$(1))
later: F += old-$(1)
first: ; @$(eval later: SAVED := $$(call F,arg)):
later: ; @$(info result=[$(SAVED)] stored=[$(value F)]):
