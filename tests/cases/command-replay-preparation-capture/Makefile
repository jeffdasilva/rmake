MAKEOVERRIDES := MARK=public
APPLY = $(eval override MAKEFLAGS = --no-print-directory -- $$(MAKEOVERRIDES))
parent: export WITNESS = $(APPLY)$(MARK)-$(origin MARK)
parent: ; @$(info captured=[$(shell printf '%s' "$$WITNESS")])$(eval MAKEOVERRIDES := MARK=second)printf 'witness=[%s]\n' "$$WITNESS"
later: ; @$(info later=[$(MARK)|$(origin MARK)]):
