ifdef .VARIABLES
$(info builtin=defined)
else
$(info builtin=empty)
endif
RAW = $(info unexpected-expansion)
ifdef RAW
$(info raw=defined)
endif
undefine .VARIABLES
.VARIABLES =
ifndef .VARIABLES
$(info ordinary=empty)
endif
all: ; @:
