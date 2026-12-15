saved: X := initial
override undefine X
X := current
VIEW = $(info $@=[$(X)|$(origin X)|$(flavor X)|$(value X)])
first: X := before
second: X += tail
saved:: ; @$(VIEW):
saved:: ; @$(eval first second: private X ?= $$(file >>unexpected,fallback)wrong):
first: left ; @$(VIEW):
second: right ; @$(VIEW):
left right: ; @$(VIEW):
