.DEFAULT_GOAL := all
include generated.mk
generated.mk: broken .WAIT later ; @printf "VALUE := generated\n" >$@; touch -d @1600000003 $@
.SECONDARY: later
broken: ; @false
later: ; @echo resumed
all: ; @echo goal
