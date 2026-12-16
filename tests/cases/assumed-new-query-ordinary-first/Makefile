seed := $(shell touch -d @1600000000 config.h source; touch -d @1600000010 main.o)
.PHONY: FORCE
.SECONDARY: config.h audit
main.o: config.h ordinary audit
	@$(info object):
config.h: FORCE
	@$(info header):
ordinary:
	@$(info ordinary):
audit:
	+@$(MAKE) --no-print-directory -f child.mk check
