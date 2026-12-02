.PHONY: all setup result.item
all: setup result.item

setup:
	$(let VALUE,lexical,$(eval %.item: VALUE = $$(file >>seen,body)deferred))$(info before-goal=[$(file <seen)])@:

result.item:
	$(info value=[$(VALUE)] origin=$(origin VALUE) flavor=$(flavor VALUE))$(info after-goal=[$(file <seen)])@:
