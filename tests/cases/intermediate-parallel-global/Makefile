.SECONDARY:
all: child .WAIT next ; @:
child: running stale ; @:
running: ; +@n=0; while test ! -f ready && test $$n -lt 30; do sleep .01; n=$$((n+1)); done; if test -f ready; then echo concurrent; else echo separate; fi
stale: ; @$(info stale):
next: ; @$(info next)$(file >ready,go):
