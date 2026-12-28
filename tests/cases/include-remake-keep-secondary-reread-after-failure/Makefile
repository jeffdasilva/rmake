.DEFAULT_GOAL := all
.PHONY: all
$(info read [$(MAKE_RESTARTS)])
-include generated.mk
include ready.mk
.SECONDARY: later
generated.mk: broken .WAIT later ; @printf "VALUE := generated\n" >$@; touch -d @1600000003 $@
broken: ; @false
later: ; @$(file >>observed,[$(MAKE_RESTARTS)])echo resumed
ready.mk: ; @printf "READY := ready\n" >$@; touch -d @1600000004 $@
all: ; @echo goal $(READY)
