ifeq ($(MAKE_RESTARTS),)
$(file >loaded.mk,VALUE := original)
$(shell touch -t 200001010000 loaded.mk && touch -t 200001020000 seed)
endif
include loaded.mk
-include optional.mk
$(info read=[$(MAKE_RESTARTS)] value=[$(VALUE)])
loaded.mk: seed ; @$(info source=$@)$(file >>seen,$@):
optional.mk: bridge ; @$(info peer=$@)$(file >>seen,$@):
bridge: | loaded.mk ; @$(info bridge=$@):
.PHONY: all
all: ; @$(info goal=$@)$(file >>seen,$@):
