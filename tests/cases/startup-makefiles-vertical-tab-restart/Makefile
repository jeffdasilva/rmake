$(info main:restart=$(or $(MAKE_RESTARTS),0) list=[$(MAKEFILE_LIST)] values=[$(BASE)|$(GEN)])
.PHONY: all
all: ; $(info goal=[$(BASE)|$(GEN)])@:
gen.mk:
	@printf '%s\n' 'GEN := ready' > $@
	@/usr/bin/touch -d @1600000001.123456789 $@
