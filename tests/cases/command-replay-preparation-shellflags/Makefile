par%: MAKEOVERRIDES := MARK=pattern
MAKEOVERRIDES := MARK=public
APPLY = $(eval override MAKEFLAGS = --no-print-directory -- $$(MAKEOVERRIDES))
parent: .SHELLFLAGS = $(APPLY)-c
parent: ; @printf 'env=[%s]\n' "$$MARK"
later: ; @$(info later=[$(MARK)|$(origin MARK)]):
