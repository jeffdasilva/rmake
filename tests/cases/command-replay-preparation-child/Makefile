MAKEOVERRIDES := MARK=public
APPLY = $(eval override MAKEFLAGS = --no-print-directory -- $$(MAKEOVERRIDES))
parent: export WITNESS = $(APPLY)$(MARK)-$(origin MARK)
parent: ; @$(MAKE) --no-print-directory child
child: ; @$(info child=[$(WITNESS)|$(MARK)|$(origin MARK)]):
later: ; @$(info later=[$(MARK)|$(origin MARK)]):
