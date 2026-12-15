SET = $(eval MAKEOVERRIDES := MARK=outside)$(let MAKEFLAGS,--no-print-directory -- LOCAL=inside,$(eval MAKEFLAGS = --silent))
parent: ; @$(SET)$(info parent=[$(MARK)|$(origin MARK)|$(LOCAL)|$(origin LOCAL)]):
later: ; @$(info later=[$(MARK)|$(LOCAL)]):
