.DEFAULT_GOAL := all
-include generated.mk
generated.mk: broken .WAIT later ; @printf "VALUE := generated\n" >$@; touch -d @1600000003 $@
.INTERMEDIATE: later
broken: ; @false
later: ; @printf ready >$@
all: ; @echo goal
