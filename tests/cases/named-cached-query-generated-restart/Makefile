ifeq ($(MAKE_RESTARTS),)
$(file >loaded.mk,VALUE := original)
$(shell touch -t 200001010000 loaded.mk && touch -t 200001020000 seed)
endif
-include optional.mk
include loaded.mk
$(info read=[$(MAKE_RESTARTS)] value=[$(VALUE)])
loaded.mk: seed ; @$(info source=$@)$(file >>seen,$@)/usr/bin/printf "VALUE := new\n" >$@
optional.mk: | loaded.mk ; @$(info peer=$@)$(file >>seen,$@):
.PHONY: all
all: ; @$(info goal=$@)$(file >>seen,$@):
