%.out: X := patterned
%.out %.peer &: %.in ; @$(info active=[$(X)|$(flavor X)]):
topic.in: ; @:
all: topic.out
	@$(eval topic.out: X ?= $$(info unexpected)fallback):
	@$(eval topic.out: SNAP := $$(info later=[$$(X)|$$(origin X)|$$(flavor X)])):
