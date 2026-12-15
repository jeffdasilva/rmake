build: 2 := local
read = [$(1)|$(2)|$(origin 2)]
set = $(eval build: SAVED := $$(call read,in))
$(let 2,lexical,$(set))
build: ; @$(info saved=$(SAVED)):
