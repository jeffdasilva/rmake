MAKEOVERRIDES := MARK=first
STEP = $(eval MAKEFLAGS ?= --silent)$(eval MAKEOVERRIDES := MARK=second)$(eval override MAKEFLAGS = --no-print-directory -- LOCAL=written)$(info step=[$(MARK)|$(origin MARK)|$(LOCAL)])
parent: ; @$(call STEP,arg)$(info parent=[$(MARK)|$(origin MARK)]):
later: ; @$(info later=[$(MARK)|$(origin MARK)]):
