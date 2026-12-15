parent: MAKEOVERRIDES := MARK=destination
SET = $(eval override MAKEFLAGS = --no-print-directory -- $$(MAKEOVERRIDES))
parent: ; @$(eval parent: SAVED := $$(SET)$$(MARK)-$$(origin MARK))$(info saved=[$(SAVED)]):
later: ; @$(info later=[$(MARK)|$(origin MARK)]):
