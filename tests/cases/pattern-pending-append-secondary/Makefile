X := promote
saved: X := snapshot
override undefine X
UPDATE = $(eval work.out: X ?= unused)
X = $(eval saved: CHECK := $$(UPDATE))base
%.out: X += $(file >>unexpected,stale)old-$@
.SECONDEXPANSION:
READ = $(let temp,word,$(info secondary=[$(X)|$(origin X)]))
work.out: $$(READ) ; @$(info recipe=[$(X)|$(origin X)]):
