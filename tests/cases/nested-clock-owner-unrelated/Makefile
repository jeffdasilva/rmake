paths := $(shell mkdir -p src)
VPATH := src
clocks := $(shell touch -d @1600000005 config.h && touch -d @1600000019 settings && touch -d @1600000020 first && touch -d @1600000017 second)
.SECONDARY: common.h config.h
first: OWNER := one
second: OWNER := two
first second: common.h
	@echo compile=$@-$(OWNER)
common.h: config.h
	@echo generate=$@-$(OWNER)
config.h: settings
	@printf '%s\n' '$(if $(filter two,$(OWNER)),33,77)' >$@
	@echo configure=$@-$(OWNER)
