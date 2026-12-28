.DEFAULT_GOAL := all
.PHONY: all
-include generated.mk
.SECONDARY: middle after
generated.mk: broken .WAIT middle .WAIT after ; @printf "READY := yes\n" >$@; touch -d @1600000003 $@
broken: ; @false
middle: ; @$(file >>observed,middle)echo middle
after: ; @$(file >>observed,after)echo after
all: ; @echo goal
