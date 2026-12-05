$(warning named-source)
stage = $(or $(MAKE_RESTARTS),0)
-include gen.mk
$(info read:named restart=$(stage) gen=[$(GEN)] files=[$(MAKEFILE_LIST)])
.PHONY: all force
all: ; $(info goal:restart=$(stage) gen=[$(GEN)])@:
pool/entry.mk: force ; $(info remake:named restart=$(stage))@:
inc/vars.mk: force ; $(info remake:callback restart=$(stage))@:
gen.mk:
	@printf '%s\n' 'GEN := ready' > $@
	@/usr/bin/touch -d @1600000001.123456789 $@
