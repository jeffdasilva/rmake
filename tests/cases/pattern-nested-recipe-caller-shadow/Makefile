define NESTED_PATTERN
$(eval %.item: VALUE = $$(file >>seen,body)deferred)
endef
.PHONY: all setup result.item
all: setup result.item

setup: override VALUE := caller-shadow
setup:
	$(eval $(value NESTED_PATTERN))$(info before-goal=[$(file <seen)])@:

result.item:
	$(info value=[$(VALUE)] origin=$(origin VALUE) flavor=$(flavor VALUE))$(info after-goal=[$(file <seen)])@:
