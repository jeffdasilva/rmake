MAKEOVERRIDES := MARK=public
APPLY = $(eval override MAKEFLAGS = --no-print-directory -- $$(MAKEOVERRIDES))
parent: export WITNESS = $(APPLY)$(MARK)-$(origin MARK)
parent: ; @$(eval ANSWER != printf "%s" "$$$$WITNESS")$(info captured=[$(ANSWER)|$(.SHELLSTATUS)])$(eval MAKEOVERRIDES := MARK=second)printf 'witness=[%s]\n' "$$WITNESS"
later: ; @$(info later=[$(MARK)|$(origin MARK)]):
