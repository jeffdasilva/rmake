%.out %.peer: %.in ; @:
topic.in: ; @:
all: topic.out
	@$(eval topic.peer: @ += $$(info inactive)tail):
	@$(eval topic.out: @ += $$(info active=[$$@|$$<|$$*])tail):
	@$(eval topic.peer: SNAP := $$(info peer=[$$(origin @)|$$(flavor @)])):
