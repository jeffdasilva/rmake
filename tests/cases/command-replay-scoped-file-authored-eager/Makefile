MAKEOVERRIDES := MARK=read
parent: SAVED := $(eval MAKEFLAGS = --no-print-directory -- $$(MAKEOVERRIDES))$(MARK)-$(origin MARK)
parent: ; @$(info saved=[$(SAVED)] current=[$(MARK)|$(origin MARK)]):
