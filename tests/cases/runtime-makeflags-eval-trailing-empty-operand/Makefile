empty :=
space := $(empty) $(empty)
$(file >seen,before)
MAKEFLAGS := -E$(space)
$(file >>seen,after)
$(info flags=[$(MAKEFLAGS)])
all: ; @printf 'goal\n'
