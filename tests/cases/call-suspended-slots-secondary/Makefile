.SECONDEXPANSION:
read = [$(2)|$(origin 2)|$(3)|$(origin 3)]
set = $(eval build: SAVED := $$(foreach 2,loop,$$(call read,in)))
build: $$(call set,a,b,c)
	@$(info saved=$(SAVED)):
