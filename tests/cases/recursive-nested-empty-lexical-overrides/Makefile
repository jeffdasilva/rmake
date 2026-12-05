define revise
MAKEOVERRIDES := Y=from-nested
MAKEFLAGS += --no-print-directory
endef
all:
	+@$(let MAKEOVERRIDES,,$(eval $$(eval $$(value revise))))$(info parent overrides=[$(MAKEOVERRIDES)] payload=[$(filter Y=%,$(MAKEFLAGS))])$(MAKE) --no-print-directory -f Child.mk all
