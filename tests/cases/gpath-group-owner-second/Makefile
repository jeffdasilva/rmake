vpath oth% inputs
GPATH := inputs
all: other other
	@printf 'inputs=[%s][%s][%s][%s]\n' '$<' '$^' '$+' '$?' >observed
	@cat observed
actor other &:
	@printf 'generated\n' >inputs/$@
