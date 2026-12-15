F = root-$(1)$(eval parent: F = updated-$$(1))
WRAP = $(call F,inner-$(1))
parent: F += parent-$(1)
child: F += child-$(1)
parent: child ; @$(info parent=[$(value F)]):
child: ; @$(info result=[$(call WRAP,arg)]):
