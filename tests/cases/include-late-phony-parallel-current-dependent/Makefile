$(shell touch -d @1600000000 inc.mk && touch -d @1600000001 parent)
.PHONY: inc.mk
all: open .WAIT parent
open:
	@$(let FRAME,lexical,$(eval -include inc.mk))printf 'opened %s\n' '$(MARK)' > opened.txt
inc.mk:
	@printf 'included recipe\n' > inc-ran.txt
parent: inc.mk
	@printf 'dependency=%s\n' '$<' > parent-ran.txt
