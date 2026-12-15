build: 2 := local
build: 3 := third
read = [$(1)|$(2)|$(origin 2)|$(flavor 2)|$(3)]
set = $(eval build: SAVED := $$(2)$$(call read,in)$$(2))$(info outer=[$(2)])
build: ; @$(call set,first,second)$(info saved=[$(SAVED)] reset=$(call read,alone)):
