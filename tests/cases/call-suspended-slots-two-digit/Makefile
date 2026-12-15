build: 10 := tenth
build: 11 := eleventh
read = [$(10)|$(origin 10)|$(11)|$(origin 11)]
set = $(eval build: SAVED := $$(call read,in))
middle = $(call set,shorter)
$(call middle,1,2,3,4,5,6,7,8,9,10)
build: ; @$(info saved=$(SAVED)):
