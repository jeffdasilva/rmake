clocks := $(shell touch -d @1600000025 leaf && touch -d @1600000030 seed && touch -d @1600000020 out && touch -d @1600000030 X && touch -d @1600000030 GLOBAL)
.SECONDARY: x y leaf
.SECONDEXPANSION:
scope := GLOBAL
x: scope = X
y: scope = Y
x y: leaf ; @echo middle=$@
l%: $$(scope) ; @echo update=$@-$(scope)-$<
out: x leaf ; @echo out
next: y ; @echo next
