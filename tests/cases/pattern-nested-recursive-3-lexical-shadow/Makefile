define NESTED_PATTERN_LEVEL_1
$(eval %.item: VALUE = $$(file >>seen,body)deferred)
endef
define NESTED_PATTERN_LEVEL_2
$(eval $(value NESTED_PATTERN_LEVEL_1))
endef
.PHONY: all setup result.item
all: setup result.item

setup:
	$(let VALUE,lexical,$(eval $(value NESTED_PATTERN_LEVEL_2)))$(info before-goal=[$(file <seen)])@:

result.item:
	$(info value=[$(VALUE)] origin=$(origin VALUE) flavor=$(flavor VALUE))$(info after-goal=[$(file <seen)])@:
