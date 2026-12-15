X := promote
saved: X := initial
override undefine X
X := current
VIEW = $(info $@=[$(X)|$(origin X)|$(flavor X)|$(value X)])
owner: X := before
$(file >edit.mk,owner: X ?= wrong)
EDIT = $(eval include edit.mk)
owner: change ; @$(VIEW):
change: ; @$(eval saved: STEP := $$(EDIT)):
