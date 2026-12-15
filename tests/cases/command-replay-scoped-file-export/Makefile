parent: export WITNESS = $(eval MAKEOVERRIDES := MARK=from-export)$(eval MAKEFLAGS := --silent)$(MARK)-$(origin MARK)
parent: ; @printf 'witness=[%s]\n' "$$WITNESS"
later: ; @$(info later=[$(MARK)|$(origin MARK)]):
