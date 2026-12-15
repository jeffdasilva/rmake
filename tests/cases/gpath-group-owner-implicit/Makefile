VPATH := inputs
GPATH := inputs
all: actor
	@printf 'inputs=[%s][%s][%s][%s]\n' '$<' '$^' '$+' '$?' >observed
	@cat observed
act% alt% &: inputs/keep
	@printf 'generated\n' >inputs/$@
