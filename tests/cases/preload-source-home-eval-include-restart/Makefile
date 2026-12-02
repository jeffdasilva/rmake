GEN ?=
-include gen.mk
$(info main:restart=$(if $(filter undefined,$(origin MAKE_RESTARTS)),0,$(MAKE_RESTARTS)) mark=[$(PRELOAD_MARK)] gen=[$(GEN)] files=[$(MAKEFILE_LIST)])
.PHONY: all
all: ; $(info goal:restart=$(if $(filter undefined,$(origin MAKE_RESTARTS)),0,$(MAKE_RESTARTS)) mark=[$(PRELOAD_MARK)] gen=[$(GEN)])@:
gen.mk:
	@printf '%s\n' 'GEN := ready' > $@
	@/usr/bin/touch -d @1600000001.123456789 $@
