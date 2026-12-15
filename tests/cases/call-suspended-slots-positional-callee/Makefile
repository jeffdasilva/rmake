build: 2 := local
set = $(eval build: SAVED := before-$$(call 2,inner)-after)
$(call set,first,second)
build: ; @$(info saved=[$(SAVED)]):
