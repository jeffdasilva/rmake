.POSIX:
.PHONY: all
all: PREFIX := -
all:
	@$(let KEY,PREFIX,$($(KEY)))case "$$-" in *e*) printf '%s\n' 'expanded errexit=on';; *) printf '%s\n' 'expanded errexit=off';; esac
	@-case "$$-" in *e*) printf '%s\n' 'literal errexit=on';; *) printf '%s\n' 'literal errexit=off';; esac
	@case "$$-" in *e*) printf '%s\n' 'ordinary errexit=on';; *) printf '%s\n' 'ordinary errexit=off';; esac
