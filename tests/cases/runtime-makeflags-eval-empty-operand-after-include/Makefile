empty :=
space := $(empty) $(empty)
$(file >seen,before)
MAKEFLAGS := BEFORE:=kept -I inc --eval$(space)
include selected.mk
$(file >>seen,after-$(BEFORE)-$(CHOICE))
$(info flags=[$(MAKEFLAGS)] before=[$(BEFORE)] choice=[$(CHOICE)])
all: ; @printf 'goal\n'
