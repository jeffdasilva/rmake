%.out %.peer &: %.in %.in | stamp
	@$(eval topic.out: override ^ += $$(file >seen,[$$@|$$<|$$^|$$+|$$||$$*])tail)cat seen
topic.in stamp: ; @:
all: topic.out ; @:
