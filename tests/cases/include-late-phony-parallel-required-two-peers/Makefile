$(shell touch -d @1600000000 inc.mk && touch -d @1600000001 parent)
.PHONY: inc.mk
all: helper-one helper-two open .WAIT parent
helper-one helper-two:
	@attempt=0; until test -f opened.txt; do attempt=$$((attempt + 1)); test "$$attempt" -lt 160 || exit 1; sleep 0.025; done
open:
	@$(let FRAME,lexical,$(eval include inc.mk))printf 'opened %s\n' '$(MARK)' > opened.txt
inc.mk:
	@printf 'included recipe\n' > inc-ran.txt
parent: inc.mk
	@printf 'dependency=%s\n' '$<' > parent-ran.txt
