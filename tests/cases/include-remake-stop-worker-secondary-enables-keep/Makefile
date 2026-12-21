.DEFAULT_GOAL := all
.PHONY: all
-include generated.mk
.SECONDARY: middle after
generated.mk: middle .WAIT broken .WAIT after ; @printf "READY := yes\n" >$@; touch -d @1600000003 $@
broken: ; @false
middle: ; @$(eval MAKEFLAGS += -k)$(file >>observed,middle)echo middle
after: ; @$(file >>observed,after)echo after
all: ; @echo goal
