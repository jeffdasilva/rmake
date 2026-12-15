build: 2 := local
read = [$(1)|$(2)|$(origin 2)]
template = build: SAVED := $$(call read,in)
$(eval $(call template,outer,second))
build: ; @$(info saved=$(SAVED)):
