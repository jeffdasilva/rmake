build: 3 := target
read = [$(1)|$(2)|$(3)|$(origin 3)]
set = $(eval build: SAVED := $$(call read,in,two,three))
$(call set,outer,second)
build: ; @$(info saved=$(SAVED)):
