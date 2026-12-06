.PHONY: all setup result.item
all: setup result.item
setup:
	@$(let VALUE,lexical,$(eval include decl.mk))$(info setup-value=[$(VALUE)] sources=[$(MAKEFILE_LIST)]):
result.item:
	@$(info result=[$(VALUE)] origin=$(origin VALUE) flavor=$(flavor VALUE)):
