.PHONY: all setup result.item
all: setup result.item

setup: override VALUE := caller-shadow
setup:
	$(eval %.item: VALUE != $$(file >>seen,body)printf %s deferred)$(info before-goal=[$(file <seen)])@:

result.item:
	$(info value=[$(VALUE)] origin=$(origin VALUE) flavor=$(flavor VALUE))$(info after-goal=[$(file <seen)])@:
