parent: MAKEOVERRIDES := MARK=recipe
SET = $(eval MAKEFLAGS = --no-print-directory -- $$(MAKEOVERRIDES))
parent: ; @$(call SET,item)$(info parent=[$(MARK)|$(origin MARK)]):
later: ; @$(info later=[$(MARK)|$(origin MARK)]):
