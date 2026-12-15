VPATH := inputs
GPATH := inputs
all: actor
	@printf 'inputs=[%s][%s][%s][%s]\n' '$<' '$^' '$+' '$?' >observed
	@cat observed
actor:
	@printf 'generated\n' >inputs/$@
