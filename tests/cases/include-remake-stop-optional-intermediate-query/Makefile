.DEFAULT_GOAL := all
.PHONY: all
-include generated.mk
.INTERMEDIATE: middle after
generated.mk: broken .WAIT middle .WAIT after ; @printf "READY := yes\n" >$@; touch -d @1600000003 $@
broken: ; @false
middle: ; @printf selected >$@
after: ; @printf unexpected >$@
all: ; @echo goal
