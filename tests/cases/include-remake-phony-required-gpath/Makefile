$(shell touch -d @1600000000 inc.mk && touch -d @1600000001 parent && touch -d @1600000002 pool/inc.mk && touch -d @1600000000 optional.mk && touch -d @1600000001 source.in)
VPATH := pool
GPATH := pool
$(info before restart=[$(MAKE_RESTARTS)])
include optional.mk
.PHONY: inc.mk
optional.mk: source.in
	@$(let FRAME,lexical,$(eval -include inc.mk))printf 'remake=%s\n' '$(MARK)' > remake-ran.txt; rm inc.mk
inc.mk:
	@printf 'phony ran\n' > phony-ran.txt
parent: inc.mk
	@printf 'dependency=%s\n' '$<' > parent-ran.txt
all: parent
	@$(info goal restart=[$(MAKE_RESTARTS)] marker=[$(MARK)] generated=[$(GENERATED)]):
