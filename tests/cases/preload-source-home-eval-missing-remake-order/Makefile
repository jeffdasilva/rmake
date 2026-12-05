stage = $(or $(MAKE_RESTARTS),0)
$(info read:main restart=$(stage) preload=[$(PRELOAD)] files=[$(MAKEFILE_LIST)])
.PHONY: all force
all: ; $(info goal:restart=$(stage) preload=[$(PRELOAD)])@:
pool/pre.mk:
	$(info remake:preload restart=$(stage))
	@mkdir -p pool
	@printf '%s\n' 'PRELOAD := ready' '$$(info read:preload restart=$$(or $$(MAKE_RESTARTS),0) files=[$$(MAKEFILE_LIST)])' > $@
	@/usr/bin/touch -d @1600000001.123456789 $@
inc/vars.mk: force ; $(info remake:include restart=$(stage))@:
