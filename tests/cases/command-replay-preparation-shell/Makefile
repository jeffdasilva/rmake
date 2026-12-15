parent: MAKEOVERRIDES := MARK=recipe
MAKEOVERRIDES := MARK=public
APPLY = $(eval override MAKEFLAGS = --no-print-directory -- $$(MAKEOVERRIDES))
parent: SHELL = $(APPLY)/bin/sh
parent: ; @printf 'env=[%s]\n' "$$MARK"
later: ; @$(info later=[$(MARK)|$(origin MARK)]):
