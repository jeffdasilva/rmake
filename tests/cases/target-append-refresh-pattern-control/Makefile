F = base-$(1)$(eval test.out: F := explicit)
%.out: F += pattern-$(1)
test.out: ; @$(info result=[$(call F,arg)] stored=[$(value F)]):
