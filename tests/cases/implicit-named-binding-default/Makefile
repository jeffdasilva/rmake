.DEFAULT:
	@$(eval topic.out: < ?= $$(error unexpected fallback))$(info recipe=[$@|$<|$(origin <)]):
all: topic.out ; @$(eval topic.out: SNAP := $$(info later=[$$@|$$<|$$(origin <)])):
