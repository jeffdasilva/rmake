MAKEOVERRIDES := MARK=first
STEP = $(eval MAKEFLAGS ?= --silent)$(eval MAKEOVERRIDES := MARK=second)$(eval override MAKEFLAGS = --no-print-directory -- LOCAL=written)$(info step=[$(MARK)|$(origin MARK)|$(LOCAL)])
parent: ; @$(let MAKEOVERRIDES,MARK=lexical,$(STEP))$(info parent=[$(MARK)|$(origin MARK)]):
later: ; @$(info later=[$(MARK)|$(origin MARK)]):
