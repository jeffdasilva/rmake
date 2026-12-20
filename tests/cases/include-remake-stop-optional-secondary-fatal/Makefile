.DEFAULT_GOAL := all
.PHONY: all
-include generated.mk
.SECONDARY: middle after
generated.mk: broken .WAIT middle .WAIT after ; @printf "READY := yes\n" >$@; touch -d @1600000003 $@
broken: ; @false
middle: ; @$(error stopped in deferred input):
after: ; @echo after
all: ; @echo goal
